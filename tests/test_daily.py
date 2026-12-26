"""Plays whole days with a fake clock, fake emails, fake Claude, fake payments and a fake Instagram. Costs nothing.
Run:  python tests/test_daily.py"""
import datetime as dt
import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from robot import claude, config, crosspost, gemini, instagram, mailer, main, media, scout, sound, store, video  # noqa: E402

NOW = [dt.datetime(2026, 12, 28, 8, 5, tzinfo=config.IST)]
ROWS = [{"rank": i, "link": f"https://www.instagram.com/reel/AB{i}cd/", "page": f"page{i}", "followers": 9, "views": 40_000_000 // i,
         "likes": 900_000, "comments": 100, "posted": "2026-11-01", "times_normal": 9, "caption": "c", "story": "s", "habit": "h",
         "fits_two_puppies": "yes"} for i in range(1, 6)]


class World:
    """Everything outside the robot."""
    def __init__(self):
        self.root = Path(tempfile.mkdtemp())
        for d in ("prompts", "assets", "playbook.md"):
            (shutil.copytree if (REPO / d).is_dir() else shutil.copy)(REPO / d, self.root / d)
        c = config
        c.ROOT, c.WORK, c.STATE_FILE = self.root, self.root / "work", self.root / "state/today.json"
        c.HISTORY_FILE, c.SPEND_FILE = self.root / "data/history.json", self.root / "data/spend.json"
        c.PLAYBOOK, c.PROMPTS, c.ASSETS = self.root / "playbook.md", self.root / "prompts", self.root / "assets"
        c.WORK.mkdir()
        c.DRY_RUN, c.GITHUB_REPOSITORY, media.LOCAL = False, None, self.root / "media"
        self.mails, self.reply, self.paid, self.live, self.asked = [], (None, ""), [], [], []
        self.fail, self.bad_start, self.offer, self.refuse = set(), 0, 0, 0
        c.now_ist = lambda: NOW[0]
        claude.ask = lambda *a, **k: "lesson"
        self.real_prompt = REAL_PROMPT
        claude.prompt = self.prompt
        claude.ask_json = self.ask
        mailer.send = lambda subject, html, images=(), attachments=(): self.mails.append((subject, html, len(attachments)))
        mailer.find_reply = lambda code: self.take_reply(code)
        scout.with_stories = lambda folder: [dict(r) for r in ROWS]
        gemini.make_image = self.image
        gemini.make_video = self.video
        instagram.collect = lambda: {}
        instagram.post_reel = self.post
        instagram.posted_since = lambda when: self.live and ["x"] or []
        crosspost.everywhere = lambda *a: {"Facebook": "https://fb", "YouTube": "https://yt"}
        sound.mix = lambda raw, out, *a: (Path(out).write_bytes(b"w"), out)[1]
        video.finish = lambda raw, out, *a: (Path(out).write_bytes(b"v" * 50), out)[1]
        video.duration = lambda p: 10.03
        video.contact_sheet = lambda p, out, every=.5: (Path(out).write_bytes(b"s"), out)[1]
        video.frame = lambda p, at, out: (Path(out).write_bytes(b"f"), out)[1]

    def prompt(self, name, **kw):
        text = self.real_prompt(name, **kw)
        left = [w for w in text.split("{{")[1:]]
        assert not left, f"{name}: unfilled {left[0][:30]}"
        self.name = name
        return f"<{name}>" + text

    def ask(self, text, tools=None, timeout=0):
        name = text[1:text.index(">")]
        self.asked.append(name)
        if name in self.fail:
            raise RuntimeError("Claude error: usage limit reached")
        if name in ("judge", "revise"):
            self.offer += 1
            return {"title": f"Story {self.offer}", "based_on": ROWS[self.offer % 5]["link"].replace("www.", "") + "?x=1", "kept": "k", "changed": "c",
                    "hook_text": "He just wanted sleep", "script": [{"time": "0-3 sec", "what": "a"}], "caption": "cap", "hashtags": "#a #b"}
        if name in ("craft", "finalise"):
            return {"start_image_prompt": "pic", "video_prompt": "vid", "sound": {}}
        if name == "check_start":
            self.bad_start -= 1
            return {"ok": self.bad_start < 0, "problems": ["extra paw"], "fix": "two arms"}
        if name == "check_video":
            return {"ok": True, "until": "10", "sound": {"music_stop": 3}, "best_cover_second": 4, "summary": "fine", "issues": []}
        return {"title": "t", "why": "w", "story": "s"}

    def take_reply(self, code):
        assert code == store.load_state()["code"]
        got, self.reply = self.reply, (None, "")
        return got

    def image(self, prompt, out, references=None):
        assert references and references[0].exists()
        self.paid.append("image")
        store.record_spend("image", store.image_cost_usd())
        out.write_bytes(b"i")

    def video(self, prompt, first, last, out, seconds=None):
        assert first.exists() and last is None
        self.paid.append("video")
        store.record_spend("video", store.video_cost_usd())
        if "gemini" in self.fail:
            raise RuntimeError("Gemini returned no video")
        out.write_bytes(b"r")

    def post(self, url, caption, cover, backup=None, ms=None):
        if self.refuse:
            self.refuse -= 1
            raise RuntimeError("Instagram could not process the video")
        self.live.append(caption)
        return {"media_id": f"m{len(self.live)}", "permalink": "https://ig"}

    # --- time ---
    def tick(self, hour, minute=0, reply=None, day=28):
        NOW[0] = dt.datetime(2026, 12, day, hour, minute, tzinfo=config.IST)
        if reply:
            self.reply = reply
        try:
            main.inbox()
        except Exception as exc:
            main.stopped("inbox", exc)
        return self.stage()

    def stage(self):
        return store.load_state().get("stage")


