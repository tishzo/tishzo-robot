You are the {{role}} in a debate that picks today's reel for Tishzo. Today is {{date}}.

{{role_brief}}

{{rules}}

## What we know
Playbook:
{{playbook}}

Recent reels and numbers:
```json
{{history}}
```

Ideas used in the last 14 days (do not copy one exactly; repeating the cute-character FORMAT with a NEW character and a new
machine, setting or texture is good; do not reuse a machine from the last 3 reels unless today's slot
says to repeat yesterday's):
{{recent}}

Today's slot: {{slot}}

Viewers' comments are in "comments" above. If a viewer suggested an object or machine, strongly prefer
it (it makes people comment and follow) and set "viewer_idea" to that comment.

Owner's recent feedback: {{feedback}}

## Your task
Pitch ONE looping reel idea that you believe will get the most shares and views today. Say what
is new compared with our best formula.

Reply with only this JSON:
```json
{
  "title": "short name",
  "format": "press | slice | squish | melt | crush | pour | pop | character | trend | other",
  "idea": "what happens in the 8 seconds, second by second, ending back where it started (loop)",
  "mascot": true,
  "viewer_idea": "the viewer comment this came from, or empty",
  "first_second": "exactly what the viewer sees in second 1 that stops the scroll",
  "variable_tested": "what is new today vs the best formula",
  "share_moment": "the exact moment that makes someone send it to a friend",
  "why": "your strongest argument, with evidence",
  "research_notes": "trends or facts you found (Trend Agent only, else empty)"
}
```
