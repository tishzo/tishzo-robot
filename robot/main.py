"""The daily robot.  python -m robot.main <morning | inbox | post | weekly | test-email | check>

morning : read our numbers -> rank other pages' couple reels by views and likes -> agents write OUR story -> email 1
inbox   : read your YES/NO -> (YES) perfect prompt, start picture, 10 s video, sound, text -> email 2 -> (YES) approved
post    : 7 PM -> post the approved reel to Instagram, Facebook and YouTube with the AI label
Nothing is paid for before the YES to email 1, and nothing is posted before the YES to email 2.
"""
import datetime as dt
import html
import json
import re
import secrets
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

from . import claude, config, mailer, media, store, video

ROLES = {
    "Numbers Agent": "You trust only numbers: views, likes, comments, and how far a reel beat its own page's normal. The best-ranked "
                     "reel wins unless two puppies truly cannot act it.",
    "Couple Agent": "You are 24 and in a relationship. You scroll Reels at 11 PM, decide in one second, and only send a reel to your "
                    "partner when you think 'this is literally us'.",
    "Filming Agent": "You film 10-second AI clips and know what breaks: many actions, objects changing hands, dogs leaving the picture, "
                     "tangled paws. You pick the story that is strongest when it is simple.",
}
REVIEWERS = {
    "Prompt Doctor": "You know how AI video goes wrong: extra paws, merged bodies, dogs changing look, actions happening too early, "
                     "too late or not at all, vague words.",
    "First-Time Viewer": "You have never seen this page. You watch once, on a phone, without sound. You must understand the joke in "
                         "the first second and see both faces change.",
}
SKIPPED_STAGES = ("posted", "skipped", "failed")
BUSY_STAGES = ("planning", "writing", "making_picture", "making_video", "finishing", "publishing")
FREE_STAGES = {"planning": "planning", "writing": "writing", "finishing": "finishing"}   # safe to try again: nothing is paid twice
MAX_TRIES = 3
FIRST_HOUR_IST, LAST_START_HOUR_IST = 8, 18     # the morning job may start between these hours
LAST_PAID_HOUR_IST = 22        # no new paid work after 10 PM: it could not be approved in time
STUCK_MINUTES = 70             # a busy stage older than this means the job was killed
PLAN_KEYS = ["title", "based_on", "kept", "changed", "hook_text", "script", "caption", "hashtags"]
COUPLE = "assets/characters/couple.jpg"          # what our two puppies look like


# --- helpers -------------------------------------------------------------------
def work() -> Path:
    config.WORK.mkdir(exist_ok=True)
    return config.WORK


def new_code() -> str:
    return f"TZ{config.now_ist():%m%d}-{secrets.token_hex(2).upper()}"


def history_for_prompt() -> list:
    history = store.load(config.HISTORY_FILE, {"reels": {}, "robot_posts": {}})
    plans = history.get("robot_posts", {})
    rows = []
    for media_id, reel in history.get("reels", {}).items():
        rows.append({"posted": reel.get("posted"), "link": reel.get("permalink"),
                     "plan": plans.get(media_id), "latest": reel.get("latest"),
                     "checkpoints": reel.get("checkpoints"), "comments": reel.get("comments", [])[:5]})
    return sorted(rows, key=lambda r: r["posted"] or "")[-15:]


def recent_plans() -> list:
    return [p for p in store.load(config.ROOT / "data" / "plans.json", []) if p["date"] >= "2026-12-26"
            and p.get("based_on")][-30:]


def log_plan(state: dict) -> None:
    path = config.ROOT / "data" / "plans.json"
    plans = [p for p in store.load(path, []) if p["date"] != state["date"]]
    plan = state.get("plan", {})
    if plan:
        plans.append({"date": state["date"], **{k: plan.get(k) for k in ("title", "moment", "based_on", "page", "setting", "hook_text")},
                      "tried": state.get("tried", []), "stage": state.get("stage"), "feedback": state.get("feedback", [])})
    store.save(path, plans)


def recent_feedback() -> list:
    return [f for p in recent_plans() for f in p.get("feedback", [])][-8:]


def set_stage(state: dict, stage: str) -> None:
    """Change the stage and save at once, so a crash never repeats paid work."""
    state["stage"] = stage
    state["stage_at"] = config.now_ist().isoformat(timespec="seconds")
    store.save_state(state)


def minutes_in_stage(state: dict) -> float:
    at = state.get("stage_at")
    if not at:
        return 0.0
    return (config.now_ist() - dt.datetime.fromisoformat(at)).total_seconds() / 60


def caption_text(plan: dict) -> str:
    """Caption + at most 5 hashtags (Instagram's limit)."""
    tags = [t if t.startswith("#") else f"#{t}" for t in plan.get("hashtags", [])][:5]
    return f"{plan.get('caption', '')}\n\n{' '.join(tags)}".strip()


def esc(text) -> str:
    return html.escape(str(text or ""))


def money_line() -> str:
    return (f"Spent this month: ₹{store.spent_this_month_inr():.0f} of ₹{config.MONTHLY_BUDGET_INR:.0f} "
            f"limit.")


def email_shell(body: str) -> str:
    return (f"<div style='font-family:Arial,sans-serif;max-width:640px;font-size:15px;color:#222'>"
            f"{body}<p style='color:#888;font-size:12px'>{money_line()}</p></div>")


