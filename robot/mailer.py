"""Sends the robot's emails and reads your YES / NO replies (Gmail + app password)."""
import email
import imaplib
import re
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from . import config

TAG = "X-Tishzo-Robot"
YES_WORDS = {"yes", "y", "ok", "okay", "approve", "approved", "go", "post", "👍", "✅"}
AGAIN_WORDS = {"again", "redo", "remake"}
NO_WORDS = {"no", "n", "reject", "skip", "stop", "❌", "👎"}


def send(subject: str, html: str, images: list[Path] = (), attachments: list[Path] = ()) -> None:
    """images are shown inside the email; attachments are added as files."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Tishzo Robot <{config.need('OWNER_EMAIL')}>"
    msg["To"] = config.need("OWNER_EMAIL")
    msg[TAG] = "1"
    cids = [make_msgid(domain="tishzo")[1:-1] for _ in images]
    for i, cid in enumerate(cids):
        html = html.replace(f"{{img{i}}}", f"cid:{cid}")
    msg.set_content("Open this email in Gmail to see it properly. Reply YES or NO.")
    msg.add_alternative(html, subtype="html")
    body = msg.get_payload()[1]
    for path, cid in zip(images, cids):
        body.add_related(path.read_bytes(), "image", "jpeg" if path.suffix != ".png" else "png",
                         cid=f"<{cid}>", filename=path.name)
    for path in attachments:
        maintype, subtype = ("video", "mp4") if path.suffix == ".mp4" else ("image", "jpeg")
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
    if config.DRY_RUN:
        out = config.WORK / f"email_{re.sub(r'[^a-z0-9]+', '_', subject.lower())[:40]}.eml"
        out.parent.mkdir(exist_ok=True)
        out.write_bytes(bytes(msg))
        print("DRY RUN: email saved to", out)
        return
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as smtp:
        smtp.login(config.need("OWNER_EMAIL"), config.need("GMAIL_APP_PASSWORD"))
        smtp.send_message(msg)


def _text_of(msg) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            html = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
            return re.sub(r"<[^>]+>", " ", html)
    return ""


def parse_reply(text: str) -> tuple[str | None, str]:
    """Return ("yes"|"no"|"again"|None, your extra words) from the top of a reply."""
    lines = []
    for line in text.splitlines():
        if re.match(r"^\s*(>|On .*(wrote|20\d\d)|-----Original Message|From: |Sent from my)", line):
            break
        if line.strip():
            lines.append(line.strip())
    reply = " ".join(lines).strip()
    first = re.split(r"[\s,.!:;-]+", reply.lower(), maxsplit=1)[0] if reply else ""
    rest = reply[len(first):].strip(" ,.!:;-") if first else ""
    if first in YES_WORDS:
        return "yes", rest
    if first in NO_WORDS:
        return "no", rest
    if first in AGAIN_WORDS:
        return "again", rest
    return None, reply


def find_reply(code: str) -> tuple[str | None, str]:
    """Look for your reply to the email whose subject has this code."""
    if config.DRY_RUN:
        return None, ""
    owner = config.need("OWNER_EMAIL").lower()
    with imaplib.IMAP4_SSL("imap.gmail.com", 993) as imap:
        imap.login(owner, config.need("GMAIL_APP_PASSWORD"))
        imap.select("INBOX")
        _, ids = imap.search(None, f'(SUBJECT "{code}")')
        unclear = None
        for num in reversed(ids[0].split()):
            _, data = imap.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(data[0][1])
            if msg.get(TAG):                       # the robot's own email
                continue
            if owner not in (msg.get("From") or "").lower():
                continue                           # only your replies count
            if "dmarc=fail" in " ".join(msg.get_all("Authentication-Results") or []).lower():
                continue                           # someone pretending to be you
            answer, words = parse_reply(_text_of(msg))
            if answer:
                return answer, words
            if unclear is None and words:
                unclear = words                    # the newest reply we could not read
    if unclear is not None:
        return "unclear", unclear
    return None, ""
