"""The daily robot.  python -m robot.main <morning | inbox | post | weekly | test-email | check>

morning : learn from numbers -> agents debate -> 3 pictures (start/middle/end) -> email
inbox   : read your YES/NO -> make the video / new pictures -> preview email -> (YES) approved
post    : 7 PM -> post the approved reel to Instagram with the AI label
"""
import html
import json
import secrets
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw

from . import claude, config, mailer, media, store, video

ROLES = {
    "Data Agent": "You trust only Tishzo's own numbers. Push what the data says works (views, watch "
                  "time, shares, low skip rate). Distrust hype.",
    "Trend Agent": "Use WebSearch to find what satisfying / ASMR / oddly-satisfying AI reels are trending "
                   "on Instagram and YouTube Shorts this week, and any seasonal moment (festivals, "
                   "weather, big releases) we can ride WITHOUT using brands or characters.",
    "Viewer Agent": "You are a bored 19-year-old scrolling Reels at 11 PM. You decide in one second. You "
                    "only stop for something instantly clear, tense and satisfying, and you share what "
                    "makes you go 'no way'.",
}
SKIPPED_STAGES = ("posted", "skipped", "failed")
PLAN_KEYS = ["title", "idea", "start_image_prompt", "middle_image_prompt", "end_image_prompt",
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
                  "variable_tested": plan.get("variable_tested"), "stage": state.get("stage"),
                  "feedback": state.get("feedback", [])})
    store.save(path, plans)


def recent_feedback() -> list:
    return [f for p in recent_plans() for f in p.get("feedback", [])][-8:]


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
    return claude.ask(claude.prompt("learn", date=config.today_str(), history=history_for_prompt(),
                                    feedback=recent_feedback(), report_path=report),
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
            ("saved", "Saves"), ("avg_watch_seconds", "Avg watch (s)"), ("reels_skip_rate", "Skip %")]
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


def debate() -> dict:
    context = dict(date=config.today_str(), playbook=config.PLAYBOOK.read_text(encoding="utf-8"),
                   history=history_for_prompt(), recent=recent_plans(), feedback=recent_feedback())

    def pitch(role):
        tools = claude.READ_ONLY + (claude.WEB if role == "Trend Agent" else [])
        p = claude.ask_json(claude.prompt("pitch", role=role, role_brief=ROLES[role], **context), tools)
        p["agent"] = role
        return p

    with ThreadPoolExecutor(3) as pool:
        pitches = list(pool.map(pitch, ROLES))

    def attack(role):
        a = claude.ask_json(claude.prompt("attack", role=role, role_brief=ROLES[role], pitches=pitches))
        a["agent"] = role
        return a

    with ThreadPoolExecutor(3) as pool:
        attacks = list(pool.map(attack, ROLES))

    plan = ask_plan(claude.prompt("judge", pitches=pitches, attacks=attacks, **context))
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
    shots = [("start", plan["start_image_prompt"]), ("middle", plan["middle_image_prompt"] + same),
             ("end", plan["end_image_prompt"] + same)]
    paths = []
    for name, prompt in shots:
        out = folder / f"{name}.jpg"
        if config.DRY_RUN:
            paths.append(placeholder(f"{name.upper()}: {prompt}", out))
        else:
            from . import gemini
            paths.append(gemini.make_image(prompt, out, references=paths[:1]))
    state["images_sha"] = media.save(paths, fresh=True)
    state["image_rounds"] = state.get("image_rounds", 0) + 1
    state["code"] = new_code()
    state["stage"] = "awaiting_images"
    debate_line = " · ".join(f"{d['agent']}: {esc(d['title'])}" for d in plan.get("debate", []))
    body = (f"<h2>Today's reel: {esc(plan['title'])}</h2>"
            f"<p><b>Why it won:</b> {esc(plan.get('why_it_won'))}</p>"
            f"<p style='color:#666;font-size:13px'>Debate: {debate_line}</p>"
            f"<table><tr>" + "".join(
                f"<td style='text-align:center;padding:4px'><b>{label}</b><br>"
                f"<img src='{{img{i}}}' width='190' style='border-radius:8px'></td>"
                for i, label in enumerate(["START", "MIDDLE", "END"])) + "</tr></table>"
            f"<p><b>What happens:</b> {esc(plan.get('idea'))}</p>"
            f"<p><b>Caption:</b> {esc(plan.get('caption'))} {esc(' '.join(plan.get('hashtags', [])))}</p>"
            f"<p style='font-size:17px'>Reply <b>YES</b> to make the video, or <b>NO</b> + what to change "
            f"for new pictures.</p>")
    mailer.send(f"[Tishzo {state['code']}] Pictures ready: {plan['title']} — YES or NO?",
                email_shell(body), images=paths)


