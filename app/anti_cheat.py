from app.models import MatchSubmission
from app import config
from typing import Tuple, List

def evaluate_match(match: MatchSubmission) -> Tuple[bool, List[str]]:
    """
    Evaluates a match submission for suspicious behavior.
    Returns:
        - is_suspicious (bool): True if flagged as suspicious
        - reasons (List[str]): List of warning reasons if suspicious, empty list otherwise
    """
    reasons = []

    # Calculate rates
    duration = match.match_duration_seconds
    score_rate = match.score / duration
    kill_rate = match.kills / duration

    # Rule 1: Time-Score Discrepancy (Impossible Speed)
    if score_rate > config.MAX_SCORE_PER_SECOND:
        reasons.append(
            f"Impossible score rate: {score_rate:.2f} pts/sec (limit is {config.MAX_SCORE_PER_SECOND} pts/sec)"
        )

    # Rule 2: Time-Kill Discrepancy (Impossible Kills / Aimbot)
    if kill_rate > config.MAX_KILLS_PER_SECOND:
        reasons.append(
            f"Impossible kill rate: {kill_rate:.2f} kills/sec (limit is {config.MAX_KILLS_PER_SECOND} kills/sec)"
        )

    # Rule 3: Short Match Limit with Impossible Score
    if duration < config.SHORT_MATCH_LIMIT_SECONDS and match.score > config.MAX_SCORE_SHORT_MATCH:
        reasons.append(
            f"Extremely high score ({match.score}) for a short match duration of {duration}s"
        )

    # Rule 4: Absolute Kill Limit Check
    if match.kills > config.MAX_KILLS_ABSOLUTE:
        reasons.append(
            f"Total kills ({match.kills}) exceeds maximum plausible limit of {config.MAX_KILLS_ABSOLUTE} in a single match"
        )

    # Rule 5: Extreme Kill-to-Death Ratio in Short/Medium match
    # Getting 30+ kills with 0 deaths in under 5 minutes is statistically anomalous
    if match.deaths == 0 and match.kills >= 30 and duration < 300:
        reasons.append(
            f"Extremely abnormal performance: {match.kills} kills and 0 deaths in {duration}s"
        )

    # Rule 6: Latency-to-Performance exploit (Lag switching)
    # High latency makes it near impossible to play flawlessly without dying
    if match.ping >= config.HIGH_PING_THRESHOLD and match.kills >= config.MAX_KILLS_HIGH_PING and match.deaths == 0:
        reasons.append(
            f"Suspiciously high performance (KD: {match.kills}/0) under extreme latency ({match.ping}ms)"
        )

    is_suspicious = len(reasons) > 0
    return is_suspicious, reasons