def placeholder(text: str, out: Path) -> Path:
    """Used in DRY_RUN instead of paying for a real picture."""
    img = Image.new("RGB", (540, 960), (255, 236, 200))
    draw = ImageDraw.Draw(img)
    words, line, y = text.split(), "", 40
    for word in words:
        if len(line) + len(word) > 38:
            draw.text((24, y), line, fill="black")
            line, y = "", y + 18
        line += word + " "
    draw.text((24, y), line, fill="black")
    img.save(out)
    return out


# --- morning --------------------------------------------------------------------
def learn() -> str:
    try:
        from . import instagram
        instagram.collect()
    except Exception as exc:                 # keep going with the numbers we already have
        print("Could not read Instagram numbers:", exc)
    report = f"reports/{config.today_str()}.md"
    followers = dict(list(store.load(config.HISTORY_FILE, {}).get("followers", {}).items())[-14:])
    return claude.ask(claude.prompt("learn", date=config.today_str(), history=history_for_prompt(),
                                    feedback=recent_feedback(), report_path=report,
                                    followers=followers or "(not recorded yet)"),
                      tools=claude.READ_ONLY + claude.EDIT)


def md_to_html(text: str) -> str:
    """Tiny markdown -> email HTML (headings, bullets, bold)."""
    out = []
    for line in text.splitlines():
        line = esc(line.strip())
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        if not line:
            continue
        if line.startswith("#"):
            out.append(f"<p style='margin:12px 0 4px'><b>{line.lstrip('#').strip()}</b></p>")
        elif line.startswith(("- ", "* ")):
            out.append(f"<div style='margin-left:12px'>• {line[2:]}</div>")
        else:
            out.append(f"<p style='margin:4px 0'>{line}</p>")
    return "\n".join(out)


def daily_report(lesson: str) -> None:
    """Morning email: latest numbers for recent reels + today's lesson."""
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    reels = sorted(history.get("reels", {}).values(), key=lambda r: r.get("posted", ""), reverse=True)[:8]
    cols = [("views", "Views"), ("likes", "Likes"), ("comments", "Comments"), ("shares", "Shares"),
            ("share_rate", "Share %"), ("saved", "Saves"), ("avg_watch_seconds", "Avg watch (s)"),
            ("watch_pct", "Watch %"), ("reels_skip_rate", "Skip %")]
    cell = "style='padding:4px 8px;border-bottom:1px solid #eee;text-align:right'"
    rows = ""
    for r in reels:
        m = r.get("latest", {})
        when = (r.get("posted") or "")[:10]
        link = f"<a href='{esc(r.get('permalink'))}'>{when}</a>" if r.get("permalink") else when
        rows += (f"<tr><td style='padding:4px 8px;border-bottom:1px solid #eee'>{link}</td>"
                 + "".join(f"<td {cell}>{esc(m.get(k, '-'))}</td>" for k, _ in cols) + "</tr>")
    table = ("<table style='border-collapse:collapse;font-size:13px'><tr><th style='text-align:left;"
             "padding:4px 8px'>Posted</th>" + "".join(f"<th style='padding:4px 8px'>{n}</th>" for _, n in cols)
             + f"</tr>{rows}</table>") if rows else "<p>No reel numbers yet.</p>"
    card = config.ROOT / "reports" / f"{config.today_str()}.md"
    card_html = md_to_html(card.read_text(encoding="utf-8")) if card.exists() else ""
    body = (f"<h2>Tishzo daily report · {config.today_str()}</h2>"
            f"<p style='font-size:16px'><b>Lesson:</b> {esc(lesson.strip()[:400])}</p>"
            f"{table}{card_html}"
            f"<p style='color:#666;font-size:13px'>Today's story comes in a separate email.</p>")
    mailer.send(f"[Tishzo] Daily report {config.today_str()}", email_shell(body))


# --- the story --------------------------------------------------------------------
def human(n) -> str:
    n = n or 0
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}K" if n >= 1e3 else str(n)


def shortcode(link) -> str:
    found = re.search(r"/(?:reel|reels|p)/([\w-]+)", str(link or ""))
    return found.group(1) if found else ""


def script_from(text: str, choices: list[dict]) -> dict:
    """Ask Claude for a script. It must name a real reel from the list; the numbers in the email come from Instagram, never from Claude."""
    by_code = {shortcode(r["link"]): r for r in choices}
    problem = ""
    for _ in range(2):
        plan = claude.ask_json(text + problem)
        missing = [k for k in PLAN_KEYS if not plan.get(k)]
        source = by_code.get(shortcode(plan.get("based_on")))
        if not missing and source and all(isinstance(b, dict) and b.get("what") for b in plan["script"]):
            if isinstance(plan["hashtags"], str):
                plan["hashtags"] = plan["hashtags"].split()
            plan["based_on"], plan["page"] = source["link"], source["page"]
            plan["numbers"] = {k: source.get(k) for k in ("views", "likes", "comments", "posted", "rank")}
            return plan
        problem = (f"\n\nYour last answer was not usable. Missing: {missing or 'nothing'}. \"based_on\" must be copied exactly from the "
                   "list, and every script line needs \"time\" and \"what\".")
    raise RuntimeError(f"Claude's script was not usable (missing {missing}, link {plan.get('based_on')!r}).")


