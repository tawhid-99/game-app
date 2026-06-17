import uuid
from app import database
from app.models import MatchGroup, QueueEntry
from typing import Tuple, List, Dict
from sqlalchemy import func
from sqlalchemy.orm import Session

def get_ping_band(ping: int) -> int:
    """Groups ping into latency bands (0: Low, 1: Med, 2: High)."""
    if ping < 80:
        return 0
    elif ping < 150:
        return 1
    return 2

def run_matchmaking(db: Session) -> Tuple[List[MatchGroup], List[QueueEntry]]:
    """
    Runs the matchmaking algorithm on all players in the queue.
    Returns:
        - formed_groups (List[MatchGroup]): List of formed match lobbies (groups of 4)
        - remaining_players (List[QueueEntry]): List of players remaining in the queue
    """
    raw_queue = database.get_matchmaking_queue(db)
    if not raw_queue:
        return [], []

    # Lists for categorization
    banned_players = []
    normal_entries = []
    suspicious_entries = []

    # Sort players into pools using the SQLAlchemy session
    for player in raw_queue:
        player_id = player["player_id"]
        
        # Check if player is banned
        status = db.query(database.PlayerStatus).filter(database.PlayerStatus.player_id == player_id).first()
        if status and status.is_banned:
            banned_players.append(player_id)
            continue

        # Determine MMR (average score)
        avg_score = db.query(func.avg(database.MatchRecord.score)).filter(
            database.MatchRecord.player_id == player_id,
            database.MatchRecord.is_suspicious == False
        ).scalar()
        mmr = float(avg_score) if avg_score is not None else 0.0

        # Check if player has any suspicious matches (unless whitelisted)
        is_whitelisted = status and status.is_whitelisted
        has_suspicious = False
        if not is_whitelisted:
            susp_count = db.query(database.MatchRecord).filter(
                database.MatchRecord.player_id == player_id,
                database.MatchRecord.is_suspicious == True
            ).count()
            has_suspicious = susp_count > 0

        entry = QueueEntry(
            player_id=player_id,
            region=player["region"],
            device=player["device"],
            ping=player["ping"],
            skill_level=mmr,
            joined_at=player["joined_at"]
        )

        if has_suspicious:
            suspicious_entries.append(entry)
        else:
            normal_entries.append(entry)

    # Clean up banned players immediately by removing them from the database queue
    if banned_players:
        database.remove_from_matchmaking_queue(db, banned_players)

    formed_groups = []
    remaining_players = []

    # Run matchmaking separately for normal and suspicious pools (Shadow Pool matchmaking!)
    for pool, group_suffix in [(normal_entries, "norm"), (suspicious_entries, "shadow")]:
        # Group players in this pool by region
        region_groups: Dict[str, List[QueueEntry]] = {}
        for player in pool:
            region_groups.setdefault(player.region, []).append(player)

        for region, players in region_groups.items():
            # Group players in this region by their ping band
            ping_bands: Dict[int, List[QueueEntry]] = {0: [], 1: [], 2: []}
            for p in players:
                band = get_ping_band(p.ping)
                ping_bands[band].append(p)

            for band, band_players in ping_bands.items():
                # Sort players in the same ping band by skill level (MMR)
                band_players.sort(key=lambda x: x.skill_level)

                # Form groups of 4
                idx = 0
                while idx + 4 <= len(band_players):
                    lobby = band_players[idx:idx+4]
                    group_id = f"g_{region}_{group_suffix}_{uuid.uuid4().hex[:6]}"
                    avg_ping = sum(p.ping for p in lobby) / 4.0
                    avg_skill = sum(p.skill_level for p in lobby) / 4.0

                    formed_groups.append(MatchGroup(
                        group_id=group_id,
                        region=region,
                        players=lobby,
                        average_ping=avg_ping,
                        average_skill=avg_skill
                    ))
                    idx += 4
                
                # Keep remaining players in the queue
                remaining_players.extend(band_players[idx:])

    # Update database queue: remove players who got matched
    matched_player_ids = []
    for g in formed_groups:
        matched_player_ids.extend(p.player_id for p in g.players)

    if matched_player_ids:
        database.remove_from_matchmaking_queue(db, matched_player_ids)

    return formed_groups, remaining_players
