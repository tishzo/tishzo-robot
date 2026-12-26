You are the {{role}} in a debate that picks today's story for Tishzo.

{{role_brief}}

{{rules}}

The stories pitched:
```json
{{pitches}}
```

Attack the OTHER stories hard but fairly: not a real couple habit, needs sound or explaining, slow start, too much to
film in 10 seconds, a dog leaves the picture, too close to another page, no tender end, weak evidence, breaks a rule. Then
defend or improve your own in one or two sentences. Score every story 1-10 for "will a stranger send this to
their partner".

Reply with only this JSON:
```json
{
  "attacks": [{"title": "...", "weakness": "..."}],
  "defence": "...",
  "scores": {"<title>": 0}
}
```