def find_story(state: dict) -> dict:
    """Numbers first: rank the reels, look at the best ones, then three agents pitch OUR version, attack each other, and one is chosen."""
    from . import scout as step
    choices = step.with_stories(work())
    state["choices"] = choices
    store.save_state(state)
    context = dict(date=config.today_str(), playbook=config.PLAYBOOK.read_text(encoding="utf-8"),
                   recent=recent_plans(), feedback=recent_feedback())

    def ask_all(kind, **extra):
        def one(role):
            try:
                return {**claude.ask_json(claude.prompt(kind, role=role, role_brief=ROLES[role], **extra)), "agent": role}
            except Exception as exc:          # one agent failing must not lose the day
                print(f"{role} {kind} failed:", config.scrub(str(exc)))
        with ThreadPoolExecutor(3) as pool:
            return [a for a in pool.map(one, ROLES) if a]

    pitches = ask_all("pitch", scout=choices, history=history_for_prompt(), **context)
    if not pitches:
        raise RuntimeError("No agent could pitch a story today.")
    attacks = ask_all("attack", pitches=pitches) if len(pitches) > 1 else []
    plan = script_from(claude.prompt("judge", pitches=pitches, attacks=attacks, **context), choices)
    state["pitches"] = [{k: p.get(k) for k in ("agent", "title", "based_on", "story", "hook_text")} for p in pitches]
    log = [f"# Story research {config.today_str()}", "## Best reels by numbers"]
    log += [f"{r['rank']}. {r['link']} ({r['page']}): {human(r['views'])} views, {human(r['likes'])} likes. {r.get('story', '')}" for r in choices]
    log += ["## Pitches"] + [f"- **{p['agent']}**: {p.get('title')}: {p.get('why')}" for p in pitches]
    log += ["## Chosen", f"{plan['title']}: {plan.get('why_it_won')}"]
    out = config.ROOT / "research" / f"{config.today_str()}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(log), encoding="utf-8")
    return plan


def cost_line() -> str:
    video_cost, picture = store.video_cost_usd() * config.USD_TO_INR, store.image_cost_usd() * config.USD_TO_INR
    enough = store.can_spend(video_cost + 2 * picture)
    return (f"about ₹{video_cost + picture:.0f}" + ("" if enough else
            f". <b style='color:#b00'>But this month's limit of ₹{config.MONTHLY_BUDGET_INR:.0f} is nearly used, so I can't make it</b>"))


def send_script(state: dict) -> None:
    """Email 1: the story in simple words and the original reel. Nothing has been paid for yet."""
    plan, n = state["plan"], state["plan"]["numbers"]
    state["scripts"] = state.get("scripts", 0) + 1
    state["tried"] = [*state.get("tried", []), plan["based_on"]]
    state["code"] = new_code()
    lines = "".join(f"<tr><td style='padding:6px 12px 6px 0;color:#888;white-space:nowrap;vertical-align:top'>{esc(b.get('time'))}</td>"
                    f"<td style='padding:6px 0'>{esc(b['what'])}</td></tr>" for b in plan["script"])
    body = (f"<h2>Today's story: {esc(plan['title'])}</h2>"
            f"<p style='background:#f6f3ee;padding:12px;border-radius:8px'><b>The original reel:</b> "
            f"<a href='{esc(plan['based_on'])}'>watch it here</a> (@{esc(plan['page'])})<br>"
            f"{human(n['views'])} views · {human(n['likes'])} likes · {human(n['comments'])} comments · posted {esc(n['posted'])}</p>"
            f"<p><b>Our story:</b></p><table>{lines}</table>"
            f"<p><b>Words on the video:</b> {esc(plan['hook_text'])}</p>"
            f"<p><b>Same as the original:</b> {esc(plan['kept'])}<br><b>Ours:</b> {esc(plan['changed'])}</p>"
            f"<p><b>Caption:</b> {esc(caption_text(plan))}</p>"
            f"<p style='font-size:17px'>Reply <b>YES</b> to make the video ({cost_line()}).<br>"
            f"Reply <b>NO</b> for another story, or NO + what to change. That is free.</p>")
    mailer.send(f"[Tishzo {state['code']}] Today's story: {plan['title']}. YES or NO?", email_shell(body))
    set_stage(state, "awaiting_script")
    log_plan(state)


def new_script(state: dict, words: str) -> None:
    """The owner said NO to the story: write another one (free)."""
    set_stage(state, "planning")
    old = state["plan"]
    state["plan"] = script_from(claude.prompt("revise", feedback=words, plan={k: old.get(k) for k in PLAN_KEYS + ["moment", "setting", "why_it_won", "yt_title"]},
                                              recent=recent_plans(), pitches=state.get("pitches", []),
                                              scout=state["choices"], tried=state.get("tried", [])), state["choices"])
    send_script(state)


def morning() -> None:
    old = store.load_state()
    today = config.today_str()
    same_day = old.get("date") == today
    if same_day and not (old.get("stage") == "failed" and old.get("failed_in") == "planning"
                         and old.get("morning_tries", 0) < MAX_TRIES):
        print("Morning already ran today; nothing to do.")
        return
    if old and not same_day and old.get("stage") not in SKIPPED_STAGES:
        old["stage"] = "skipped"
        log_plan(old)
    keep = {k: old[k] for k in ("reports_sent", "lesson", "error_keys", "scripts", "tried", "feedback") if k in old} if same_day else {}
    state = {"date": today, "feedback": [], "video_makes": 0, **keep,
             "morning_tries": (old.get("morning_tries", 0) if same_day else 0) + 1}
    set_stage(state, "planning")
    if not state.get("reports_sent"):
        try:
            state["lesson"] = learn()
        except Exception as exc:             # no lesson today is fine; keep going
            print("Learning step failed:", config.scrub(str(exc)))
            state["lesson"] = "(Could not analyse the numbers today.)"
        try:
            daily_report(state["lesson"])
            if config.now_ist().weekday() == 6:  # Sunday
                weekly()
        except Exception as exc:             # a report problem must not stop today's reel
            print("Report failed:", config.scrub(str(exc)))
        state["reports_sent"] = True
        store.save_state(state)
    if not config.DAILY_STORY:                # switched off: reports only
        set_stage(state, "skipped")
        return
    state["plan"] = find_story(state)
    send_script(state)


