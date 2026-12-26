"""All settings in one place. Secrets come from environment variables (GitHub Secrets)."""
import datetime as dt
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"            # scratch files for one run (not committed)
STATE_FILE = ROOT / "state" / "today.json"
HISTORY_FILE = ROOT / "data" / "history.json"
SPEND_FILE = ROOT / "data" / "spend.json"
PLAYBOOK = ROOT / "playbook.md"
PROMPTS = ROOT / "prompts"
ASSETS = ROOT / "assets"
EXPERIMENT_FILE = ROOT / "data" / "experiment.json"   # the current fair A/B test

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or default


def need(name: str) -> str:
    value = env(name)
    if not value:
        raise RuntimeError(f"Missing setting {name}. Add it in GitHub -> Settings -> Secrets.")
    return value


# --- secrets -------------------------------------------------------------
OWNER_EMAIL = env("OWNER_EMAIL")            # your Gmail address (sends + receives)
GMAIL_APP_PASSWORD = env("GMAIL_APP_PASSWORD")
GEMINI_API_KEY = env("GEMINI_API_KEY")
IG_TOKEN = env("IG_TOKEN")                  # Meta system-user token (never expires)
IG_USER_ID = env("IG_USER_ID", "17841467231040754")  # the @tishzo Instagram account id
GITHUB_TOKEN = env("GITHUB_TOKEN")
GITHUB_REPOSITORY = env("GITHUB_REPOSITORY")  # owner/repo, set by GitHub Actions

SECRET_NAMES = ("IG_TOKEN", "GEMINI_API_KEY", "GMAIL_APP_PASSWORD", "GITHUB_TOKEN",
                "CLAUDE_CODE_OAUTH_TOKEN", "STATE_KEY", "YT_AUTH")
FB_PAGE_ID = env("FB_PAGE_ID")             # optional: which Facebook Page (else the robot's only Page)
CROSSPOST = env("CROSSPOST", "1") != "0"   # also post to the Facebook Page and YouTube Shorts


def scrub(text: str) -> str:
    """Remove every secret (and any access_token=...) from text before it is saved or emailed."""
    import re
    text = str(text)
    for name in SECRET_NAMES:
        value = os.environ.get(name)
        if value and len(value) > 6:
            text = text.replace(value, f"[{name}]")
    text = re.sub(r"(access_token=)[^&\s'\"]+", r"\1[hidden]", text)
    return re.sub(r"x-access-token:[^@\s]+@", "x-access-token:[hidden]@", text)


# --- models --------------------------------------------------------------
IMAGE_MODEL = env("IMAGE_MODEL", "gemini-nano-banana-3")
VIDEO_MODEL = env("VIDEO_MODEL", "gemini-omni-1.2-flash")
CLAUDE_MODEL = env("CLAUDE_MODEL", "sonnet")

# --- reel settings -------------------------------------------------------
VIDEO_SECONDS = int(env("VIDEO_SECONDS", "8"))
VIDEO_RESOLUTION = env("VIDEO_RESOLUTION", "720p")
IMAGE_SIZE = env("IMAGE_SIZE", "2K")
POST_HOUR_IST = int(env("POST_HOUR_IST", "19"))     # 7 PM
LAST_REPLY_HOUR_IST = int(env("LAST_REPLY_HOUR_IST", "23"))

# --- safety limits -------------------------------------------------------
MORNING_PICTURES = env("MORNING_PICTURES", "") == "yes"   # off until the new daily flow is ready
MAX_IMAGE_ROUNDS = int(env("MAX_IMAGE_ROUNDS", "3"))   # NO -> new images, at most 3 sets a day
MAX_VIDEO_MAKES = int(env("MAX_VIDEO_MAKES", "2"))     # at most 2 videos a day (incl. auto-retry)
SEAM_LIMIT = float(env("SEAM_LIMIT", "0"))   # loop-gap limit for an auto remake; 0 = only report it
MONTHLY_BUDGET_INR = float(env("MONTHLY_BUDGET_INR", "2500"))
USD_TO_INR = float(env("USD_TO_INR", "90"))

# Prices (USD) from Google's pricing page, Dec 2026.
IMAGE_PRICE_USD = {"1K": 0.0336, "2K": 0.0504, "4K": 0.113}
VIDEO_PRICE_PER_SEC_USD = {"360p": 0.023, "720p": 0.07, "1080p": 0.104}

DRY_RUN = env("DRY_RUN") == "1"   # 1 = never send email, never post, never pay for Gemini


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def today_str() -> str:
    return now_ist().strftime("%Y-%m-%d")
