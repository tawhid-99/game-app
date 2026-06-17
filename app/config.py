import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Database Configuration
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///game_ops.db")

# Default Season ID
DEFAULT_SEASON_ID = "season_1"

# Anti-Cheat Thresholds (configurable via env variables)
# If a player exceeds these thresholds, their match is flagged as suspicious.

# Max plausible score per second (e.g. 50 points/sec is extremely high for normal gameplay)
MAX_SCORE_PER_SECOND = float(os.environ.get("MAX_SCORE_PER_SECOND", 50.0))

# Max plausible kills per second (e.g. 1.0 kills/sec implies 1 kill every second, aimbot-like)
MAX_KILLS_PER_SECOND = float(os.environ.get("MAX_KILLS_PER_SECOND", 1.0))

# Short match definition (seconds)
SHORT_MATCH_LIMIT_SECONDS = int(os.environ.get("SHORT_MATCH_LIMIT_SECONDS", 120))

# Max score allowed in a short match
MAX_SCORE_SHORT_MATCH = float(os.environ.get("MAX_SCORE_SHORT_MATCH", 5000.0))

# Absolute max kills in a normal match duration (e.g., >80 kills is highly unlikely in standard game length)
MAX_KILLS_ABSOLUTE = int(os.environ.get("MAX_KILLS_ABSOLUTE", 80))

# Network & Latency rules
# High ping (ms) where standard gameplay is degraded, yet player achieves impossible stats
HIGH_PING_THRESHOLD = int(os.environ.get("HIGH_PING_THRESHOLD", 300))
MAX_KILLS_HIGH_PING = int(os.environ.get("MAX_KILLS_HIGH_PING", 15))
