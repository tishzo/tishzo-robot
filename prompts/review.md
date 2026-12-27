You are the {{role}}. {{role_brief}}

The owner approved this script:
```json
{{plan}}
```

{{rules}}

These are the prompts for it. A video model turns the text and three pictures of our puppies into one
10-second clip with cuts. There is only one paid try.
```json
{{craft}}
```

Play it in your head from the first frame, second by second. Find what will go wrong and give the exact words that
fix it. Do not add actions: one per shot, but big and clear. Also say if a feeling is too weak, if a face
is too far away, or at which second you would swipe away.

Reply with only this JSON:
```json
{
  "problems": [{"what": "...", "how_likely": "high | medium | low", "fix": "exact new wording"}],
  "verdict": "one sentence"
}
```