# --- picture, video, sound -----------------------------------------------------------
def shown(plan: dict) -> dict:
    """The part of the plan the prompt writers and checkers need."""
    return {k: plan.get(k) for k in ("title", "kept", "changed", "moment", "setting", "hook_text", "script", "prompts") if plan.get(k)}


def write_prompts(state: dict) -> None:
    """Free: one agent writes the prompts, two try to break them, one fixes them."""
    set_stage(state, "writing")
    state["write_tries"] = state.get("write_tries", 0) + 1
    store.save_state(state)
    plan = state["plan"]
    script = shown({**plan, "prompts": None})
    draft = claude.ask_json(claude.prompt("craft", plan=script, wish=state.get("video_wish") or "(nothing)"))

    def review(role):
        try:
            return claude.ask_json(claude.prompt("review", role=role, role_brief=REVIEWERS[role], plan=script, craft=draft))
        except Exception as exc:
            print(f"{role} failed:", config.scrub(str(exc)))

    with ThreadPoolExecutor(2) as pool:
        reviews = [r for r in pool.map(review, REVIEWERS) if r]
    final = claude.ask_json(claude.prompt("finalise", plan=script, craft=draft, reviews=reviews))
    if not final.get("start_image_prompt") or not final.get("video_prompt"):
        raise RuntimeError("The final prompts were incomplete; nothing was paid for.")
    plan["prompts"] = final
    store.save_state(state)


def make_start(state: dict) -> bool:
    """The first frame (about ₹5, at most two tries). Returns False if neither is good enough to pay for the video."""
    prompts, folder, fix = state["plan"]["prompts"], work(), ""
    for attempt in range(2):
        set_stage(state, "making_picture")    # saved BEFORE paying, so a crash never pays twice
        out = folder / "start.jpg"
        text = prompts["start_image_prompt"] + (f"\nVery important: {fix}" if fix else "")
        if config.DRY_RUN:
            placeholder(text, out)
        else:
            from . import gemini
            gemini.make_image(text, out, references=[config.ROOT / COUPLE])
        state["start_sha"] = media.save([out], fresh=attempt == 0)
        store.save_state(state)
        try:
            check = claude.ask_json(claude.prompt("check_start", couple=COUPLE, start="work/start.jpg", wanted=prompts["start_image_prompt"]),
                                    tools=claude.READ_ONLY, timeout=420)
        except Exception as exc:              # cannot check: let the owner look instead of paying blindly
            check = {"ok": False, "problems": ["I could not check the picture myself: " + config.scrub(str(exc))[:120]]}
            state["start_check"] = check
            return False
        state["start_check"] = check
        if is_ok(check):
            return True
        fix = check.get("fix") or "; ".join(map(str, check.get("problems", [])))
    return False


def is_ok(check: dict) -> bool:
    return str(check.get("ok")).lower() == "true"


def ask_about_start(state: dict) -> None:
    """The picture is not right: stop before the expensive part and let the owner decide."""
    state["code"] = new_code()
    problems = "".join(f"<li>{esc(p)}</li>" for p in state["start_check"].get("problems", []))
    picture = media.fetch(state["start_sha"], "start.jpg", work() / "start.jpg")
    mailer.send(f"[Tishzo {state['code']}] Please check this picture first. YES or NO?", email_shell(
        f"<h2>I stopped before paying for the video</h2><p>The first picture may not be right:</p><ul>{problems}</ul>"
        f"<img src='{{img0}}' width='280' style='border-radius:8px'>"
        f"<p style='font-size:17px'>Reply <b>YES</b> to make the video with this picture (about "
        f"₹{store.video_cost_usd() * config.USD_TO_INR:.0f}), or <b>NO</b> to stop for today.</p>"), images=[picture])
    set_stage(state, "awaiting_picture")


def film(state: dict) -> None:
    """The one paid video. It is saved online straight after paying, so later (free) steps can be repeated."""
    folder = work()
    start = media.fetch(state["start_sha"], "start.jpg", folder / "start.jpg")
    state["video_makes"] = state.get("video_makes", 0) + 1
    set_stage(state, "making_video")          # saved BEFORE paying, so a crash never pays twice
    raw = folder / "raw.mp4"
    if config.DRY_RUN:
        raw.write_bytes((folder / "sample.mp4").read_bytes())
    else:
        from . import gemini
        gemini.make_video(state["plan"]["prompts"]["video_prompt"], start, None, raw)
    state["raw_sha"] = media.save([raw], fresh=False)
    state["finish_tries"] = 0
    set_stage(state, "finishing")


