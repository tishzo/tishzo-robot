"""Which couple reels are really winning? Reads the public numbers of other pages through Instagram's own
API (Business Discovery): views, likes, comments. Free. Instagram never shows other pages' SHARES to robots."""
import datetime as dt
import json
import statistics
from concurrent.futures import ThreadPoolExecutor

from . import config, instagram, store

OUT = config.ROOT / "data" / "scout.json"
MEDIA = "id,caption,media_product_type,like_count,comments_count,view_count,timestamp,permalink"
MAX_AGE_DAYS, MIN_AGE_DAYS = 120, 3      # recent enough to matter, old enough to have collected views
MIN_VIEWS, PER_PAGE, TOP = 500_000, 3, 15


def read_page(name: str, pages: int = 4) -> dict:
    """Up to 200 newest reels of one public business/creator page."""
    reels, after, followers = [], "", None
    for _ in range(pages):
        cursor = f".after({after})" if after else ""
        got = instagram._get(config.IG_USER_ID, fields=f"business_discovery.username({name})"
                             f"{{followers_count,media{cursor}.limit(50){{{MEDIA}}}}}")["business_discovery"]
        followers = got.get("followers_count")
        media = got.get("media", {})
        reels += media.get("data", [])
        after = media.get("paging", {}).get("cursors", {}).get("after", "")
        if not after or not media.get("data") or _age(media["data"][-1]) > MAX_AGE_DAYS:
            break
    return {"page": name, "followers": followers, "reels": reels}


def _age(item: dict) -> float:
    posted = dt.datetime.fromisoformat(item["timestamp"].replace("+0000", "+00:00"))
    return (dt.datetime.now(dt.timezone.utc) - posted).total_seconds() / 86400


def rank(pages: list[dict], used: set[str]) -> list[dict]:
    """The numbers choose: place by views counts double, place by likes counts once."""
    rows = []
    for p in pages:
        seen = [r for r in p["reels"] if r.get("view_count") and MIN_AGE_DAYS <= _age(r) <= MAX_AGE_DAYS]
        if not seen:
            continue
        normal = statistics.median(r["view_count"] for r in seen)
        for r in seen:
            if r["view_count"] >= MIN_VIEWS and r.get("permalink") not in used:
                rows.append({"link": r["permalink"], "page": p["page"], "followers": p["followers"],
                             "views": r["view_count"], "likes": r.get("like_count"),
                             "comments": r.get("comments_count"), "posted": r["timestamp"][:10],
                             "times_normal": round(r["view_count"] / max(normal, 1), 1),
                             "caption": (r.get("caption") or "")[:220]})
    by_views = {r["link"]: i for i, r in enumerate(sorted(rows, key=lambda r: -r["views"]))}
    by_likes = {r["link"]: i for i, r in enumerate(sorted(rows, key=lambda r: -(r["likes"] or 0)))}
    rows.sort(key=lambda r: 2 * by_views[r["link"]] + by_likes[r["link"]])
    out, count = [], {}
    for r in rows:                            # no single page may fill the list
        if count.get(r["page"], 0) < PER_PAGE:
            count[r["page"]] = count.get(r["page"], 0) + 1
            out.append({"rank": len(out) + 1, **r})
    return out[:TOP]


def used_links() -> set[str]:
    """Reels we already remade."""
    plans = store.load(config.ROOT / "data" / "plans.json", [])
    posts = store.load(config.HISTORY_FILE, {}).get("robot_posts", {}).values()
    return {str(p.get("based_on") or "").split(" ")[0] for p in [*plans, *posts]} - {""}


def scout() -> dict:
    names = json.loads((config.ROOT / "prompts" / "pages.json").read_text(encoding="utf-8"))["pages"]
    problems = {}

    def one(name):
        try:
            return read_page(name)
        except Exception as exc:              # a page that is private, renamed or gone must not stop the rest
            problems[name] = config.scrub(str(exc))[:260]

    with ThreadPoolExecutor(5) as pool:
        pages = [p for p in pool.map(one, names) if p]
    result = {"at": config.now_ist().isoformat(timespec="minutes"),
              "read": {p["page"]: len(p["reels"]) for p in pages}, "problems": problems,
              "top": rank(pages, used_links())}
    store.save(OUT, result)
    raw = {p["page"]: [[r["timestamp"][:16], r["view_count"], r.get("like_count")] for r in p["reels"]
                       if r.get("view_count")] for p in pages}
    (config.ROOT / "data" / "scout_times.json").write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
    if not result["top"]:
        raise RuntimeError(f"No reels could be ranked. {list(problems.items())[:2]}")
    print(f"read {len(pages)} pages, {sum(result['read'].values())} reels, {len(problems)} problems")
    return result
