"""Runs Claude Code in headless mode (uses the Claude Pro subscription token)."""
import json
import os
import re
import shutil
import subprocess

from . import config

READ_ONLY = ["Read", "Glob", "Grep"]
WEB = ["WebSearch", "WebFetch"]
EDIT = ["Write", "Edit"]


def _cli() -> str:
    path = shutil.which("claude")
    if path:
        return path
    subprocess.run("npm install -g @anthropic-ai/claude-code", shell=True, check=True)
    path = shutil.which("claude")
    if not path:
        raise RuntimeError("Could not install Claude Code.")
    return path


def prompt(name: str, **values) -> str:
    """Load prompts/<name>.md and fill {{placeholders}}."""
    text = (config.PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    rules = (config.PROMPTS / "rules.md").read_text(encoding="utf-8")
    text = text.replace("{{rules}}", rules)
    for key, value in values.items():
        if not isinstance(value, str):
            value = json.dumps(value, indent=2, ensure_ascii=False)
        text = text.replace("{{" + key + "}}", value)
    return text


def ask(text: str, tools: list[str] | None = None, timeout: int = 900) -> str:
    """Send one prompt to Claude and return its final text answer."""
    cmd = [_cli(), "-p", "--output-format", "json", "--model", config.CLAUDE_MODEL]
    if tools:
        cmd += ["--allowedTools", ",".join(tools)]
    # Claude gets only its own login token: no Instagram/Gemini/GitHub/Gmail secrets, so nothing
    # it reads on the web or in comments can trick it into leaking them.
    env = {k: v for k, v in os.environ.items()
           if k == "CLAUDE_CODE_OAUTH_TOKEN" or not any(w in k.upper() for w in
                                                        ("TOKEN", "KEY", "PASSWORD", "SECRET", "EMAIL"))}
    run = subprocess.run(cmd, input=text, capture_output=True, text=True, encoding="utf-8",
                         cwd=config.ROOT, timeout=timeout, env=env)
    if run.returncode != 0 and not run.stdout.strip():
        raise RuntimeError(config.scrub(f"Claude failed: {run.stderr.strip()[:500]}"))
    try:
        out = json.loads(run.stdout)
    except json.JSONDecodeError:
        return run.stdout
    if out.get("is_error"):
        raise RuntimeError(f"Claude error: {str(out.get('result'))[:500]}")
    return out.get("result", "")


def ask_json(text: str, tools: list[str] | None = None, timeout: int = 900) -> dict:
    """Ask and parse the JSON object in the answer; retry once if it is not valid JSON."""
    answer = ask(text, tools, timeout)
    try:
        return extract_json(answer)
    except ValueError:
        fix = ask("Return ONLY the JSON object from this text, valid JSON, nothing else:\n\n" + answer)
        return extract_json(fix)


def extract_json(answer: str) -> dict:
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", answer, re.S)
    candidates = blocks[::-1] + [answer[answer.find("{"): answer.rfind("}") + 1]]
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    raise ValueError("No JSON object in Claude's answer")