REAL_PROMPT, REAL_STORIES = claude.prompt, scout.with_stories


def happy():
    w = World()
    assert w.tick(7, 45) is None
    assert w.tick(8, 5) == "awaiting_script" and not w.paid
    subject, body, _ = w.mails[-1]
    assert "YES or NO" in subject and "instagram.com/reel/AB2cd/'>watch it here" in body and "20.0M views" in body and "about ₹68" in body, body
    assert w.tick(9) == "awaiting_script"
    assert w.tick(10, reply=("yes", "")) == "awaiting_video" and w.paid == ["image", "video"]
    assert w.mails[-1][2] == 1 and "at 7 PM" in w.mails[-1][1]
    assert w.tick(11, reply=("yes", "")) == "approved" and not w.live
    assert w.tick(18, 50) == "approved" and not w.live
    assert w.tick(19, 5) == "posted" and len(w.live) == 1
    assert w.tick(20) == "posted" and len(w.live) == 1 and w.paid == ["image", "video"]
    plans = json.loads((w.root / "data/plans.json").read_text(encoding="utf-8"))
    assert plans[-1]["stage"] == "posted" and scout.resting_pages() == {"page2"} and len(scout.used_links()) == 1
    assert w.tick(8, 1, day=29) == "awaiting_script"


def no_words():
    w = World()
    w.tick(8, 5)
    for h in (9, 10, 11):
        assert w.tick(h, reply=("no", "funnier")) == "awaiting_script"
    assert w.tick(12, reply=("no", "")) == "skipped" and not w.paid
    assert len(store.load_state()["tried"]) == 4 and w.tick(13) == "skipped"


def bad_picture():
    w = World()
    w.bad_start = 2
    w.tick(8, 5)
    assert w.tick(9, reply=("yes", "")) == "awaiting_picture" and w.paid == ["image", "image"]
    assert w.tick(10, reply=("yes", "")) == "awaiting_video" and w.paid == ["image", "image", "video"]
    assert w.tick(11, reply=("no", "")) == "skipped" and not w.live
    w = World()
    w.bad_start = 1
    w.tick(8, 5)
    assert w.tick(9, reply=("yes", "")) == "awaiting_video" and w.paid == ["image", "image", "video"]


def claude_limit():
    w = World()
    w.fail = {"judge"}
    assert w.tick(8, 5) == "failed" and w.tick(8, 20) == "failed"
    w.fail = set()
    assert w.tick(9, 10) == "awaiting_script"
    w.fail = {"finalise"}
    assert w.tick(10, reply=("yes", "")) == "failed" and not w.paid
    w.fail = set()
    assert w.tick(10, 20) == "failed" and w.tick(10, 50) == "awaiting_video" and w.paid == ["image", "video"]
    w = World()
    w.tick(8, 5)
    w.fail = {"revise"}
    assert w.tick(9, reply=("no", "shorter")) == "failed"
    w.fail = set()
    assert w.tick(10) == "awaiting_script" and store.load_state()["scripts"] == 2


def crashes():
    w = World()
    w.tick(8, 5)
    broken, video.finish = video.finish, lambda *a: 1 / 0
    assert w.tick(9, reply=("yes", "")) == "failed" and w.paid == ["image", "video"]
    video.finish = broken
    assert w.tick(10) == "awaiting_video" and w.paid == ["image", "video"]            # finished without paying again
    w = World()
    w.fail = {"gemini"}
    w.tick(8, 5)
    assert w.tick(9, reply=("yes", "")) == "failed" and w.paid == ["image", "video"]
    w.fail = set()
    assert w.tick(11) == "failed" and w.tick(15) == "failed" and w.paid == ["image", "video"]   # a paid step is never repeated
    w = World()
    w.tick(8, 5)
    state = store.load_state()
    main.set_stage(state, "making_video")                                              # killed in the middle of paying
    assert w.tick(8, 40) == "making_video" and w.tick(10) == "failed" and w.tick(12) == "failed" and not w.paid


