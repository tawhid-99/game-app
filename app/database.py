import os
from datetime import datetime, timezone
from contextlib import contextmanager
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Float, func, or_, and_
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from app import config
from app.models import MatchSubmission, LeaderboardEntry, FlaggedMatchEntry

# SQLAlchemy Declarative Base Class
Base = declarative_base()

# Engine and Session initialization
engine_args = {}
# Thread safety connection hooks for local SQLite fallback
if config.DATABASE_URL.startswith("sqlite"):
    engine_args["connect_args"] = {"check_same_thread": False}

engine = create_engine(config.DATABASE_URL, **engine_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ----------------- SQLAlchemy Declarative Models -----------------

class MatchRecord(Base):
    __tablename__ = "matches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    player_id = Column(String(64), nullable=False, index=True)
    match_id = Column(String(64), nullable=False)
    region = Column(String(32), nullable=False, index=True)
    device = Column(String(32), nullable=False)
    ping = Column(Integer, nullable=False)
    score = Column(Integer, nullable=False)
    kills = Column(Integer, nullable=False)
    deaths = Column(Integer, nullable=False)
    match_duration_seconds = Column(Integer, nullable=False)
    is_suspicious = Column(Boolean, nullable=False, default=False, index=True)
    suspicion_reasons = Column(String, nullable=True)
    season_id = Column(String(32), nullable=False, default="season_1", index=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

class PlayerStatus(Base):
    __tablename__ = "players_status"

    player_id = Column(String(64), primary_key=True)
    is_banned = Column(Boolean, nullable=False, default=False)
    is_whitelisted = Column(Boolean, nullable=False, default=False)
    admin_notes = Column(String, nullable=True)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class QueueRecord(Base):
    __tablename__ = "matchmaking_queue"

    player_id = Column(String(64), primary_key=True)
    region = Column(String(32), nullable=False)
    device = Column(String(32), nullable=False)
    ping = Column(Integer, nullable=False)
    joined_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

# ----------------- DB Session Lifecycle Helper -----------------

def get_db():
    """FastAPI dependency yielding db session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    """Initializes tables using Base metadata."""
    Base.metadata.create_all(bind=engine)

# ----------------- Data Access Operations -----------------

def save_match_score(db: Session, match: MatchSubmission, is_suspicious: bool, reasons: list[str]) -> dict:
    """Saves a match score submission using the active session and returns the record dictionary."""
    reasons_str = "; ".join(reasons) if reasons else ""
    
    # Check manual overrides first
    status = db.query(PlayerStatus).filter(PlayerStatus.player_id == match.player_id).first()
    
    if status:
        if status.is_banned:
            is_suspicious = True
            reasons_str = "[SYSTEM OVERRIDE] Banned Player. " + (reasons_str or "Banned player submitted score.")
        elif status.is_whitelisted:
            is_suspicious = False
            reasons_str = ""

    db_match = MatchRecord(
        player_id=match.player_id,
        match_id=match.match_id,
        region=match.region,
        device=match.device,
        ping=match.ping,
        score=match.score,
        kills=match.kills,
        deaths=match.deaths,
        match_duration_seconds=match.match_duration_seconds,
        is_suspicious=is_suspicious,
        suspicion_reasons=reasons_str,
        season_id=config.DEFAULT_SEASON_ID
    )
    db.add(db_match)
    db.commit()
    db.refresh(db_match)
    
    return {
        "id": db_match.id,
        "player_id": db_match.player_id,
        "match_id": db_match.match_id,
        "region": db_match.region,
        "device": db_match.device,
        "ping": db_match.ping,
        "score": db_match.score,
        "kills": db_match.kills,
        "deaths": db_match.deaths,
        "match_duration_seconds": db_match.match_duration_seconds,
        "is_suspicious": db_match.is_suspicious,
        "suspicion_reasons": db_match.suspicion_reasons,
        "season_id": db_match.season_id,
        "created_at": db_match.created_at.isoformat()
    }

def get_leaderboard(db: Session, region: str = None, season_id: str = config.DEFAULT_SEASON_ID, limit: int = 50, offset: int = 0) -> list[LeaderboardEntry]:
    """
    Returns the leaderboard listing each player's highest score, utilizing window functions via SQLAlchemy.
    Filters out flagged matches and banned players, unless whitelisted.
    """
    # Create window subquery
    subquery = (
        db.query(
            MatchRecord.player_id,
            MatchRecord.region,
            MatchRecord.device,
            MatchRecord.score,
            MatchRecord.kills,
            MatchRecord.deaths,
            MatchRecord.match_duration_seconds,
            func.row_number().over(
                partition_by=MatchRecord.player_id,
                order_by=(
                    MatchRecord.score.desc(),
                    MatchRecord.deaths.asc(),
                    MatchRecord.kills.desc(),
                    MatchRecord.match_duration_seconds.asc()
                )
            ).label('rn')
        )
        .join(PlayerStatus, MatchRecord.player_id == PlayerStatus.player_id, isouter=True)
        .filter(
            MatchRecord.season_id == season_id,
            or_(
                MatchRecord.is_suspicious == False,
                and_(PlayerStatus.is_whitelisted == True, or_(PlayerStatus.is_banned == False, PlayerStatus.is_banned == None))
            ),
            or_(PlayerStatus.is_banned == False, PlayerStatus.is_banned == None)
        )
    )

    if region:
        subquery = subquery.filter(MatchRecord.region == region)

    subquery_alias = subquery.subquery()

    rows = (
        db.query(subquery_alias)
        .filter(subquery_alias.c.rn == 1)
        .order_by(
            subquery_alias.c.score.desc(),
            subquery_alias.c.deaths.asc(),
            subquery_alias.c.kills.desc(),
            subquery_alias.c.match_duration_seconds.asc()
        )
        .limit(limit)
        .offset(offset)
        .all()
    )

    leaderboard = []
    for idx, row in enumerate(rows, start=offset + 1):
        leaderboard.append(LeaderboardEntry(
            rank=idx,
            player_id=row.player_id,
            region=row.region,
            device=row.device,
            score=row.score,
            kills=row.kills,
            deaths=row.deaths,
            match_duration_seconds=row.match_duration_seconds
        ))
        
    return leaderboard

def get_flagged_matches(db: Session) -> list[FlaggedMatchEntry]:
    """Retrieves all matches that are flagged as suspicious or submitted by banned players."""
    rows = (
        db.query(MatchRecord)
        .join(PlayerStatus, MatchRecord.player_id == PlayerStatus.player_id, isouter=True)
        .filter(
            or_(
                MatchRecord.is_suspicious == True,
                PlayerStatus.is_banned == True
            )
        )
        .order_by(MatchRecord.created_at.desc())
        .all()
    )
    
    flagged = []
    for m in rows:
        flagged.append(FlaggedMatchEntry(
            id=m.id,
            player_id=m.player_id,
            match_id=m.match_id,
            region=m.region,
            device=m.device,
            ping=m.ping,
            score=m.score,
            kills=m.kills,
            deaths=m.deaths,
            match_duration_seconds=m.match_duration_seconds,
            is_suspicious=m.is_suspicious,
            suspicion_reasons=m.suspicion_reasons or "Manual admin flag / ban",
            created_at=m.created_at.isoformat()
        ))
    return flagged

def get_player_status(db: Session, player_id: str) -> dict:
    """Fetches the ban and whitelist status for a player."""
    status = db.query(PlayerStatus).filter(PlayerStatus.player_id == player_id).first()
    if status:
        return {
            "player_id": status.player_id,
            "is_banned": status.is_banned,
            "is_whitelisted": status.is_whitelisted,
            "admin_notes": status.admin_notes or "",
            "updated_at": status.updated_at.isoformat()
        }
    return {
        "player_id": player_id,
        "is_banned": False,
        "is_whitelisted": False,
        "admin_notes": "",
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

def update_player_status(db: Session, player_id: str, is_banned: bool, is_whitelisted: bool, admin_notes: str) -> dict:
    """Updates ban and whitelist overrides for a player."""
    status = db.query(PlayerStatus).filter(PlayerStatus.player_id == player_id).first()
    if not status:
        status = PlayerStatus(player_id=player_id)
        db.add(status)
        
    status.is_banned = is_banned
    status.is_whitelisted = is_whitelisted
    status.admin_notes = admin_notes
    status.updated_at = datetime.now(timezone.utc)
    
    # Cascade status effects to match records
    if is_whitelisted and not is_banned:
        db.query(MatchRecord).filter(MatchRecord.player_id == player_id).update({
            MatchRecord.is_suspicious: False,
            MatchRecord.suspicion_reasons: ""
        }, synchronize_session=False)
    elif is_banned:
        # Flag all matches as suspicious
        matches = db.query(MatchRecord).filter(MatchRecord.player_id == player_id).all()
        for m in matches:
            m.is_suspicious = True
            m.suspicion_reasons = "[ADMIN BAN]" + (f" {m.suspicion_reasons}" if m.suspicion_reasons else "")

    db.commit()
    return get_player_status(db, player_id)

def get_player_mmr(db: Session, player_id: str) -> float:
    """Calculates player's MMR based on average match score."""
    avg_score = db.query(func.avg(MatchRecord.score)).filter(
        MatchRecord.player_id == player_id,
        MatchRecord.is_suspicious == False
    ).scalar()
    return float(avg_score) if avg_score is not None else 0.0

def join_matchmaking_queue(db: Session, player_id: str, region: str, device: str, ping: int) -> None:
    """Registers a player in the matchmaking queue pool."""
    record = db.query(QueueRecord).filter(QueueRecord.player_id == player_id).first()
    if not record:
        record = QueueRecord(player_id=player_id)
        db.add(record)
        
    record.region = region
    record.device = device
    record.ping = ping
    record.joined_at = datetime.now(timezone.utc)
    db.commit()

def get_matchmaking_queue(db: Session) -> list[dict]:
    """Retrieves all players waiting in the queue."""
    rows = db.query(QueueRecord).order_by(QueueRecord.joined_at.asc()).all()
    return [
        {
            "player_id": r.player_id,
            "region": r.region,
            "device": r.device,
            "ping": r.ping,
            "joined_at": r.joined_at.isoformat()
        }
        for r in rows
    ]

def remove_from_matchmaking_queue(db: Session, player_ids: list[str]) -> None:
    """Removes matched players from the matchmaking queue pool."""
    if not player_ids:
        return
    db.query(QueueRecord).filter(QueueRecord.player_id.in_(player_ids)).delete(synchronize_session=False)
    db.commit()

def clear_all_data(db: Session) -> None:
    """Clears all records in tables (admin wipe reset)."""
    db.query(MatchRecord).delete()
    db.query(PlayerStatus).delete()
    db.query(QueueRecord).delete()
    db.commit()
