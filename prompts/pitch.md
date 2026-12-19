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

Ideas used in the last 14 days (do not repeat one unless it is a proven winner, then say so):
{{recent}}

Owner's recent feedback: {{feedback}}

## Your task
Pitch ONE reel idea that you believe will get the most views today. Change only one main thing
compared with our best formula, and name it.

Reply with only this JSON:
```json
{
  "title": "short name",
  "format": "press | slice | squish | melt | crush | pour | pop | character | trend | other",
  "idea": "what happens in the 8 seconds, second by second",
  "first_second": "exactly what the viewer sees in second 1 that stops the scroll",
  "variable_tested": "the one thing we change vs the best formula",
  "why": "your strongest argument, with evidence",
  "research_notes": "trends or facts you found (Trend Agent only, else empty)"
}
```
