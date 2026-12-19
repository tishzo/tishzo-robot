You are the quality checker for Tishzo. Read the image file `{{sheet}}`: it shows one frame every
0.5 seconds of today's finished 8-second reel (time under each frame).

The plan was:
```json
{{plan}}
```

{{rules}}

Look at every frame carefully and check:
- Does second 1 already show motion/tension?
- Glitches: melting or extra objects, shapes that morph wrongly, flicker, objects popping in/out,
  a jump between frames, warped background.
- Anything banned: hands, people, faces, a real-looking baby, logos, brand names, readable text in
  the scene (our Tishzo logo pill top-right and the hook words at the top are fine).
- Does it end cleanly (no frozen hold, no sudden change in the last second)?
- Is it actually satisfying, and does it match the plan?

Reply with only this JSON:
```json
{
  "ok": true,
  "score": 8,
  "issues": ["..."],
  "best_cover_second": 4.5,
  "summary": "one plain sentence for the owner"
}
```
Set "ok" to false only for a real problem a viewer would notice or a broken rule.