def morning() -> None:
    old = store.load_state()
    if old and old.get("date") != config.today_str() and old.get("stage") not in SKIPPED_STAGES:
        old["stage"] = "skipped"
        log_plan(old)
    lesson = learn()
    try:
        daily_report(lesson)
    except Exception as exc:                 # a report problem must not stop today's reel
        print("Daily report failed:", exc)
    state = {"date": config.today_str(), "stage": "planning", "lesson": lesson, "feedback": [],
             "image_rounds": 0, "video_makes": 0}
    state["plan"] = debate()
    store.save_state(state)
    make_images(state)
    store.save_state(state)
    log_plan(state)
    if config.now_ist().weekday() == 6:      # Sunday
        weekly()


# --- video ------------------------------------------------------------------------
def make_video(state: dict, feedback: str = "") -> None:
    plan, folder = state["plan"], work()
    frames = {n: media.fetch(state["images_sha"], f"{n}.jpg", folder / f"{n}.jpg")
              for n in ("start", "middle", "end")}
    prompt = (f"{plan['video_prompt']}\n\nOne continuous {config.VIDEO_SECONDS}-second vertical shot that "
              f"starts exactly on the first image and ends exactly on the second image. Around the middle "
              f"it looks like: {plan['middle_image_prompt']}\nNormal real-time speed, smooth steady camera, "
              f"no cuts, no slow motion, no people, no hands, no text, no logos. Crisp realistic sound "
              f"effects that match the action.")
    avoid = [feedback] if feedback else []
    for attempt in range(2):
        if state["video_makes"] >= config.MAX_VIDEO_MAKES:
            break
        full_prompt = prompt + (f"\nAvoid: {'; '.join(avoid)}" if avoid else "")
        raw = folder / "raw.mp4"
        if config.DRY_RUN:
            sample = config.ROOT / "work" / "sample.mp4"
            raw.write_bytes(sample.read_bytes())
        else:
            from . import gemini
            gemini.make_video(full_prompt, frames["start"], frames["end"], raw)
        state["video_makes"] += 1
        final = video.finish(raw, folder / "reel.mp4", plan.get("hook_text", ""))
        sheet = video.contact_sheet(final, folder / "sheet.jpg")
        check = claude.ask_json(claude.prompt("check_video", sheet="work/sheet.jpg", plan=plan),
                                tools=claude.READ_ONLY)
        state["check"] = check
        if check.get("ok") or attempt == 1:
            break
        avoid += check.get("issues", [])     # one automatic remake if the checker found a problem
    cover_at = float(state["check"].get("best_cover_second") or 0)
    cover = video.frame(final, min(cover_at, config.VIDEO_SECONDS - 0.5), folder / "cover.jpg")
    state["video_sha"] = media.save([final, sheet, cover], fresh=False)
    state["code"] = new_code()
    state["stage"] = "awaiting_video"
    check = state["check"]
    issues = "".join(f"<li>{esc(i)}</li>" for i in check.get("issues", []))
    body = (f"<h2>Video ready: {esc(plan['title'])}</h2>"
            f"<p>The video is attached. Below is one frame every half second.</p>"
            f"<img src='{{img0}}' width='600' style='border-radius:8px'>"
            f"<p><b>Robot's check:</b> {esc(check.get('summary'))} (score {esc(check.get('score'))}/10)</p>"
            + (f"<ul>{issues}</ul>" if issues else "") +
            f"<p><b>Caption:</b> {esc(plan.get('caption'))} {esc(' '.join(plan.get('hashtags', [])))}</p>"
            f"<p style='font-size:17px'>Reply <b>YES</b> to post at "
            f"{config.POST_HOUR_IST % 12 or 12} PM, or <b>NO</b> + what to change.</p>")
    attach = [final] if final.stat().st_size < 24 * 1024 * 1024 else []
    mailer.send(f"[Tishzo {state['code']}] Video ready: {plan['title']} — YES to post?",
                email_shell(body), images=[sheet], attachments=attach)


