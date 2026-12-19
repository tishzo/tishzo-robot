"""Also post the approved reel to the Facebook Page and to YouTube Shorts.

Both are optional: if a key is missing or an upload fails, Instagram is not affected.
"""
import json
from pathlib import Path

import requests

from . import config


# --- Facebook Page Reels ------------------------------------------------------------
def _page() -> tuple[str, str]:
    """(page id, page token) for the Tishzo Facebook Page, using the robot's system-user key."""
    from . import instagram
    pages = instagram._get("me/accounts", fields="id,name,access_token")["data"]
    if config.FB_PAGE_ID:
        pages = [p for p in pages if p["id"] == config.FB_PAGE_ID]
    if not pages:
        raise RuntimeError("The robot's Meta key has no Facebook Page. Assign the Tishzo Page to it.")
    return pages[0]["id"], pages[0]["access_token"]


def facebook_reel(video: Path, description: str) -> str:
    """Upload the file itself (no public link needed). Returns the reel's link."""
    from . import instagram
    page_id, page_token = _page()
    base = instagram.API

    def call(**data):
        r = requests.post(f"{base}/{page_id}/video_reels", data={**data, "access_token": page_token},
                          timeout=120)
        if not r.ok:
            raise RuntimeError(config.scrub(f"Facebook reels failed: {r.status_code} {r.text[:300]}"))
        return r.json()

    video_id = call(upload_phase="start")["video_id"]
    data = video.read_bytes()
    version = base.rsplit("/", 1)[-1]
    r = requests.post(f"https://rupload.facebook.com/video-upload/{version}/{video_id}",
                      headers={"Authorization": f"OAuth {page_token}", "offset": "0",
                               "file_size": str(len(data))}, data=data, timeout=600)
    if not r.ok:
        raise RuntimeError(config.scrub(f"Facebook upload failed: {r.status_code} {r.text[:300]}"))
    call(upload_phase="finish", video_id=video_id, video_state="PUBLISHED",
         description=description, is_ai_generated="true")
    return f"https://www.facebook.com/reel/{video_id}"


# --- YouTube Shorts ----------------------------------------------------------------
def _youtube_token() -> str:
    auth = json.loads(config.need("YT_AUTH"))
    r = requests.post("https://oauth2.googleapis.com/token", timeout=60, data={
        "client_id": auth["client_id"], "client_secret": auth["client_secret"],
        "refresh_token": auth["refresh_token"], "grant_type": "refresh_token"})
    if not r.ok:
        raise RuntimeError(config.scrub(f"YouTube sign-in failed: {r.status_code} {r.text[:200]}"))
    return r.json()["access_token"]


def youtube_short(video: Path, title: str, description: str) -> str:
    """Upload as a public Short, marked as AI-made (altered/synthetic content). Returns its link."""
    token = _youtube_token()
    data = video.read_bytes()
    meta = {
        "snippet": {"title": f"{title[:85]} #Shorts", "description": description[:4900],
                    "categoryId": "24"},                       # Entertainment
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},
    }
    start = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(data))},
        data=json.dumps(meta), timeout=60)
    if not start.ok:
        raise RuntimeError(config.scrub(f"YouTube upload start failed: {start.status_code} {start.text[:300]}"))
    put = requests.put(start.headers["Location"], data=data, timeout=900,
                       headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})
    if not put.ok:
        raise RuntimeError(config.scrub(f"YouTube upload failed: {put.status_code} {put.text[:300]}"))
    return f"https://youtube.com/shorts/{put.json()['id']}"


# --- both ----------------------------------------------------------------------------
def yt_description(plan: dict) -> str:
    """First caption line (search words) + a plain note + 2 hashtags. No Instagram question."""
    first = (plan.get("caption") or "").strip().splitlines()[0] if plan.get("caption") else ""
    tags = [t if t.startswith("#") else f"#{t}" for t in plan.get("hashtags", [])
            if t.lstrip("#").lower() != "asmr"][:1]
    return f"{first}\n\nA new satisfying AI-made ASMR loop every day.\n\n{' '.join(tags + ['#asmr'])}"


def everywhere(video: Path, plan: dict, caption: str) -> dict:
    """Post to every extra platform that has a key. Returns {platform: link or 'failed: ...'}."""
    results = {}
    jobs = {"Facebook": lambda: facebook_reel(video, caption)}
    if config.env("YT_AUTH"):
        jobs["YouTube"] = lambda: youtube_short(video, plan.get("yt_title") or plan.get("title", "Tishzo"),
                                                yt_description(plan))
    for name, job in jobs.items():
        try:
            results[name] = job()
        except Exception as exc:              # one platform failing never stops the others
            results[name] = "failed: " + config.scrub(str(exc))[:200]
    return results
