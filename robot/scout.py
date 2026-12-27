"""Which couple reels are really winning? Reads the public numbers of other pages through Instagram's own
API (Business Discovery): views, likes, comments. Free. Instagram never shows other pages' SHARES to robots."""
import datetime as dt
import json
import statistics
import threading
from concurrent.futures import ThreadPoolExecutor

from . import claude, config, instagram, store

OUT = config.ROOT / "data" / "scout.json"        # today's ranking, easy to read
POOL = config.ROOT / "data" / "pool.json"        # every big reel seen so far, with its story, so nothing is read twice
MEDIA = "id,caption,media_product_type,like_count,comments_count,view_count,timestamp,permalink,media_url"
MAX_AGE_DAYS, MIN_AGE_DAYS = 120, 3      # recent enough to matter, old enough to have collected views
MIN_VIEWS, PER_PAGE, TOP = 500_000, 3, 20
WATCH, FRAMES = 10, 24                   # at most 10 new reels are looked at a day, 24 small pictures each
DEEP_PAGES = 5                           # pages read far back each day (the rest: newest 50 reels). Instagram limits reads per hour
SAME_PAGE_DAYS = 6                       # never two ideas from one page within a week


class LimitReached(RuntimeError):
    pass


def read_page(name: str, deep: bool) -> dict:
    """The newest 50 (deep: 200) reels of one public business/creator page."""
    reels, after, followers = [], "", None
    for _ in range(4 if deep else 1):
        cursor = f".after({after})" if after else ""
        try:
            got = instagram._get(config.IG_USER_ID, fields=f"business_discovery.username({name})"
                                 f"{{followers_count,media{cursor}.limit(50){{{MEDIA}}}}}")["business_discovery"]
        except RuntimeError as exc:
            if "request limit" in str(exc):
                raise LimitReached(str(exc)) from None
            raise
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


def add_to_pool(pool: dict, pages: list[dict]) -> None:
    """Newest numbers for every big reel; its story is kept."""
    for p in pages:
        seen = [r for r in p["reels"] if r.get("view_count") and r.get("permalink") and MIN_AGE_DAYS <= _age(r) <= MAX_AGE_DAYS]
        if not seen:
            continue
        normal = statistics.median(r["view_count"] for r in seen)
        for r in seen:
            if r["view_count"] >= MIN_VIEWS:
                pool[r["permalink"]] = {**pool.get(r["permalink"], {}),
                                        "link": r["permalink"], "page": p["page"], "followers": p["followers"],
                                        "views": r["view_count"], "likes": r.get("like_count"), "comments": r.get("comments_count"),
                                        "posted": r["timestamp"][:10], "times_normal": round(r["view_count"] / max(normal, 1), 1),
                                        "caption": (r.get("caption") or "")[:220], "_video": r.get("media_url")}
    oldest = (config.now_ist().date() - dt.timedelta(days=MAX_AGE_DAYS)).isoformat()
    for link in [k for k, r in pool.items() if r["posted"] < oldest]:
        del pool[link]