def finish_reel(state: dict) -> None:
    """Free: check every half second, trim, add sound and words, send email 2."""
    set_stage(state, "finishing")
    state["finish_tries"] = state.get("finish_tries", 0) + 1
    store.save_state(state)
    plan, folder = state["plan"], work()
    raw = media.fetch(state["raw_sha"], "raw.mp4", folder / "raw.mp4")
    length = video.duration(raw)
    video.contact_sheet(raw, folder / "sheet.jpg")
    try:
        check = claude.ask_json(claude.prompt("check_video", sheet="work/sheet.jpg", couple=COUPLE, seconds=f"{length:.0f}", plan=shown(plan)),
                                tools=claude.READ_ONLY, timeout=420)
    except Exception as exc:                 # the checker failing must not waste the paid video
        print("Video check failed:", config.scrub(str(exc)))
        check = {"ok": True, "summary": "I could not check this one myself, so please look closely.", "issues": []}
    state["check"] = check
    from . import sound
    until = sound.number(check.get("until"), length)
    until = min(max(until, 7.0), length)
    wav = sound.mix(raw, folder / "sound.wav", until, check.get("sound") or plan["prompts"].get("sound") or {})
    final = video.finish(raw, folder / "reel.mp4", plan["hook_text"], wav, until)
    state["actual_seconds"] = round(video.duration(final), 2)
    sheet = video.contact_sheet(final, folder / "sheet.jpg")
    cover = video.frame(final, min(max(sound.number(check.get("best_cover_second"), 0), 0), until - 0.5), folder / "cover.jpg")
    state["video_sha"] = media.save([final, sheet, cover], fresh=False)
    state["code"] = new_code()
    issues = "".join(f"<li>{esc(i)}</li>" for i in check.get("issues", []))
    late = config.now_ist().hour >= config.POST_HOUR_IST
    again = (f"<br>Reply <b>AGAIN</b> + what to change for one new video (about ₹{store.video_cost_usd() * config.USD_TO_INR:.0f} more)."
             if state["video_makes"] < config.MAX_VIDEO_MAKES else "")
    body = (f"<h2>Your video: {esc(plan['title'])}</h2>"
            f"<p>The video is attached. Please watch it with sound. Below is one picture every half second.</p>"
            f"<img src='{{img0}}' width='600' style='border-radius:8px'>"
            f"<p><b>My check:</b> {'' if is_ok(check) else '<b style=color:#b00>I see a problem.</b> '}{esc(check.get('summary'))}</p>"
            + (f"<ul>{issues}</ul>" if issues else "") +
            f"<p><b>Caption:</b> {esc(caption_text(plan))}</p>"
            f"<p>The original: <a href='{esc(plan.get('based_on'))}'>watch it here</a></p>"
            f"<p style='font-size:17px'>Reply <b>YES</b> to post it {'now' if late else 'at 7 PM'}.<br>"
            f"Reply <b>NO</b> to not post it. Nothing more is spent.{again}</p>")
    attach = [final] if final.stat().st_size < 17 * 1024 * 1024 else []     # Gmail's limit is 25 MB after encoding
    if not attach:
        body += f"<p><a href='{esc(media.url(state['video_sha'], 'reel.mp4'))}'>Open the video</a></p>"
    mailer.send(f"[Tishzo {state['code']}] Your video: {plan['title']}. YES to post?", email_shell(body), images=[sheet], attachments=attach)
    set_stage(state, "awaiting_video")
    log_plan(state)


def produce(state: dict) -> None:
    """After the YES to the story: prompts (free) -> start picture -> video -> sound and words -> email 2."""
    needed = (store.video_cost_usd() + 2 * store.image_cost_usd()) * config.USD_TO_INR
    if not store.can_spend(needed):
        skip(state, f"This month's limit of ₹{config.MONTHLY_BUDGET_INR:.0f} is nearly used, so I did not start the video.")
        return
    write_prompts(state)
    if not make_start(state):
        ask_about_start(state)
        return
    film(state)
    finish_reel(state)


