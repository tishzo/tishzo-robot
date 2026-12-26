"""The daily robot.  python -m robot.main <morning | inbox | post | weekly | test-email | check>

morning : learn from numbers -> agents debate -> 3 pictures (start/middle/end) -> email
inbox   : read your YES/NO -> make the video / new pictures -> preview email -> (YES) approved
post    : 7 PM -> post the approved reel to Instagram with the AI label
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
    "Data Agent": "You trust only Tishzo's own numbers, and you know they are few: one reel is never "
                  "proof. Push what the data says: watch % and replays, low skip rate, shares, then views. "
                  "Distrust hype. Our best reel so far (~2,000 views) was the worried jelly creature under "
                  "a press: a good lead, not a law.",
    "Trend Agent": "Use WebSearch to find what satisfying / ASMR / oddly-satisfying AI reels are trending "
                   "on Instagram and YouTube Shorts this week, and any seasonal moment (festivals, "
                   "weather, big releases) we can ride WITHOUT using brands or characters, and never name "
                   "or copy toy or sweet brands (no NeeDoh, no Jelly Babies).",
    "Viewer Agent": "You are a bored 19-year-old scrolling Reels at 11 PM. You decide in one second. You "
                    "only stop for something instantly clear, tense and satisfying, and you share what "
                    "makes you go 'no way'.",
}
SKIPPED_STAGES = ("posted", "skipped", "failed")
BUSY_STAGES = ("planning", "making_images", "making_video", "publishing")   # paid / risky work running
LAST_PAID_HOUR_IST = 22        # no new paid work after 10 PM: it could not be approved in time
STUCK_MINUTES = 70             # a busy stage older than this means the job was killed
PLAN_KEYS = ["title", "idea", "start_image_prompt", "middle_image_prompt",
             "video_prompt", "caption", "hashtags"]


def ask_plan(text: str) -> dict:
    """Ask Claude for a plan and make sure every needed field is there (one retry)."""
    plan = claude.ask_json(text)
    missing = [k for k in PLAN_KEYS if not plan.get(k)]
    if missing:
        plan = claude.ask_json(text + f"\n\nYour last answer was missing: {missing}. Include ALL keys.")
        missing = [k for k in PLAN_KEYS if not plan.get(k)]
        if missing:
            raise RuntimeError(f"Claude's plan is missing {missing}")
    if isinstance(plan["hashtags"], str):
        plan["hashtags"] = plan["hashtags"].split()
    return plan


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
    return store.load(config.ROOT / "data" / "plans.json", [])[-14:]


def log_plan(state: dict) -> None:
    path = config.ROOT / "data" / "plans.json"
    plans = [p for p in store.load(path, []) if p["date"] != state["date"]]
    plan = state.get("plan", {})
    plans.append({"date": state["date"], "title": plan.get("title"), "format": plan.get("format"),
                  "mascot": plan.get("mascot"), "viewer_idea": plan.get("viewer_idea"),
                  "variable_tested": plan.get("variable_tested"), "machine": plan.get("machine"),
                  "setting": plan.get("setting"), "test_var": plan.get("test_var"),
                  "test_arm": plan.get("test_arm"), "stage": state.get("stage"),
                  "feedback": state.get("feedback", [])})
    store.save(path, plans)


def recent_feedback() -> list:
    return [f for p in recent_plans() for f in p.get("feedback", [])][-8:]


def set_stage(state: dict, stage: str) -> None:
    """Change the stage and save at once, so a crash never repeats paid work."""
    state["stage"] = stage
    state["stage_at"] = config.now_ist().isoformat(timespec="seconds")
    store.save_state(state)


def minutes_in_stage(state: dict) -> float:
    import datetime as dt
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
    import re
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
            f"<p style='color:#666;font-size:13px'>Today's reel pictures come in a separate email.</p>")
    mailer.send(f"[Tishzo] Daily report {config.today_str()}", email_shell(body))


def test_today() -> dict:
    """If a fair A/B test is running (data/experiment.json), today's arm. Days alternate A/B, the
    order flips every pair, and both days of a pair use the same machine."""
    import datetime as dt
    exp = store.load(config.EXPERIMENT_FILE, {})
    today = config.now_ist().date()
    if not exp or not exp["start"] <= today.isoformat() <= exp["end"]:
        return {}
    day = (today - dt.date.fromisoformat(exp["start"])).days
    first = "A" if (day // 2) % 2 == 0 else "B"
    arm = first if day % 2 == 0 else ("B" if first == "A" else "A")
    return {"test_var": exp["name"], "test_arm": arm, "arm_text": exp["arms"][arm],
            "pair_start": day % 2 == 0}


def apply_test(plan: dict, test: dict) -> dict:
    """Stamp the test arm on the plan (also after a revise), so the numbers can be compared later."""
    if test:
        plan["test_var"], plan["test_arm"] = test["test_var"], test["test_arm"]
        if test["test_arm"] == "B" and test["test_var"] in ("mascot_vs_plain", "cute_face_vs_plain"):
            plan["mascot"] = False
    return plan


def debate() -> dict:
    test = test_today()
    if test:
        slot = (f"TEST day ({test['test_var']}, arm {test['test_arm']}): {test['arm_text']}. Change nothing "
                "else. " + ("Use a NEW machine and setting today (not one from the last 3 reels)."
                            if test["pair_start"] else
                            "Use the SAME machine and setting as yesterday's reel (see recent ideas)."))
    elif config.now_ist().timetuple().tm_yday % 5 == 0:       # 1 day in 5 tries something new
        slot = ("EXPLORE day: try something new (a different character, object or satisfying action) "
                "while keeping the loop and the first-second tension.")
    else:
        slot = ("CUTE day: the reel MUST star a NEW cute character (see rules) facing a big new machine. "
                "Do not reuse a character from the last 7 reels or a machine from the last 3. Every few days also change the setting or texture "
                "(frosty steel table, honey drip, slime vat, candy-shop counter, December snow). "
                "Avoid plain glass-fruit cutting, lava eating and keyboard ASMR.")
    context = dict(date=config.today_str(), playbook=config.PLAYBOOK.read_text(encoding="utf-8"),
                   history=history_for_prompt(), recent=recent_plans(), feedback=recent_feedback(),
                   slot=slot)

    def pitch(role):
        tools = claude.READ_ONLY + (claude.WEB if role == "Trend Agent" else [])
        try:
            p = claude.ask_json(claude.prompt("pitch", role=role, role_brief=ROLES[role], **context), tools)
        except Exception as exc:             # one agent failing must not lose the day
            print(f"{role} pitch failed:", config.scrub(str(exc)))
            return None
        p["agent"] = role
        return p

    with ThreadPoolExecutor(3) as pool:
        pitches = [p for p in pool.map(pitch, ROLES) if p]
    if len(pitches) < 2:
        raise RuntimeError("Fewer than 2 agents could pitch an idea today.")

    def attack(role):
        try:
            a = claude.ask_json(claude.prompt("attack", role=role, role_brief=ROLES[role], pitches=pitches))
        except Exception as exc:
            print(f"{role} attack failed:", config.scrub(str(exc)))
            return None
        a["agent"] = role
        return a

    with ThreadPoolExecutor(3) as pool:
        attacks = [a for a in pool.map(attack, ROLES) if a]

    plan = apply_test(ask_plan(claude.prompt("judge", pitches=pitches, attacks=attacks, **context)), test)
    notes = "\n\n".join(p.get("research_notes", "") for p in pitches if p.get("research_notes"))
    log = [f"# Research and debate {config.today_str()}", "## Trend notes", notes or "-", "## Pitches"]
    log += [f"- **{p['agent']}**: {p.get('title')} — {p.get('why')}" for p in pitches]
    log += ["## Attacks"] + [f"- **{a['agent']}**: {json.dumps(a.get('attacks'), ensure_ascii=False)}"
                             for a in attacks]
    log += ["## Winner", f"{plan.get('title')} — {plan.get('why_it_won')}"]
    out = config.ROOT / "research" / f"{config.today_str()}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(log), encoding="utf-8")
    plan["debate"] = [{"agent": p["agent"], "title": p.get("title")} for p in pitches]
    return plan


def make_images(state: dict) -> None:
    plan, folder = state["plan"], work()
    same = (" Same object, same background, same lighting and same camera angle as the reference image. "
            "Vertical 9:16.")
    # The reel loops: it ends exactly where it starts, so END is the START picture (no extra cost).
    shots = [("start", plan["start_image_prompt"]), ("middle", plan["middle_image_prompt"] + same)]
    state["image_rounds"] = state.get("image_rounds", 0) + 1
    set_stage(state, "making_images")
    paths = []
    for name, prompt in shots:
        out = folder / f"{name}.jpg"
        if config.DRY_RUN:
            paths.append(placeholder(f"{name.upper()}: {prompt}", out))
        else:
            from . import gemini
            paths.append(gemini.make_image(prompt, out, references=paths[:1]))
    import shutil
    paths.append(Path(shutil.copy(paths[0], folder / "end.jpg")))
    state["images_sha"] = media.save(paths, fresh=True)
    state["code"] = new_code()
    set_stage(state, "awaiting_images")
    debate_line = " · ".join(f"{d['agent']}: {esc(d['title'])}" for d in plan.get("debate", []))
    body = (f"<h2>Today's reel: {esc(plan['title'])}</h2>"
            f"<p><b>Why it won:</b> {esc(plan.get('why_it_won'))}</p>"
            f"<p style='color:#666;font-size:13px'>Debate: {debate_line}</p>"
            f"<table><tr>" + "".join(
                f"<td style='text-align:center;padding:4px'><b>{label}</b><br>"
                f"<img src='{{img{i}}}' width='190' style='border-radius:8px'></td>"
                for i, label in enumerate(["START", "MIDDLE", "END (= start, so it loops)"]))
            + "</tr></table>"
            f"<p><b>What happens:</b> {esc(plan.get('idea'))}</p>"
            f"<p><b>Caption:</b> {esc(caption_text(plan))}</p>"
            f"<p style='font-size:17px'>Reply <b>YES</b> to make the video, or <b>NO</b> + what to change "
            f"for new pictures.</p>")
    mailer.send(f"[Tishzo {state['code']}] Pictures ready: {plan['title']} — YES or NO?",
                email_shell(body), images=paths)


def morning() -> None:
    old = store.load_state()
    today = config.today_str()
    if old.get("date") == today:
        retry = old.get("stage") == "failed" and old.get("failed_in") == "morning" \
            and old.get("morning_tries", 0) < 2
        if not retry:
            print("Morning already ran today; nothing to do.")
            return
    if old and old.get("date") != today and old.get("stage") not in SKIPPED_STAGES:
        old["stage"] = "skipped"
        log_plan(old)
    tries = (old.get("morning_tries", 0) if old.get("date") == today else 0) + 1
    state = {"date": today, "feedback": [], "image_rounds": 0, "video_makes": 0, "morning_tries": tries,
             "reports_sent": old.get("reports_sent", False) if old.get("date") == today else False}
    set_stage(state, "planning")
    try:
        lesson = learn()
    except Exception as exc:                 # no lesson today is fine; keep going
        print("Learning step failed:", config.scrub(str(exc)))
        lesson = "(Could not analyse the numbers today.)"
    state["lesson"] = lesson
    if not state["reports_sent"]:
        try:
            daily_report(lesson)
        except Exception as exc:             # a report problem must not stop today's reel
            print("Daily report failed:", config.scrub(str(exc)))
        if config.now_ist().weekday() == 6:  # Sunday
            try:
                weekly()
            except Exception as exc:
                print("Weekly report failed:", config.scrub(str(exc)))
        state["reports_sent"] = True
        store.save_state(state)
    if not config.MORNING_PICTURES:           # old press format stopped 26 Dec 2026: report only, nothing paid
        set_stage(state, "skipped")
        return
    state["plan"] = debate()
    store.save_state(state)
    make_images(state)
    log_plan(state)


# --- video ------------------------------------------------------------------------
def make_video(state: dict, feedback: str = "") -> None:
    plan, folder = state["plan"], work()
    frames = {n: media.fetch(state["images_sha"], f"{n}.jpg", folder / f"{n}.jpg")
              for n in ("start", "middle", "end")}
    # Omni makes several shots and adds music unless told otherwise, so say it first and plainly.
    prompt = (
        f"Single continuous unbroken shot, no cuts, locked-off static camera, vertical 9:16, "
        f"{config.VIDEO_SECONDS} seconds at normal real-time speed.\n"
        f"The first image is the opening frame and the second image is the identical closing frame; "
        f"the scene ends in exactly the same visual state as it begins, reached by smooth motion "
        f"with no pause and no frozen frame.\n"
        f"{plan['video_prompt']}\n"
        f"At the big moment the scene looks like this: {plan['middle_image_prompt']}\n"
        f"Only the jelly creature and the machine are in the scene: plain unbranded metal surfaces "
        f"and a clean seamless studio backdrop.\n"
        f"Audio: close-mic ASMR foley only, matching the action. Ambient noise: quiet studio room "
        f"tone. No music. No dialogue. No voices.")
    avoid = [feedback] if feedback else []
    import time as _time
    started = _time.time()
    for attempt in range(2):
        if state["video_makes"] >= config.MAX_VIDEO_MAKES:
            break
        if attempt == 1 and _time.time() - started > 20 * 60:
            break                            # no time left in this run for an automatic remake
        state["video_makes"] += 1
        set_stage(state, "making_video")     # saved BEFORE paying, so a crash never pays twice
        full_prompt = prompt + (f"\nThe last attempt had these problems; this time get them right: "
                                f"{'; '.join(avoid)}" if avoid else "")
        raw = folder / "raw.mp4"
        if config.DRY_RUN:
            sample = config.ROOT / "work" / "sample.mp4"
            raw.write_bytes(sample.read_bytes())
        else:
            from . import gemini
            gemini.make_video(full_prompt, frames["start"], frames["end"], raw)
        final = video.finish(raw, folder / "reel.mp4", plan.get("hook_text", ""))
        sheet = video.contact_sheet(final, folder / "sheet.jpg")
        try:
            check = claude.ask_json(claude.prompt("check_video", sheet="work/sheet.jpg", plan=plan),
                                    tools=claude.READ_ONLY, timeout=420)
        except Exception as exc:             # the checker failing must not waste the paid video
            print("Video check failed:", config.scrub(str(exc)))
            check = {"ok": True, "summary": "Automatic check unavailable today - please look closely.",
                     "issues": []}
        check["ok"] = check.get("ok") is True or str(check.get("ok")).lower() == "true"
        state["actual_seconds"] = round(video.duration(raw), 2)
        try:                                 # free pixel check: does the last frame match the first?
            gap = video.seam_gap(raw)
            check["seam_gap"] = gap
            if config.SEAM_LIMIT and gap > config.SEAM_LIMIT:
                check["ok"] = False
                check.setdefault("issues", []).append(
                    "the last frame does not match the first frame, so the loop jumps")
        except Exception as exc:
            print("Seam check failed:", config.scrub(str(exc)))
        state["check"] = check
        if check["ok"] or attempt == 1:
            break
        avoid += check.get("issues", [])     # one automatic remake if the checker found a problem
    cover_at = float(state["check"].get("best_cover_second") or 0)
    cover = video.frame(final, min(cover_at, config.VIDEO_SECONDS - 0.5), folder / "cover.jpg")
    state["video_sha"] = media.save([final, sheet, cover], fresh=False)
    state["code"] = new_code()
    set_stage(state, "awaiting_video")
    check = state["check"]
    issues = "".join(f"<li>{esc(i)}</li>" for i in check.get("issues", []))
    body = (f"<h2>Video ready: {esc(plan['title'])}</h2>"
            f"<p>The video is attached. Below is one frame every half second.</p>"
            f"<img src='{{img0}}' width='600' style='border-radius:8px'>"
            f"<p><b>Robot's check:</b> {esc(check.get('summary'))} (score {esc(check.get('score'))}/10, "
            f"loop gap {esc(check.get('seam_gap', '?'))})</p>"
            + (f"<ul>{issues}</ul>" if issues else "") +
            f"<p><b>Caption:</b> {esc(caption_text(plan))}</p>"
            f"<p style='font-size:17px'>Reply <b>YES</b> to post at "
            f"{config.POST_HOUR_IST % 12 or 12} PM, or <b>NO</b> + what to change.</p>")
    attach = [final] if final.stat().st_size < 24 * 1024 * 1024 else []
    mailer.send(f"[Tishzo {state['code']}] Video ready: {plan['title']} — YES to post?",
                email_shell(body), images=[sheet], attachments=attach)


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
    if state.get("date") != config.today_str() or (
            state.get("stage") == "failed" and state.get("failed_in") == "morning"):
        # The morning run failed or never ran (GitHub delay): try again, up to twice, before 1 PM.
        if hour < 13 and (state.get("date") != config.today_str() or state.get("morning_tries", 0) < 2):
            morning()
        return
    stage = state.get("stage")
    if stage in BUSY_STAGES:
        if minutes_in_stage(state) > STUCK_MINUTES:   # the job was killed mid-way: stop and tell
            set_stage(state, "failed")
            log_plan(state)
            mailer.send("[Tishzo] ⚠️ Today stopped", email_shell(
                f"<p>The robot was cut off while '{esc(stage)}' and stopped safely. Nothing was posted. "
                f"It starts fresh tomorrow.</p>"))
        return
    if stage in SKIPPED_STAGES:
        return
    if stage == "approved":
        if hour >= config.POST_HOUR_IST:
            post()
        return
    if stage not in ("awaiting_images", "awaiting_video"):
        return
    answer, words = mailer.find_reply(state["code"])
    if answer == "unclear":
        if state.get("unclear_code") != state["code"]:
            state["unclear_code"] = state["code"]
            store.save_state(state)
            mailer.send(f"[Tishzo {state['code']}] Sorry, I didn't understand",
                        email_shell(f"<p>I read your reply as: <i>{esc(words[:200])}</i></p>"
                                    f"<p>Please reply to the earlier email starting with just <b>YES</b> "
                                    f"or <b>NO</b> (you can add what to change after NO).</p>"))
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
    if hour >= LAST_PAID_HOUR_IST:            # too late to make something new and approve it
        skip(state, "Your reply came after 10 PM, too late to make new pictures/video today. "
                    "Fresh ideas tomorrow.")
    elif stage == "awaiting_images":
        if answer == "yes":
            make_video(state)
        elif state["image_rounds"] < config.MAX_IMAGE_ROUNDS:
            set_stage(state, "making_images")
            old_plan = state["plan"]
            state["plan"] = {**ask_plan(claude.prompt("revise", what="pictures", feedback=words,
                                                      plan=old_plan)),
                             "debate": old_plan.get("debate", [])}
            if old_plan.get("test_var"):
                apply_test(state["plan"], {"test_var": old_plan["test_var"],
                                           "test_arm": old_plan.get("test_arm")})
            make_images(state)
        else:
            skip(state, "You said NO to 3 sets of pictures, so today is skipped. Fresh ideas tomorrow.")
    elif state["video_makes"] < config.MAX_VIDEO_MAKES:
        make_video(state, feedback=words or "owner rejected the last video")
    else:
        skip(state, "No more video remakes today (daily limit), so today is skipped.")
    store.save_state(state)
    log_plan(state)


def skip(state: dict, reason: str) -> None:
    set_stage(state, "skipped")
    mailer.send(f"[Tishzo] Skipped today", email_shell(f"<p>{esc(reason)}</p>"))


# --- post -------------------------------------------------------------------------
def post() -> None:
    state = store.load_state()
    if state.get("date") != config.today_str() or state.get("stage") != "approved":
        return
    from . import instagram
    plan = state["plan"]
    set_stage(state, "publishing")           # a crash from here on can never post twice
    caption = caption_text(plan)
    if config.DRY_RUN:
        result = {"media_id": "dry-run", "permalink": "(dry run, not posted)"}
    else:
        result = instagram.post_reel(media.url(state["video_sha"], "reel.mp4"), caption,
                                     media.url(state["video_sha"], "cover.jpg"))
    state["post"] = result
    set_stage(state, "posted")
    extra = {}
    if config.CROSSPOST and not config.DRY_RUN:   # Instagram is done; the rest can't undo it
        from . import crosspost
        try:
            reel = media.fetch(state["video_sha"], "reel.mp4", work() / "reel_post.mp4")
            extra = crosspost.everywhere(reel, plan, caption)
        except Exception as exc:
            extra = {"Facebook/YouTube": "failed: " + config.scrub(str(exc))[:200]}
        state["crosspost"] = extra
        store.save_state(state)
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    history.setdefault("robot_posts", {})[result["media_id"]] = {
        **{k: plan.get(k) for k in ("title", "format", "variable_tested", "idea", "hook_text", "caption",
                                    "mascot", "machine", "setting", "test_var", "test_arm", "yt_title")},
        "hook_text_present": bool((plan.get("hook_text") or "").strip()),
        "actual_seconds": state.get("actual_seconds") or config.VIDEO_SECONDS,
        "crosspost": extra}
    store.save(config.HISTORY_FILE, history)
    store.save_state(state)
    log_plan(state)
    links = "".join(
        f"<br>{esc(name)}: " + (f"<a href='{esc(link)}'>open</a>" if str(link).startswith("http")
                                else f"<span style='color:#b00'>{esc(link)}</span>")
        for name, link in extra.items())
    mailer.send(f"[Tishzo] Posted ✅ {plan['title']}",
                email_shell(f"<h2>Posted ✅</h2><p>{esc(plan['title'])}</p>"
                            f"<p>Instagram: <a href='{esc(result.get('permalink'))}'>open</a>{links}</p>"))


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
    start = media.fetch(job["ref"]["sha"], job["ref"]["name"], folder / "start.jpg")
    raw = folder / f"{name}.mp4"
    if config.DRY_RUN:
        raw.write_bytes((config.ROOT / "work" / "sample.mp4").read_bytes())
    else:
        gemini.make_video(job["prompt"], start, None, raw, seconds)
    print(media.url(media.save([raw], fresh=False), raw.name))


def publish() -> None:
    """Post the ONE finished reel in prompts/publish.json, after the owner's yes in chat.

    Its name is written to data/published.json before anything goes live, so it can never be posted twice."""
    from . import instagram
    job = json.loads((config.ROOT / "prompts" / "publish.json").read_text(encoding="utf-8"))
    name, plan = job["name"], job["plan"]
    done_file = config.ROOT / "data" / "published.json"
    done = store.load(done_file, {})
    before = done.get(name)
    if before and before["status"] not in ("started", "failed"):
        print(f"{name} was already posted; not posting it again.")
        return
    if before:                                # an earlier try stopped: make sure nothing went live
        live = instagram.posted_since(dt.datetime.fromisoformat(before["at"]))
        if live:
            raise RuntimeError(f"{name} may already be live, not posting again: {live}")
    caption = caption_text(plan)
    reel = media.fetch(job["sha"], job["video"], work() / "publish.mp4")
    done[name] = {"at": (before or {}).get("at") or config.now_ist().isoformat(timespec="minutes"),
                  "status": "started"}
    store.save(done_file, done)
    if config.DRY_RUN:
        result, extra = {"media_id": "dry-run", "permalink": "(dry run, not posted)"}, {}
    else:
        try:
            result = instagram.post_reel(
                media.url(job["sha"], job["video"]), caption, media.url(job["sha"], job["cover"]),
                media.url(job["sha"], job["backup"]) if job.get("backup") else None, job.get("cover_ms"))
        except Exception as exc:
            done[name].update(status="failed", problem=config.scrub(str(exc))[:1500])
            store.save(done_file, done)
            raise
        done[name].update(status="on Instagram", instagram=result)
        store.save(done_file, done)
        try:
            from . import crosspost
            extra = crosspost.everywhere(reel, plan, caption)
        except Exception as exc:
            extra = {"Facebook/YouTube": "failed: " + config.scrub(str(exc))[:200]}
    done[name].update(status="posted", instagram=result, others=extra)
    store.save(done_file, done)
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    history.setdefault("robot_posts", {})[result["media_id"]] = {
        **{k: plan.get(k) for k in ("title", "moment", "based_on", "hook_text", "caption", "setting", "yt_title")},
        "actual_seconds": job["seconds"], "crosspost": extra}
    store.save(config.HISTORY_FILE, history)
    print(json.dumps(done[name], indent=2))
    links = "".join(f"<br>{esc(n)}: {esc(link)}" for n, link in {"Instagram": result.get("permalink"), **extra}.items())
    mailer.send(f"[Tishzo] Posted ✅ {plan['title']}", email_shell(f"<h2>Posted ✅</h2><p>{esc(plan['title'])}{links}</p>"))


def scout() -> None:
    from . import scout as step
    step.scout()


COMMANDS = {"publish": publish, "scout": scout, "stills": stills, "clip": clip, "morning": morning, "inbox": inbox, "post": post, "weekly": weekly,
            "test-email": test_email, "check": check}

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in COMMANDS:
        sys.exit(f"usage: python -m robot.main {' | '.join(COMMANDS)}")
    try:
        COMMANDS[name]()
    except Exception as exc:
        traceback.print_exc()
        state = store.load_state()
        message = config.scrub(f"{name}: {exc}")[:1500]
        key = f"{config.today_str()} {name} {type(exc).__name__}"
        first_time = key not in state.get("error_keys", [])
        if state.get("date") == config.today_str():
            if state.get("stage") in BUSY_STAGES:
                early = state["stage"] == "planning" or (state["stage"] == "making_images"
                                                         and state.get("image_rounds", 0) <= 1)
                state["failed_in"] = "morning" if early else state["stage"]
                state["stage"] = "failed"        # stop safely; never retry paid work in a loop
            state["error_keys"] = (state.get("error_keys", []) + [key])[-20:]
            store.save_state(state)
        if first_time:                            # one email per kind of problem per day
            try:
                mailer.send(f"[Tishzo] ⚠️ Problem in {name}",
                            email_shell(f"<p>The robot hit a problem and stopped safely. Nothing was "
                                        f"posted by mistake.</p><pre>{esc(message)}</pre>"))
            except Exception:
                pass
        sys.exit(1)
