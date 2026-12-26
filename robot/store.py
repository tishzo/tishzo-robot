"""Small JSON files the robot keeps between runs, plus the monthly spend cap."""
import json
from pathlib import Path

from . import config


def load(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# --- today's job -----------------------------------------------------------
def load_state() -> dict:
    return load(config.STATE_FILE, {})


def save_state(state: dict) -> None:
    save(config.STATE_FILE, state)


# --- spend -------------------------------------------------------------------
def month_key() -> str:
    return config.now_ist().strftime("%Y-%m")


def spent_this_month_inr() -> float:
    spend = load(config.SPEND_FILE, {})
    return round(sum(item["inr"] for item in spend.get(month_key(), [])), 2)


def can_spend(inr: float) -> bool:
    return spent_this_month_inr() + inr <= config.MONTHLY_BUDGET_INR


def record_spend(what: str, usd: float) -> None:
    spend = load(config.SPEND_FILE, {})
    spend.setdefault(month_key(), []).append(
        {"at": config.now_ist().isoformat(timespec="minutes"), "what": what,
         "usd": round(usd, 4), "inr": round(usd * config.USD_TO_INR, 2)})
    save(config.SPEND_FILE, spend)


def image_cost_usd() -> float:
    return config.IMAGE_PRICE_USD.get(config.IMAGE_SIZE, 0.0504)


def video_cost_usd(seconds: int | None = None) -> float:
    return config.VIDEO_PRICE_PER_SEC_USD.get(config.VIDEO_RESOLUTION, 0.07) * (seconds or config.VIDEO_SECONDS)
