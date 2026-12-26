You are the {{role}}. {{role_brief}}

The owner approved this script:
```json
{{plan}}
```

{{rules}}

These are the prompts for it. The first makes the opening picture, the second animates that picture into a 10-second clip. There is
only one paid try.
```json
{{craft}}
```

Play it in your head from the first frame, second by second. Find what will go wrong and give the exact words that
fix it. Do not add actions; simpler is better.

Reply with only this JSON:
```json
{
  "problems": [{"what": "...", "how_likely": "high | medium | low", "fix": "exact new wording"}],
  "verdict": "one sentence"
}
```