# --- inbox ------------------------------------------------------------------------
def inbox() -> None:
    state = store.load_state()
    now = config.now_ist()
    hour = now.hour
    if hour >= config.POST_HOUR_IST + 1 and state.get("collected_on") != config.today_str() \
            and state.get("date") == config.today_str():
        # Numbers are also read in the evening, so "24h" really means ~24 hours (not ~38).
        try:
            from . import instagram
            instagram.collect()
        except Exception as exc:
            print("Evening numbers failed:", config.scrub(str(exc)))
        state["collected_on"] = config.today_str()
        store.save_state(state)
    if state.get("date") != config.today_str():
        if FIRST_HOUR_IST <= hour < LAST_START_HOUR_IST:
            morning()
        return
    stage = state.get("stage")
    if stage in BUSY_STAGES:
        if minutes_in_stage(state) <= STUCK_MINUTES:
            return
        state["failed_in"] = stage            # the job was killed mid-way
        set_stage(state, "failed")
        stage = "failed"
        if state["failed_in"] not in FREE_STAGES:
            log_plan(state)
            mailer.send("[Tishzo] ⚠️ Today stopped", email_shell(
                f"<p>The robot was cut off while '{esc(state['failed_in'])}' and stopped safely, so that nothing is paid for or posted "
                f"twice. It starts fresh tomorrow.</p>"))
            return
    if stage == "failed":                     # free steps are tried again (e.g. when Claude's limit was reached)
        where = state.get("failed_in")
        tries = {"planning": "morning_tries", "writing": "write_tries", "finishing": "finish_tries"}.get(where)
        if not tries or state.get(tries, 0) >= MAX_TRIES or minutes_in_stage(state) < 45:
            return
        if where == "planning" and hour < LAST_START_HOUR_IST:
            morning() if not state.get("scripts") else new_script(state, (state.get("feedback") or [""])[-1])
        elif where == "writing" and hour < LAST_PAID_HOUR_IST:
            produce(state)
        elif where == "finishing":
            finish_reel(state)
        return
    if stage in SKIPPED_STAGES:
        return
    if stage == "approved":
        if hour >= config.POST_HOUR_IST:
            post()
        return
    if stage not in ("awaiting_script", "awaiting_picture", "awaiting_video"):
        return
    answer, words = mailer.find_reply(state["code"])
    if answer == "again" and stage != "awaiting_video":
        answer = "no"
    if answer == "unclear":
        if state.get("unclear_code") != state["code"]:
            state["unclear_code"] = state["code"]
            store.save_state(state)
            mailer.send(f"[Tishzo {state['code']}] Sorry, I didn't understand",
                        email_shell(f"<p>I read your reply as: <i>{esc(words[:200])}</i></p>"
                                    f"<p>Please reply again, starting with just <b>YES</b> or <b>NO</b>.</p>"))
        answer = None
    if answer is None:
        if hour >= config.LAST_REPLY_HOUR_IST:
            set_stage(state, "skipped")
            log_plan(state)
        return
    if words:
        state["feedback"].append(f"{stage}: {answer.upper()} {words}")
    if stage == "awaiting_video" and answer == "yes":
        set_stage(state, "approved")
        log_plan(state)
        if hour >= config.POST_HOUR_IST:
            post()                           # post() reads and saves the state itself
        return
    if stage == "awaiting_video" and answer == "no":
        skip(state, "OK, I won't post this video. Nothing more is spent today. A new story comes tomorrow morning.")
    elif stage == "awaiting_picture" and answer == "no":
        skip(state, "OK, I stopped before the video. A new story comes tomorrow morning.")
    elif stage == "awaiting_script" and answer == "no":
        if state.get("scripts", 0) < config.MAX_SCRIPTS:
            new_script(state, words)
        else:
            skip(state, f"That was {config.MAX_SCRIPTS} stories today, so I'll stop here. Fresh ones tomorrow morning.")
    elif hour >= LAST_PAID_HOUR_IST:          # too late to make something new and approve it
        skip(state, "Your reply came after 10 PM, too late to make a video today. Nothing was spent.")
    elif stage == "awaiting_script":
        produce(state)
    elif stage == "awaiting_picture":
        film(state)
        finish_reel(state)
    elif state["video_makes"] < config.MAX_VIDEO_MAKES:      # AGAIN: one new video, the owner asked for it
        state["video_wish"], state["write_tries"] = words or "The last video was not good enough.", 0
        produce(state)
    else:
        skip(state, "That was the last new video for today. Nothing was posted.")
    log_plan(state)


def skip(state: dict, reason: str) -> None:
    set_stage(state, "skipped")
    log_plan(state)
    mailer.send(f"[Tishzo] Skipped today", email_shell(f"<p>{esc(reason)}</p>"))


# --- post -------------------------------------------------------------------------
def go_live(name: str, plan: dict, sha: str, files: dict, seconds: float) -> tuple[dict, dict] | None:
    """Post one approved reel on Instagram, then Facebook and YouTube. Its name is written to data/published.json before
    anything goes live, so it can never be posted twice. After a failed try it first makes sure nothing went live."""
    from . import instagram
    done_file = config.ROOT / "data" / "published.json"
    done = store.load(done_file, {})
    before = done.get(name)
    if before and before["status"] not in ("started", "failed"):
        print(f"{name} was already posted; not posting it again.")
        return None
    if before:
        live = instagram.posted_since(dt.datetime.fromisoformat(before["at"]))
        if live:
            raise RuntimeError(f"{name} may already be live, not posting again: {live}")
    caption = caption_text(plan)
    reel = media.fetch(sha, files["video"], work() / "publish.mp4")
    done[name] = {"at": (before or {}).get("at") or config.now_ist().isoformat(timespec="minutes"), "status": "started"}
    store.save(done_file, done)
    if config.DRY_RUN:
        result, extra = {"media_id": "dry-run", "permalink": "(dry run, not posted)"}, {}
    else:
        try:
            result = instagram.post_reel(media.url(sha, files["video"]), caption, media.url(sha, files["cover"]),
                                         media.url(sha, files["backup"]) if files.get("backup") else None, files.get("cover_ms"))
        except Exception as exc:
            done[name].update(status="failed", problem=config.scrub(str(exc))[:1500])
            store.save(done_file, done)
            raise
        done[name].update(status="on Instagram", instagram=result)
        store.save(done_file, done)
        extra = {}
        if config.CROSSPOST:                  # Instagram is done; the rest can't undo it
            try:
                from . import crosspost
                extra = crosspost.everywhere(reel, plan, caption)
            except Exception as exc:
                extra = {"Facebook/YouTube": "failed: " + config.scrub(str(exc))[:200]}
    done[name].update(status="posted", instagram=result, others=extra)
    store.save(done_file, done)
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    history.setdefault("robot_posts", {})[result["media_id"]] = {
        **{k: plan.get(k) for k in ("title", "moment", "based_on", "page", "hook_text", "caption", "setting", "yt_title")},
        "actual_seconds": seconds, "crosspost": extra}
    store.save(config.HISTORY_FILE, history)
    links = "".join(f"<br>{esc(place)}: " + (f"<a href='{esc(link)}'>open</a>" if str(link).startswith("http")
                                             else f"<span style='color:#b00'>{esc(link)}</span>")
                    for place, link in {"Instagram": result.get("permalink"), **extra}.items())
    mailer.send(f"[Tishzo] Posted ✅ {plan['title']}", email_shell(f"<h2>Posted ✅</h2><p>{esc(plan['title'])}{links}</p>"))
    return result, extra


