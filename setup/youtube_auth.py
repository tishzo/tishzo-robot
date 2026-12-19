"""One-time YouTube sign-in for the robot.

    python setup/youtube_auth.py  path\\to\\client_secret.json

Opens your browser; sign in with the Google account that owns the Tishzo YouTube channel and allow
"upload videos". The key is then COPIED TO YOUR CLIPBOARD (never shown or saved): paste it into the
GitHub secret YT_AUTH.
"""
import http.server
import json
import secrets
import subprocess
import sys
import urllib.parse
import webbrowser

import requests

SCOPE = "https://www.googleapis.com/auth/youtube.upload"


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    raw = json.load(open(sys.argv[1], encoding="utf-8"))
    client = raw.get("installed") or raw.get("web") or raw
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] == state:
                result["code"] = query.get("code", [""])[0]
                result["error"] = query.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Done - you can close this tab and go back.</h2>")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})
    print("Opening your browser to sign in to YouTube...")
    webbrowser.open(url)
    while "code" not in result:
        server.handle_request()
    if not result["code"]:
        sys.exit(f"Sign-in was cancelled ({result.get('error')}).")
    r = requests.post("https://oauth2.googleapis.com/token", timeout=60, data={
        "code": result["code"], "client_id": client["client_id"],
        "client_secret": client["client_secret"], "redirect_uri": redirect,
        "grant_type": "authorization_code"})
    r.raise_for_status()
    token = r.json().get("refresh_token")
    if not token:
        sys.exit("Google gave no long-term key. Remove the app at myaccount.google.com/permissions "
                 "and run this again.")
    blob = json.dumps({"client_id": client["client_id"], "client_secret": client["client_secret"],
                       "refresh_token": token})
    subprocess.run("clip", input=blob, text=True, shell=True, check=True)   # Windows clipboard
    print("\nDone! The YouTube key is copied to your clipboard.")
    print("Now paste it into GitHub as the secret YT_AUTH.")


if __name__ == "__main__":
    main()
