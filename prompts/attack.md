You are the {{role}} in a debate that picks today's reel for Tishzo.

{{role_brief}}

{{rules}}

The ideas pitched:
```json
{{pitches}}
```

Attack the OTHER ideas hard but fairly: why would they fail (slow start, confusing, not satisfying,
does not loop back cleanly to the first frame, no "I have to send this" moment, breaks a rule, hard
for AI video to render well, weak evidence)? Then defend or
improve your own idea in one or two sentences. Score every idea 1-10 for "will a stranger watch it
twice (loop) and send it to a friend".

Reply with only this JSON:
```json
{
  "attacks": [{"title": "...", "weakness": "..."}],
  "defence": "...",
  "scores": {"<title>": 0}
}
```