def post() -> None:
    state = store.load_state()
    if state.get("date") != config.today_str() or state.get("stage") != "approved":
        return
    set_stage(state, "publishing")
    state["post_tries"] = state.get("post_tries", 0) + 1
    try:
        posted = go_live(f"{state['date']}_{state['video_sha'][:8]}", state["plan"], state["video_sha"],
                         {"video": "reel.mp4", "cover": "cover.jpg"}, state.get("actual_seconds") or config.VIDEO_SECONDS)
    except Exception:
        if state["post_tries"] < MAX_TRIES:   # Instagram sometimes refuses once: the next check tries again, safely
            set_stage(state, "approved")
        raise
    if posted:
        state["post"], state["crosspost"] = posted
    set_stage(state, "posted")
    log_plan(state)


# --- weekly -----------------------------------------------------------------------
def weekly() -> None:
    rows = history_for_prompt()[-14:]
    summary = claude.ask_json(claude.prompt("weekly", date=config.today_str(), history=rows,
                                            playbook=config.PLAYBOOK.read_text(encoding="utf-8")))
    chart = work() / "weekly.png"
    views = [((r.get("plan") or {}).get("title") or (r["posted"] or "")[:10],
              (r.get("latest") or {}).get("views") or 0) for r in rows]
    img = Image.new("RGB", (900, 60 + 34 * max(len(views), 1)), "white")
    draw = ImageDraw.Draw(img)
    top = max([v for _, v in views] + [1])
    draw.text((20, 15), "Views per reel (last 14)", fill="black", font=video._font(24))
    for i, (label, v) in enumerate(views):
        y = 55 + i * 34
        draw.rectangle([300, y, 300 + int(560 * v / top), y + 24], fill=(255, 140, 0))
        draw.text((20, y + 2), str(label)[:28], fill="black", font=video._font(18))
        draw.text((306 + int(560 * v / top), y + 2), str(v), fill="black", font=video._font(18))
    img.save(chart)
    body = (f"<h2>Tishzo weekly report</h2><img src='{{img0}}' width='600'>"
            f"<p><b>Best:</b> {esc(summary.get('best_reel'))}<br><b>Worst:</b> {esc(summary.get('worst_reel'))}</p>"
            f"<p><b>Lesson:</b> {esc(summary.get('lesson'))}</p>"
            f"<p><b>Next week:</b> {esc(summary.get('next_week'))}</p>"
            f"<p><b>Best formula:</b> {esc(summary.get('best_formula'))}</p>")
    mailer.send("[Tishzo] Weekly report", email_shell(body), images=[chart])


def test_email() -> None:
    mailer.send("[Tishzo] Test email ✅", email_shell("<p>The robot can send you email. All good.</p>"))


def check() -> None:
    """Check every key without spending money: Instagram, Gemini, Claude, email."""
    from . import gemini, instagram
    lines = []
    acct = instagram.account()
    lines.append(f"Instagram: @{acct['username']} ({acct['followers']} followers, {acct['media_count']} posts)")
    media = instagram._get(f"{acct['user_id']}/media", fields="id,media_type", limit=1)["data"]
    if media:
        metrics = instagram._insights(media[0]["id"])
        lines.append(f"Instagram insights: {len(metrics)} numbers readable")
    try:
        from . import crosspost
        page_id, _ = crosspost._page()
        lines.append(f"Facebook Page: connected (id {page_id})")
    except Exception as exc:
        lines.append("Facebook Page: NOT connected - " + config.scrub(str(exc))[:150])
    if config.env("YT_AUTH"):
        try:
            from . import crosspost
            crosspost._youtube_token()
            lines.append("YouTube: key works (can upload Shorts)")
        except Exception as exc:
            lines.append("YouTube: key NOT working - " + config.scrub(str(exc))[:150])
    else:
        lines.append("YouTube: not set up yet")
    names = [m.name for m in gemini.client().models.list()]
    lines.append(f"Gemini: key works ({len(names)} models visible)")
    answer = claude.ask("Reply with exactly: OK").strip()
    lines.append(f"Claude: {answer[:40]}")
    print("\n".join(lines))
    mailer.send("[Tishzo] All keys work ✅", email_shell("<p>" + "<br>".join(esc(l) for l in lines) + "</p>"))


def stills() -> None:
    """Make only the pictures listed in prompts/stills.json (at most 4). Never posts, never touches today's reel."""
    from . import gemini
    job = json.loads((config.ROOT / "prompts" / "stills.json").read_text(encoding="utf-8"))
    folder, paths, refs = work(), [], []
    if job.get("ref"):                            # keep the same characters as an earlier picture
        refs = [media.fetch(job["ref"]["sha"], job["ref"]["name"], folder / "ref.jpg")]
    try:
        for shot in job["shots"][:4]:
            out = folder / f"{shot['name']}.jpg"
            paths.append(placeholder(shot["name"], out) if config.DRY_RUN
                         else gemini.make_image(shot["prompt"], out, references=refs))
    finally:
        if paths:                                 # keep paid pictures even if a later one fails
            sha = media.save(paths, fresh=False)
            print("\n".join(media.url(sha, p.name) for p in paths))


