"""Instagram API (Facebook Login for Business, system-user token): posting reels, reading insights.

The token comes from a Meta Business "system user", so it never expires and needs no refresh.
"""
import datetime as dt
import time

import requests

from . import config, store

API = "https://graph.facebook.com/v25.0"
REEL_METRICS = ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"]
CHECKPOINTS = [("24h", 24), ("72h", 72), ("7d", 168)]


def token() -> str:
    return config.need("IG_TOKEN")


def _get(path: str, **params) -> dict:
    params["access_token"] = token()
    r = requests.get(f"{API}/{path}", params=params, timeout=60)
    if not r.ok:
        raise RuntimeError(f"Instagram GET {path} failed: {r.status_code} {r.text[:300]}")
    return r.json()


def _post(path: str, **data) -> dict:
    data["access_token"] = token()
    r = requests.post(f"{API}/{path}", data=data, timeout=120)
    if not r.ok:
        raise RuntimeError(f"Instagram POST {path} failed: {r.status_code} {r.text[:300]}")
    return r.json()


def account() -> dict:
    """The Tishzo Instagram account: {"user_id", "username", "followers"}."""
    info = _get(config.IG_USER_ID, fields="id,username,followers_count,media_count")
    return {"user_id": info["id"], "username": info.get("username"),
            "followers": info.get("followers_count"), "media_count": info.get("media_count")}


# --- posting ------------------------------------------------------------------
def post_reel(video_url: str, caption: str, cover_url: str | None = None) -> dict:
    ig_id = account()["user_id"]
    params = {"media_type": "REELS", "video_url": video_url, "caption": caption,
              "share_to_feed": "true", "is_ai_generated": "true"}
    if cover_url:
        params["cover_url"] = cover_url
    container = _post(f"{ig_id}/media", **params)["id"]
    for _ in range(30):                     # up to ~10 minutes
        status = _get(container, fields="status_code,status").get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video ({status}).")
        time.sleep(20)
    else:
        raise RuntimeError("Instagram took too long to process the video.")
    media_id = _post(f"{ig_id}/media_publish", creation_id=container)["id"]
    info = _get(media_id, fields="id,permalink,timestamp")
    return {"media_id": media_id, "permalink": info.get("permalink"), "timestamp": info.get("timestamp")}


# --- insights -----------------------------------------------------------------
def _insights(media_id: str) -> dict:
    try:
        rows = _get(f"{media_id}/insights", metric=",".join(REEL_METRICS))["data"]
    except RuntimeError:                    # one bad metric fails the batch: ask one by one
        rows = []
        for metric in REEL_METRICS:
            try:
                rows += _get(f"{media_id}/insights", metric=metric)["data"]
            except RuntimeError:
                pass
    out = {}
    for row in rows:
        values = row.get("values") or [{}]
        out[row["name"]] = row.get("total_value", {}).get("value", values[0].get("value"))
    return out


def _comments(media_id: str) -> list[str]:
    try:
        data = _get(f"{media_id}/comments", fields="text,timestamp")["data"]
        return [c["text"] for c in data][:20]
    except RuntimeError:
        return []


def collect() -> dict:
    """Update data/history.json with fresh numbers for every recent reel."""
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    ig_id = account()["user_id"]
    media = _get(f"{ig_id}/media", fields="id,media_type,permalink,timestamp,like_count,comments_count",
                 limit=40)["data"]
    now = dt.datetime.now(dt.timezone.utc)
    for item in media:
        if item.get("media_type") != "VIDEO":
            continue
        posted = dt.datetime.fromisoformat(item["timestamp"].replace("+0000", "+00:00"))
        age_h = (now - posted).total_seconds() / 3600
        if age_h > 24 * 30:                  # stop tracking after 30 days
            continue
        reel = history["reels"].setdefault(item["id"], {"permalink": item.get("permalink"),
                                                       "posted": item["timestamp"]})
        metrics = _insights(item["id"])
        if metrics.get("views") and metrics.get("ig_reels_avg_watch_time") is not None:
            metrics["avg_watch_seconds"] = round(metrics["ig_reels_avg_watch_time"] / 1000, 2)
        reel["latest"] = {"age_hours": round(age_h, 1), **metrics}
        for label, hours in CHECKPOINTS:
            if age_h >= hours and label not in reel.setdefault("checkpoints", {}):
                reel["checkpoints"][label] = {"age_hours": round(age_h, 1), **metrics}
        reel["comments"] = _comments(item["id"])
    history["updated"] = config.now_ist().isoformat(timespec="minutes")
    store.save(config.HISTORY_FILE, history)
    return history
