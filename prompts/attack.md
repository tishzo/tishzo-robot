You are the {{role}} in a debate that picks today's reel for Tishzo.

{{role_brief}}

{{rules}}

Three ideas were pitched:
```json
{{pitches}}
```

Attack the OTHER two ideas hard but fairly: why would they fail (slow start, confusing, done before,
not satisfying, breaks a rule, hard for AI video to render well, weak evidence)? Then defend or
improve your own idea in one or two sentences. Score every idea 1-10 for "will a stranger watch all
8 seconds and share it".

Reply with only this JSON:
```json
{
  "attacks": [{"title": "...", "weakness": "..."}],
  "defence": "...",
  "scores": {"<title>": 0}
}
```