def clip() -> None:
    """Make the ONE test video in prompts/clip.json. Never posts, never touches today's reel.

    A name that is already in data/spend.json is never paid for again; another take needs a new name."""
    from . import gemini
    job = json.loads((config.ROOT / "prompts" / "clip.json").read_text(encoding="utf-8"))
    name, seconds, folder = job["name"], int(job["seconds"]), work()
    if not re.fullmatch(r"[a-z0-9_]+", name) or not 3 <= seconds <= 12:
        sys.exit("clip.json: bad name or length")
    spent = store.load(config.SPEND_FILE, {})
    if any(item["what"] == f"video {name}.mp4" for month in spent.values() for item in month):
        print(f"{name} was already made and paid for; use a new name for another take.")
        return
    looks = [config.ROOT / "assets" / "characters" / n for n in job.get("references", [])]
    start = None if looks else media.fetch(job["ref"]["sha"], job["ref"]["name"], folder / "start.jpg")
    raw = folder / f"{name}.mp4"
    if config.DRY_RUN:
        raw.write_bytes((config.ROOT / "work" / "sample.mp4").read_bytes())
    else:
        gemini.make_video(job["prompt"], start, None, raw, seconds, looks or None)
    print(media.url(media.save([raw], fresh=False), raw.name))


def publish() -> None:
    """Post the ONE finished reel in prompts/publish.json, after the owner's yes in chat."""
    job = json.loads((config.ROOT / "prompts" / "publish.json").read_text(encoding="utf-8"))
    print(go_live(job["name"], job["plan"], job["sha"], job, job["seconds"]))


def scout() -> None:
    from . import scout as step
    step.scout()


def rehearse() -> None:
    """Free practice of everything after the YES, on the paid clip of 26 Dec: real agents, real checks, real sound and words.
    It makes no picture or video, sends no email, posts nothing and leaves today's state alone."""
    global log_plan
    raw_sha = "2869a2d6784eeaebfa12b185b8d46f3babc0d234"
    config.STATE_FILE = work() / "rehearsal_state.json"
    log_plan = lambda state: None
    mails = []
    mailer.send = lambda subject, html, images=(), attachments=(): mails.append({"subject": subject, "html": html, "attached": len(attachments)})
    plan = json.loads((config.ROOT / "prompts" / "publish.json").read_text(encoding="utf-8"))["plan"]
    plan.update(kept="the arm trapped under a sleeping partner, the slow pull, being caught, the happy hug",
                changed="our puppies, our bedroom, our words",
                script=[{"time": "0-3 sec", "what": "She sleeps and hugs his arm. He is awake and carefully pulls it."},
                        {"time": "3-7 sec", "what": "Her eyes open. He freezes. She pulls the arm back."},
                        {"time": "7-10 sec", "what": "He gives up and smiles. They cuddle."}])
    state = {"date": config.today_str(), "feedback": [], "video_makes": 1, "plan": plan, "raw_sha": raw_sha}
    write_prompts(state)
    media.fetch(raw_sha, "pup_1.jpg", work() / "start.jpg")
    start = claude.ask_json(claude.prompt("check_start", couple=COUPLE, start="work/start.jpg",
                                          wanted="Our two puppies in bed seen from above; she hugs his arm and sleeps, he is awake."),
                            tools=claude.READ_ONLY, timeout=420)
    media.fetch(raw_sha, "pups_arm_a.mp4", work() / "raw.mp4")
    real = media.fetch
    media.fetch = lambda sha, name, out: out if name == "raw.mp4" else real(sha, name, out)
    finish_reel(state)
    store.save(config.ROOT / "data" / "rehearsal.json",
               {"at": config.now_ist().isoformat(timespec="minutes"), "prompts": state["plan"]["prompts"], "start_check": start,
                "check": state["check"], "seconds": state["actual_seconds"], "result": media.url(state["video_sha"], "reel.mp4"),
                "sheet": media.url(state["video_sha"], "sheet.jpg"), "stage": state["stage"], "mails": mails})


def stopped(name: str, exc: Exception) -> None:
    """Something went wrong: remember where, never repeat a paid step, tell the owner once a day."""
    traceback.print_exception(exc)
    state = store.load_state()
    message = config.scrub(f"{name}: {exc}")[:1500]
    key = f"{config.today_str()} {name} {type(exc).__name__}"
    first_time = key not in state.get("error_keys", [])
    if state.get("date") == config.today_str():
        if state.get("stage") in BUSY_STAGES:
            state["failed_in"] = state["stage"]     # free steps are tried again later, paid ones never
            set_stage(state, "failed")
        state["error_keys"] = (state.get("error_keys", []) + [key])[-20:]
        state["last_error"] = f"{config.now_ist():%H:%M} {message}"[:600]
        store.save_state(state)
    if first_time:                            # one email per kind of problem per day
        try:
            mailer.send(f"[Tishzo] ⚠️ Problem in {name}",
                        email_shell(f"<p>The robot hit a problem and stopped safely. Nothing was "
                                    f"posted by mistake.</p><pre>{esc(message)}</pre>"))
        except Exception:
            pass


COMMANDS = {"idle": lambda: print("Nothing to do."), "publish": publish, "scout": scout, "rehearse": rehearse, "stills": stills, "clip": clip, "morning": morning, "inbox": inbox, "post": post, "weekly": weekly,
            "test-email": test_email, "check": check}

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in COMMANDS:
        sys.exit(f"usage: python -m robot.main {' | '.join(COMMANDS)}")
    try:
        COMMANDS[name]()
    except Exception as exc:
        stopped(name, exc)
        sys.exit(1)