# --- inbox ------------------------------------------------------------------------
def inbox() -> None:
    state = store.load_state()
    if not state or state.get("date") != config.today_str() or state.get("stage") in SKIPPED_STAGES:
        return
    hour = config.now_ist().hour
    if state["stage"] == "approved":
        if hour >= config.POST_HOUR_IST:
            post()
        return
    if state["stage"] not in ("awaiting_images", "awaiting_video"):
        return
    answer, words = mailer.find_reply(state["code"])
    if answer is None:
        if hour >= config.LAST_REPLY_HOUR_IST:
            state["stage"] = "skipped"
            store.save_state(state)
            log_plan(state)
        return
    if words:
        state["feedback"].append(f"{state['stage']}: {answer.upper()} {words}")
    if state["stage"] == "awaiting_images":
        if answer == "yes":
            state["stage"] = "making_video"
            store.save_state(state)
            make_video(state)
        elif state["image_rounds"] < config.MAX_IMAGE_ROUNDS:
            state["plan"] = {**ask_plan(claude.prompt("revise", what="pictures", feedback=words,
                                                      plan=state["plan"])),
                             "debate": state["plan"].get("debate", [])}
            make_images(state)
        else:
            skip(state, "You said NO to 3 sets of pictures, so today is skipped. Fresh ideas tomorrow.")
    else:
        if answer == "yes":
            state["stage"] = "approved"
            store.save_state(state)
            if hour >= config.POST_HOUR_IST:
                post()
        elif state["video_makes"] < config.MAX_VIDEO_MAKES:
            make_video(state, feedback=words or "owner rejected the last video")
        else:
            skip(state, "No more video remakes today (daily limit), so today is skipped.")
    store.save_state(state)
    log_plan(state)


def skip(state: dict, reason: str) -> None:
    state["stage"] = "skipped"
    mailer.send(f"[Tishzo] Skipped today", email_shell(f"<p>{esc(reason)}</p>"))


# --- post -------------------------------------------------------------------------
def post() -> None:
    state = store.load_state()
    if state.get("date") != config.today_str() or state.get("stage") != "approved":
        return
    from . import instagram
    plan = state["plan"]
    caption = f"{plan.get('caption', '')}\n\n{' '.join(plan.get('hashtags', []))}".strip()
    if config.DRY_RUN:
        result = {"media_id": "dry-run", "permalink": "(dry run, not posted)"}
    else:
        result = instagram.post_reel(media.url(state["video_sha"], "reel.mp4"), caption,
                                     media.url(state["video_sha"], "cover.jpg"))
    state["stage"], state["post"] = "posted", result
    history = store.load(config.HISTORY_FILE, {"reels": {}})
    history.setdefault("robot_posts", {})[result["media_id"]] = {
        k: plan.get(k) for k in ("title", "format", "variable_tested", "idea", "hook_text", "caption")}
    store.save(config.HISTORY_FILE, history)
    store.save_state(state)
    log_plan(state)
    mailer.send(f"[Tishzo] Posted ✅ {plan['title']}",
                email_shell(f"<h2>Posted ✅</h2><p>{esc(plan['title'])}</p>"
                            f"<p><a href='{esc(result.get('permalink'))}'>Open the reel</a></p>"))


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
    names = [m.name for m in gemini.client().models.list()]
    lines.append(f"Gemini: key works ({len(names)} models visible)")
    answer = claude.ask("Reply with exactly: OK").strip()
    lines.append(f"Claude: {answer[:40]}")
    print("\n".join(lines))
    mailer.send("[Tishzo] All keys work ✅", email_shell("<p>" + "<br>".join(esc(l) for l in lines) + "</p>"))


COMMANDS = {"morning": morning, "inbox": inbox, "post": post, "weekly": weekly,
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
        message = f"{name}: {exc}"[:1500]
        first_time = message not in state.get("errors", [])
        if state.get("date") == config.today_str():
            if state.get("stage") == "making_video":
                state["stage"] = "failed"        # stop safely; never retry paid work in a loop
            state.setdefault("errors", []).append(message)
            store.save_state(state)
        if first_time:                            # one email per problem, not every 20 minutes
            try:
                mailer.send(f"[Tishzo] ⚠️ Problem in {name}",
                            email_shell(f"<p>The robot hit a problem and stopped safely. Nothing was "
                                        f"posted by mistake.</p><pre>{esc(message)}</pre>"))
            except Exception:
                pass
        sys.exit(1)
