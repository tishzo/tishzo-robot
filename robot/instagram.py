"""Instagram API (Facebook Login for Business, system-user token): posting reels, reading insights.

The token comes from a Meta Business "system user", so it never expires and needs no refresh.
"""
import datetime as dt
import time

import requests

from . import config, store

API = "https://graph.facebook.com/v25.0"
REEL_METRICS = ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate",
                "follows", "profile_visits"]
CHECKPOINTS = [("24h", 24), ("72h", 72), ("7d", 168)]


def token() -> str:
    return config.need("IG_TOKEN")


def _call(method: str, path: str, timeout: int, **kwargs) -> dict:
    # The token goes in a header, never in the URL, so it can't leak into error messages.
    headers = {"Authorization": f"Bearer {token()}"}
    try:
        r = requests.request(method, f"{API}/{path}", headers=headers, timeout=timeout, **kwargs)
    except requests.RequestException as exc:
        raise RuntimeError(config.scrub(f"Instagram {method} {path} could not connect: "
                                        f"{type(exc).__name__}")) from None
    if not r.ok:
        raise RuntimeError(config.scrub(f"Instagram {method} {path} failed: {r.status_code} {r.text[:300]}"))
    return r.json()


def _get(path: str, **params) -> dict:
    return _call("GET", path, 60, params=params)


def _post(path: str, **data) -> dict:
    return _call("POST", path, 120, data=data)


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
    try:                                     # the reel is live now: never fail after this point
        info = _get(media_id, fields="id,permalink,timestamp")
    except RuntimeError:
        info = {}
    return {"media_id": media_id, "permalink": info.get("permalink") or "https://instagram.com/tishzo",
            "timestamp": info.get("timestamp")}


# --- insights -----------------------------------------------------------------
_WORKING_METRICS = None      # learned once per run, so a bad metric doesn't cost 10 calls per reel


def _insights(media_id: str) -> dict:
    global _WORKING_METRICS
    metrics = _WORKING_METRICS or REEL_METRICS
    try:
        rows = _get(f"{media_id}/insights", metric=",".join(metrics))["data"]
    except RuntimeError:                    # one bad metric fails the batch: find the good ones once
        if _WORKING_METRICS is not None:
            return {}
        rows, good = [], []
        for metric in REEL_METRICS:
            try:
                rows += _get(f"{media_id}/insights", metric=metric)["data"]
                good.append(metric)
            except RuntimeError:
                pass
        _WORKING_METRICS = good or None
    out = {}
    for row in rows:
        values = row.get("values") or [{}]
        out[row["name"]] = row.get("total_value", {}).get("value", values[0].get("value"))
    return out


def _comments(media_id: str) -> list[str]:
    try:
        data = _get(f"{media_id}/comments", fields="text,timestamp,username")["data"]
        return [(f"@{c['username']}: " if c.get("username") else "") + c["text"] for c in data][:20]
    except RuntimeError:
        return []


def collect() -> dict:
    """Update data/history.json with fresh numbers for every recent reel."""
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    acct = account()
    ig_id = acct["user_id"]
    history.setdefault("followers", {})[config.today_str()] = acct["followers"]
    media = _get(f"{ig_id}/media", fields="id,media_type,permalink,timestamp,like_count,comments_count",
                 limit=40)["data"]
    now = dt.datetime.now(dt.timezone.utc)
    for item in media:
        if item.get("media_type") != "VIDEO":
            continue
        posted = dt.datetime.fromisoformat(item["timestamp"].replace("+0000", "+00:00"))
        age_h = (now - posted).total_seconds() / 3600
        if age_h > 24 * 30 and item["id"] in history["reels"]:   # stop tracking after 30 days
            continue                         # (older reels are still read once, as a baseline)
        reel = history["reels"].setdefault(item["id"], {"permalink": item.get("permalink"),
                                                       "posted": item["timestamp"]})
        metrics = _insights(item["id"])
        if metrics.get("views") and metrics.get("ig_reels_avg_watch_time") is not None:
            metrics["avg_watch_seconds"] = round(metrics["ig_reels_avg_watch_time"] / 1000, 2)
            length = (history.get("robot_posts", {}).get(item["id"], {}).get("actual_seconds")
                      or reel.get("length_seconds"))           # true length, not the setting
            if length:
                metrics["watch_pct"] = round(100 * metrics["avg_watch_seconds"] / length)
        reach = metrics.get("reach") or 0
        if reach:                            # what Instagram rewards: per 100 people reached
            for key, name in (("shares", "share_rate"), ("saved", "save_rate"), ("likes", "like_rate")):
                if metrics.get(key) is not None:
                    metrics[name] = round(100 * metrics[key] / reach, 2)
        reel["latest"] = {"age_hours": round(age_h, 1), **metrics}
        for label, hours in CHECKPOINTS:
            if age_h >= hours and label not in reel.setdefault("checkpoints", {}):
                reel["checkpoints"][label] = {"age_hours": round(age_h, 1), **metrics}
        reel["comments"] = _comments(item["id"])
    history["updated"] = config.now_ist().isoformat(timespec="minutes")
    store.save(config.HISTORY_FILE, history)
    return history
