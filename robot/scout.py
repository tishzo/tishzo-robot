"""Which couple reels are really winning? Reads the public numbers of other pages through Instagram's own
API (Business Discovery): views, likes, comments. Free. Instagram never shows other pages' SHARES to robots."""
import datetime as dt
import json
import statistics
from concurrent.futures import ThreadPoolExecutor

from . import claude, config, instagram, store

OUT = config.ROOT / "data" / "scout.json"
MEDIA = "id,caption,media_product_type,like_count,comments_count,view_count,timestamp,permalink,media_url"
MAX_AGE_DAYS, MIN_AGE_DAYS = 120, 3      # recent enough to matter, old enough to have collected views
MIN_VIEWS, PER_PAGE, TOP = 500_000, 3, 15
WATCH, FRAMES = 10, 12                   # the best 10 are looked at, 12 small pictures each
SAME_PAGE_DAYS = 6                       # never two ideas from one page within a week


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


def rank(pages: list[dict], used: set[str], resting: set[str] = frozenset()) -> list[dict]:
    """The numbers choose: place by views counts double, place by likes counts once."""
    rows = []
    for p in pages:
        seen = [r for r in p["reels"] if r.get("view_count") and MIN_AGE_DAYS <= _age(r) <= MAX_AGE_DAYS]
        if not seen or p["page"] in resting:
            continue
        normal = statistics.median(r["view_count"] for r in seen)
        for r in seen:
            if r["view_count"] >= MIN_VIEWS and r.get("permalink") not in used:
                rows.append({"link": r["permalink"], "page": p["page"], "followers": p["followers"],
                             "views": r["view_count"], "likes": r.get("like_count"),
                             "comments": r.get("comments_count"), "posted": r["timestamp"][:10],
                             "times_normal": round(r["view_count"] / max(normal, 1), 1),
                             "caption": (r.get("caption") or "")[:220], "_video": r.get("media_url")})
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
    """Reels we already remade, or whose story the owner said no to."""
    plans = store.load(config.ROOT / "data" / "plans.json", [])
    posts = store.load(config.HISTORY_FILE, {}).get("robot_posts", {}).values()
    tried = [link for p in plans if p.get("stage") != "failed" for link in p.get("tried") or []]
    return {str(link or "").split(" ")[0] for link in [*tried, *(p.get("based_on") for p in posts)]} - {""}


def resting_pages() -> set[str]:
    since = (config.now_ist().date() - dt.timedelta(days=SAME_PAGE_DAYS)).isoformat()
    return {p.get("page") for p in store.load(config.ROOT / "data" / "plans.json", [])
            if p["date"] >= since and p.get("stage") == "posted"} - {None}


def public(row: dict) -> dict:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def look(row: dict, folder) -> str | None:
    """12 small pictures of one public reel, only so the agents understand what happens. The video itself is deleted at once."""
    import requests
    from PIL import Image
    from . import video
    if not row.get("_video"):
        return None
    clip, sheet = folder / f"ref{row['rank']}.mp4", folder / f"ref{row['rank']}.jpg"
    try:
        r = requests.get(row["_video"], timeout=90)
        r.raise_for_status()
        clip.write_bytes(r.content)
        length = video.duration(clip)
        row["seconds"] = round(length, 1)
        out = Image.new("RGB", (6 * 200, 2 * 356))
        for i in range(FRAMES):
            shot = folder / f"ref{row['rank']}_{i}.jpg"
            video.frame(clip, length * (i + .3) / FRAMES, shot)
            out.paste(Image.open(shot).convert("RGB").resize((200, 356)), (i % 6 * 200, i // 6 * 356))
            shot.unlink()
        out.save(sheet, quality=80)
        return f"work/{sheet.name}"
    except Exception as exc:
        print(f"could not look at {row['link']}:", config.scrub(str(exc))[:200])
        return None
    finally:
        clip.unlink(missing_ok=True)


def with_stories(folder) -> list[dict]:
    """The ranked reels, each with a plain description of what happens in it."""
    try:
        rows = scout()["top"]
    except Exception as exc:                  # Instagram trouble today: use the last good list
        print("Scout failed:", config.scrub(str(exc)))
        used, resting = used_links(), resting_pages()
        rows = [r for r in store.load(OUT, {}).get("top", []) if r["link"] not in used and r["page"] not in resting]
        if not rows:
            raise
    rows = rows[:WATCH]
    with ThreadPoolExecutor(4) as pool:
        sheets = dict(zip([r["rank"] for r in rows], pool.map(lambda r: look(r, folder), rows)))
    seen = [r for r in rows if sheets[r["rank"]]]

    def describe(group):
        try:
            asked = [{"rank": r["rank"], "sheet": sheets[r["rank"]], "seconds": r.get("seconds"), "caption": r["caption"]} for r in group]
            return claude.ask_json(claude.prompt("watch", reels=asked), tools=claude.READ_ONLY, timeout=600).get("reels", [])
        except Exception as exc:
            print("Describing failed:", config.scrub(str(exc)))
            return []

    with ThreadPoolExecutor(2) as pool:
        told = {str(t.get("rank")): t for part in pool.map(describe, [g for g in (seen[::2], seen[1::2]) if g]) for t in part}
    for r in rows:
        t = told.get(str(r["rank"]), {})
        r["story"] = t.get("what_happens") or "(could not be seen; do not guess)"
        r["habit"], r["fits_two_puppies"] = t.get("habit", ""), t.get("fits_two_puppies", "")
    print(f"looked at {len(seen)} reels, understood {len(told)}")
    return [public(r) for r in rows]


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
              "top": rank(pages, used_links(), resting_pages())}
    store.save(OUT, {**result, "top": [public(r) for r in result["top"]]})
    raw = {p["page"]: [[r["timestamp"][:16], r["view_count"], r.get("like_count")] for r in p["reels"]
                       if r.get("view_count")] for p in pages}
    (config.ROOT / "data" / "scout_times.json").write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
    if not result["top"]:
        raise RuntimeError(f"No reels could be ranked. {list(problems.items())[:2]}")
    print(f"read {len(pages)} pages, {sum(result['read'].values())} reels, {len(problems)} problems")
    return result
