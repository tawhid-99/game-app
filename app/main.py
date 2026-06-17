import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func

from app import database, anti_cheat, matchmaker
from app.database import get_db
from app.models import (
    MatchSubmission, 
    LeaderboardEntry, 
    FlaggedMatchEntry, 
    PlayerStatusUpdate, 
    PlayerStatusResponse,
    QueueJoinRequest,
    QueueEntry,
    MatchGroup
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize SQLite tables on startup if fallback is active (Postgres is created on startup too)
    database.init_db()
    yield

app = FastAPI(
    title="Game Ops Tech Brain API",
    description="Backend prototype for multiplayer game event analytics, fair leaderboard, anti-cheat engine, and matchmaking.",
    version="1.0.0",
    lifespan=lifespan
)

# Enable CORS for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----------------- Root Status API -----------------

@app.get("/")
def read_root():
    """Returns a status greeting and links to the swagger documentation."""
    return {
        "status": "healthy",
        "service": "Game Ops Tech Brain API",
        "documentation_url": "/docs"
    }

# ----------------- Match Score APIs -----------------

@app.post("/api/scores", status_code=201)
def submit_score(submission: MatchSubmission, db: Session = Depends(get_db)):
    """
    Ingests match score. Automatically passes details through the anti-cheat
    evaluation engine and records results.
    """
    try:
        # 1. Run through anti-cheat rule evaluation
        is_suspicious, reasons = anti_cheat.evaluate_match(submission)
        
        # 2. Save match to database (handles manual ban/whitelist overrides internally)
        record = database.save_match_score(db, submission, is_suspicious, reasons)
        
        return {
            "status": "recorded",
            "match_record_id": record["id"],
            "is_suspicious": bool(record["is_suspicious"]),
            "suspicion_reasons": record["suspicion_reasons"],
            "data": record
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

# ----------------- Leaderboard APIs -----------------

@app.get("/api/leaderboard", response_model=List[LeaderboardEntry])
def get_leaderboard(
    region: Optional[str] = Query(None, description="Filter leaderboard by region"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """
    Returns the current global or regional leaderboard.
    Only top score per player is listed, filtering out banned or suspicious matches.
    """
    try:
        return database.get_leaderboard(db, region=region, limit=limit, offset=offset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch leaderboard: {str(e)}")

# ----------------- Admin Override APIs -----------------

@app.get("/api/flagged", response_model=List[FlaggedMatchEntry])
def get_flagged_matches(db: Session = Depends(get_db)):
    """Returns all flagged/suspicious match submissions."""
    try:
        return database.get_flagged_matches(db)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch flagged matches: {str(e)}")

@app.get("/api/admin/players/{player_id}/status", response_model=PlayerStatusResponse)
def get_player_status(player_id: str, db: Session = Depends(get_db)):
    """Get manual override status (ban/whitelist) for a player."""
    try:
        return database.get_player_status(db, player_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch player status: {str(e)}")

@app.post("/api/admin/players/{player_id}/status", response_model=PlayerStatusResponse)
def update_player_status(player_id: str, status: PlayerStatusUpdate, db: Session = Depends(get_db)):
    """Apply manual ban or whitelist settings for a player."""
    try:
        return database.update_player_status(
            db,
            player_id, 
            status.is_banned, 
            status.is_whitelisted, 
            status.admin_notes
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update player status: {str(e)}")

# ----------------- Matchmaking APIs -----------------

@app.post("/api/matchmaking/join")
def join_matchmaking(request: QueueJoinRequest, db: Session = Depends(get_db)):
    """Adds a player to the matchmaking pool queue."""
    try:
        database.join_matchmaking_queue(
            db,
            request.player_id, 
            request.region, 
            request.device, 
            request.ping
        )
        return {
            "status": "joined",
            "player_id": request.player_id,
            "region": request.region
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to join matchmaking queue: {str(e)}")

@app.get("/api/matchmaking/queue", response_model=List[QueueEntry])
def get_matchmaking_queue(db: Session = Depends(get_db)):
    """Returns the current list of players waiting in the queue."""
    try:
        raw_queue = database.get_matchmaking_queue(db)
        queue = []
        for r in raw_queue:
            # Calculate MMR dynamically for visualization
            mmr = database.get_player_mmr(db, r["player_id"])
            queue.append(QueueEntry(
                player_id=r["player_id"],
                region=r["region"],
                device=r["device"],
                ping=r["ping"],
                skill_level=mmr,
                joined_at=r["joined_at"]
            ))
        return queue
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch matchmaking queue: {str(e)}")

@app.post("/api/matchmaking/match")
def trigger_matchmaking(db: Session = Depends(get_db)):
    """
    Executes the matchmaking process, forming lobbies of 4 based on region,
    ping bands, and skill level (MMR). Automatically segregates suspicious players.
    """
    try:
        groups, remaining = matchmaker.run_matchmaking(db)
        return {
            "status": "success",
            "formed_groups_count": len(groups),
            "formed_groups": groups,
            "remaining_queue_count": len(remaining)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Matchmaking error: {str(e)}")

# ----------------- Global System Stats -----------------

@app.get("/api/stats")
def get_system_stats(db: Session = Depends(get_db)):
    """Provides high-level statistics of the game Ops system for the dashboard."""
    try:
        total_matches = db.query(database.MatchRecord).count()
        flagged_matches = db.query(database.MatchRecord).filter(database.MatchRecord.is_suspicious == True).count()
        banned_players = db.query(database.PlayerStatus).filter(database.PlayerStatus.is_banned == True).count()
        active_queue = db.query(database.QueueRecord).count()
        
        avg_ping_row = db.query(func.avg(database.MatchRecord.ping)).scalar()
        avg_ping = round(float(avg_ping_row), 1) if avg_ping_row is not None else 0.0
        
        top_score_row = db.query(func.max(database.MatchRecord.score)).filter(database.MatchRecord.is_suspicious == False).scalar()
        top_score = int(top_score_row) if top_score_row is not None else 0

        return {
            "total_matches": total_matches,
            "flagged_matches": flagged_matches,
            "banned_players": banned_players,
            "active_queue": active_queue,
            "average_ping": avg_ping,
            "top_score": top_score
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats calculation error: {str(e)}")

# ----------------- Admin Reset APIs -----------------

@app.post("/api/admin/reset")
def reset_database(db: Session = Depends(get_db)):
    """Resets all data inside the database tables."""
    try:
        database.clear_all_data(db)
        return {"status": "success", "message": "Database tables successfully cleared."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Reset failed: {str(e)}")