def rank(pool: dict, used: set[str], resting: set[str] = frozenset()) -> list[dict]:
    """The numbers choose: place by views counts double, place by likes counts once."""
    rows = [r for r in pool.values() if r["link"] not in used and r["page"] not in resting]
    by_views = {r["link"]: i for i, r in enumerate(sorted(rows, key=lambda r: -r["views"]))}
    by_likes = {r["link"]: i for i, r in enumerate(sorted(rows, key=lambda r: -(r["likes"] or 0)))}
    rows.sort(key=lambda r: 2 * by_views[r["link"]] + by_likes[r["link"]])
    out, count = [], {}
    for r in rows:                            # no single page may fill the list
        if count.get(r["page"], 0) < PER_PAGE:
            count[r["page"]] = count.get(r["page"], 0) + 1
            r["rank"] = len(out) + 1
            out.append(r)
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
    """24 small pictures of one public reel, only so the agents understand what happens. The video itself is deleted at once."""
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
        out = Image.new("RGB", (8 * 200, 3 * 356))
        for i in range(FRAMES):
            shot = folder / f"ref{row['rank']}_{i}.jpg"
            video.frame(clip, length * (i + .3) / FRAMES, shot)
            out.paste(Image.open(shot).convert("RGB").resize((200, 356)), (i % 8 * 200, i // 8 * 356))
            shot.unlink()
        out.save(sheet, quality=80)
        return f"work/{sheet.name}"
    except Exception as exc:
        print(f"could not look at {row['link']}:", config.scrub(str(exc))[:200])
        return None
    finally:
        clip.unlink(missing_ok=True)


def scout() -> tuple[dict, list[dict]]:
    """Read the pages and rank. Returns (all big reels, today's top list). Works from memory if Instagram says no."""
    names = json.loads((config.ROOT / "prompts" / "pages.json").read_text(encoding="utf-8"))["pages"]
    pool = store.load(POOL, {})
    used, resting = used_links(), resting_pages()
    unknown = list(dict.fromkeys(r["page"] for r in rank(pool, used, resting) if not r.get("story")))
    first = config.now_ist().toordinal() * 2 % len(names)
    rotating = (names[first:] + names[:first])[:DEEP_PAGES]
    deep = set(names) if not pool else set([*unknown, *rotating][:DEEP_PAGES])
    problems, limit = {}, threading.Event()

    def one(name):
        if limit.is_set():
            return None
        try:
            return read_page(name, name in deep)
        except LimitReached as exc:
            limit.set()
            problems["limit"] = config.scrub(str(exc))[:260]
        except Exception as exc:              # a page that is private, renamed or gone must not stop the rest
            problems[name] = config.scrub(str(exc))[:260]

    with ThreadPoolExecutor(4) as workers:
        pages = [p for p in workers.map(one, sorted(names, key=lambda n: n not in deep)) if p]
    add_to_pool(pool, pages)
    top = rank(pool, used, resting)
    save_pool(pool)
    store.save(OUT, {"at": config.now_ist().isoformat(timespec="minutes"), "read": {p["page"]: len(p["reels"]) for p in pages},
                     "problems": problems, "top": [public(r) for r in top]})
    print(f"read {len(pages)} pages, {len(pool)} big reels known, problems: {list(problems)}")
    if not top:
        raise RuntimeError(f"No reels could be ranked. {list(problems.items())[:2]}")
    return pool, top


def save_pool(pool: dict) -> None:
    store.save(POOL, {k: {a: b for a, b in public(r).items() if a != "rank"} for k, r in pool.items()})


def with_stories(folder) -> list[dict]:
    """The ranked reels, each with a plain description of what happens in it. Each reel is looked at only once, ever."""
    pool, top = scout()
    new = [r for r in top if not r.get("shots") and r.get("_video")][:WATCH]
    with ThreadPoolExecutor(4) as workers:
        sheets = dict(zip([r["rank"] for r in new], workers.map(lambda r: look(r, folder), new)))
    seen = [r for r in new if sheets[r["rank"]]]

    def describe(group):
        try:
            asked = [{"rank": r["rank"], "sheet": sheets[r["rank"]], "seconds": r.get("seconds"), "caption": r["caption"]} for r in group]
            return claude.ask_json(claude.prompt("watch", reels=asked), tools=claude.READ_ONLY, timeout=600).get("reels", [])
        except Exception as exc:
            print("Describing failed:", config.scrub(str(exc)))
            return []

    with ThreadPoolExecutor(2) as workers:
        told = {str(t.get("rank")): t for part in workers.map(describe, [g for g in (seen[::2], seen[1::2]) if g]) for t in part}
    for r in seen:
        t = told.get(str(r["rank"]), {})
        if t.get("what_happens"):
            r["shots"] = t.get("shots") or [t["what_happens"]]
            r["story"], r["habit"], r["fits_two_puppies"] = t["what_happens"], t.get("habit", ""), t.get("fits_two_puppies", "")
    save_pool(pool)
    known = [public(r) for r in top if r.get("story")][:12]
    print(f"looked at {len(seen)} new reels; {len(known)} of the top {len(top)} are understood")
    if not known:
        raise RuntimeError(f"I could not look at any of the top reels yet ({len(new)} had a video, {len(seen)} could be opened).")
    return known
