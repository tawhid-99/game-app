from pydantic import BaseModel, Field, field_validator
from typing import List, Optional
from datetime import datetime

class MatchSubmission(BaseModel):
    player_id: str = Field(..., min_length=1, description="Unique player identifier")
    match_id: str = Field(..., min_length=1, description="Unique match identifier")
    region: str = Field(..., min_length=1, description="Player region (e.g., India, SEA, Europe)")
    device: str = Field(..., min_length=1, description="Device type (e.g., Android, iOS, PC, Console)")
    ping: int = Field(..., ge=0, description="Network latency in milliseconds")
    score: int = Field(..., ge=0, description="Match score")
    kills: int = Field(..., ge=0, description="Number of kills")
    deaths: int = Field(..., ge=0, description="Number of deaths")
    match_duration_seconds: int = Field(..., ge=1, description="Total match duration in seconds")

    @field_validator('player_id', 'match_id', 'region', 'device')
    @classmethod
    def strip_whitespace(cls, v: str) -> str:
        return v.strip()

class LeaderboardEntry(BaseModel):
    rank: int
    player_id: str
    region: str
    device: str
    score: int
    kills: int
    deaths: int
    match_duration_seconds: int

class FlaggedMatchEntry(BaseModel):
    id: int
    player_id: str
    match_id: str
    region: str
    device: str
    ping: int
    score: int
    kills: int
    deaths: int
    match_duration_seconds: int
    is_suspicious: bool
    suspicion_reasons: str
    created_at: str

class PlayerStatusUpdate(BaseModel):
    is_banned: bool = False
    is_whitelisted: bool = False
    admin_notes: Optional[str] = ""

class PlayerStatusResponse(BaseModel):
    player_id: str
    is_banned: bool
    is_whitelisted: bool
    admin_notes: str
    updated_at: str

class QueueJoinRequest(BaseModel):
    player_id: str = Field(..., min_length=1)
    region: str = Field(..., min_length=1)
    device: str = Field(..., min_length=1)
    ping: int = Field(..., ge=0)

class QueueEntry(BaseModel):
    player_id: str
    region: str
    device: str
    ping: int
    skill_level: float
    joined_at: str

class MatchGroup(BaseModel):
    group_id: str
    region: str
    players: List[QueueEntry]
    average_ping: float
    average_skill: float
