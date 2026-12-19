"""Saves the robot's keys into GitHub Secrets. You type each key yourself; it is never shown.

Run:  python setup/set_secrets.py
Needs: the GitHub CLI signed in (gh auth login) and this folder pushed to your GitHub repo.
Press Enter to skip a key you have already saved.
"""
import getpass
import shutil
import subprocess
import sys

KEYS = [
    ("OWNER_EMAIL", "Your Gmail address (the robot emails you from it and reads your replies)", False),
    ("GMAIL_APP_PASSWORD", "Gmail app password (16 letters, from myaccount.google.com/apppasswords)", True),
    ("GEMINI_API_KEY", "Gemini API key (from aistudio.google.com/apikey)", True),
    ("CLAUDE_CODE_OAUTH_TOKEN", "Claude token (from running: claude setup-token)", True),
    ("IG_TOKEN", "Instagram access token (from your Meta app dashboard)", True),
]


def gh() -> str:
    path = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    if not shutil.which(path):
        sys.exit("GitHub CLI not found. Install it first: winget install GitHub.cli")
    return path


def set_secret(name: str, value: str) -> None:
    subprocess.run([gh(), "secret", "set", name], input=value, text=True, check=True)
    print(f"  saved {name}")


def main() -> None:
    subprocess.run([gh(), "auth", "status"], check=True)
    for name, question, hidden in KEYS:
        ask = getpass.getpass if hidden else input
        value = ask(f"{question}\n  {name} (Enter to skip): ").strip().replace(" ", "" if hidden else " ")
        if value:
            set_secret(name, value)
    if input("Create the token-encryption key STATE_KEY now? Only needed once. [y/N]: ").lower() == "y":
        from cryptography.fernet import Fernet
        set_secret("STATE_KEY", Fernet.generate_key().decode())
    print("Done. Next: run the 'test-email' job (see README).")


if __name__ == "__main__":
    main()
