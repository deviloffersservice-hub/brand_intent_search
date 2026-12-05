"""Settings. Every value can be overridden with an environment variable of the same name."""
import os


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


USER_AGENT = os.environ.get("AI_USER_AGENT", "anchors-research-bot")
MAX_AGE_DAYS = _int("AI_MAX_AGE_DAYS", 30)  # evidence older than this is "stale"
HOST_GAP_SECONDS = _float("AI_HOST_GAP_SECONDS", 1.0)  # at most ~1 request per second per host
CONNECT_TIMEOUT = _float("AI_CONNECT_TIMEOUT", 6)
READ_TIMEOUT = _float("AI_READ_TIMEOUT", 15)
TOTAL_SECONDS = _float("AI_TOTAL_SECONDS", 25)  # wall-clock cap for reading one response
MAX_BYTES = _int("AI_MAX_BYTES", 8_000_000)  # stop reading a response after this many bytes
WORKERS = _int("AI_WORKERS", 16)
MAX_TOKEN_GUESSES = _int("AI_MAX_TOKEN_GUESSES", 2)  # guessed ATS board names per company
NEWS_MIN_NAME_LEN = _int("AI_NEWS_MIN_NAME_LEN", 4)  # shorter names match too much news