def posting():
    w = World()
    w.tick(8, 5)
    w.tick(9, reply=("yes", ""))
    w.refuse = 1
    assert w.tick(20, reply=("yes", "")) == "approved" and not w.live
    assert w.tick(20, 15) == "posted" and len(w.live) == 1
    w = World()
    w.tick(8, 5)
    w.tick(9, reply=("yes", ""))
    w.refuse = 9
    for m in (0, 15, 30, 45):
        w.tick(20, m, reply=("yes", "") if m == 0 else None)
    assert w.stage() == "failed" and not w.live
    w = World()                                                                       # it went live although Instagram reported a problem
    w.tick(8, 5)
    w.tick(9, reply=("yes", ""))
    w.refuse = 1
    w.tick(20, reply=("yes", ""))
    w.live.append("already")
    w.tick(20, 15), w.tick(20, 30), w.tick(20, 45)
    assert len(w.live) == 1


def again_late_budget():
    w = World()
    w.tick(8, 5)
    w.tick(9, reply=("yes", ""))
    assert w.tick(10, reply=("again", "slower")) == "awaiting_video" and w.paid == ["image", "video"] * 2
    assert "AGAIN" not in w.mails[-1][1]
    assert w.tick(11, reply=("again", "x")) == "skipped" and len(w.paid) == 4
    w = World()
    w.tick(8, 5)
    assert w.tick(22, 5, reply=("yes", "")) == "skipped" and not w.paid
    w = World()
    store.record_spend("old", 2450 / config.USD_TO_INR)
    w.tick(8, 5)
    assert "nearly used" in w.mails[-1][1] and w.tick(9, reply=("yes", "")) == "skipped" and not w.paid
    w = World()
    w.tick(8, 5)
    assert w.tick(9, reply=("unclear", "hmm")) == "awaiting_script" and "didn't understand" in w.mails[-1][0]
    assert w.tick(23, 5) == "skipped"
    w = World()
    assert w.tick(19) is None and w.tick(14, day=29) == "awaiting_script"             # a late timer still gives a story


def numbers():
    """Ranking, memory of stories, and Instagram's hourly limit."""
    w = World()
    scout.with_stories, scout.OUT, scout.POOL = REAL_STORIES, w.root / "data/scout.json", w.root / "data/pool.json"
    names = json.loads((w.root / "prompts/pages.json").read_text())["pages"]
    calls, blocked = [], [False]

    def get(path, fields="", **kw):
        calls.append(fields)
        if blocked[0]:
            raise RuntimeError('403 {"message":"(#4) Application request limit reached"}')
        name = fields.split("username(")[1].split(")")[0]
        n = names.index(name) + 1
        when = lambda d: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=d)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        reel = lambda i, d, v: {"permalink": f"https://www.instagram.com/reel/{name.replace('.', '')}{i}/", "timestamp": when(d), "view_count": v,
                                "like_count": v // 50, "caption": "c", "media_url": "https://v"}
        old = "after(" in fields
        data = [reel(9, 60, 50_000_000 // n)] if old else [reel(1, 1, 90_000_000), reel(2, 10, 9_000_000 // n), reel(3, 11, 1000)]
        return {"business_discovery": {"followers_count": 5, "media": {"data": data, "paging": {} if old else {"cursors": {"after": "Z"}}}}}

    instagram._get = get
    scout.look = lambda row, folder: "work/x.jpg"
    asked = []

    def ask(text, tools=None, timeout=0):
        ranks = [r["rank"] for r in json.loads(text.split("```json")[1].split("```")[0])]
        asked.extend(ranks)
        return {"reels": [{"rank": r, "what_happens": f"story {r}", "habit": "h", "fits_two_puppies": "yes"} for r in ranks]}

    claude.ask_json = ask
    first = scout.with_stories(w.root / "work")
    assert first[0]["views"] == 50_000_000 and first[0]["rank"] == 1 and len(first) == 10 and "_video" not in first[0]
    assert len(calls) == 60 and sorted(asked) == list(range(1, 11))                  # first day: everything
    assert "https://v" not in (w.root / "data/pool.json").read_text()
    calls.clear(), asked.clear()
    second = scout.with_stories(w.root / "work")
    assert len(calls) == 35 and not set(asked) & set(range(1, 11)) and second[0]["story"] == "story 1"
    blocked[0] = True
    calls.clear()
    third = scout.with_stories(w.root / "work")                                       # limit reached: stop asking, use memory
    assert len(calls) <= 4 and third[0]["link"] == first[0]["link"]
    store.save(w.root / "data/plans.json", [{"date": config.today_str(), "stage": "skipped", "tried": [first[0]["link"]]},
                                            {"date": config.today_str(), "stage": "posted", "page": first[1]["page"], "tried": []}])
    fourth = scout.with_stories(w.root / "work")
    assert first[0]["link"] not in [r["link"] for r in fourth] and first[1]["page"] not in [r["page"] for r in fourth]


def replies():
    for text, want in (("Yes", "yes"), ("YES!\n\nOn Mon, Tishzo wrote:\n> NO", "yes"), ("No, make it funnier", "no"), ("AGAIN slower", "again"),
                       ("ok", "yes"), ("what is this", None)):
        assert mailer.parse_reply(text)[0] == want, text


if __name__ == "__main__":
    for test in (happy, no_words, bad_picture, claude_limit, crashes, posting, again_late_budget, replies, numbers):
        test()
        print("ok ", test.__name__)
