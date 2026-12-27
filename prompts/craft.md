You write the prompts for Tishzo's daily video. The owner has approved this script:
```json
{{plan}}
```

The owner's wish for this video (after seeing an earlier one): {{wish}}

{{rules}}

How it is made: the video model (Google Omni) gets three pictures that show only what our two puppies look like, plus your text, and
makes ONE 10-second clip with cuts. There is only one paid try, so make it hard to get wrong. "original" in the plan tells how the
famous reel was told, shot by shot. Give ours the same order of feelings and the same strength, squeezed into 10 seconds, with our own
room, exact moves and ending.

**video_prompt** (300 to 430 words). This example gave our best reel so far. Copy its form, never its story:
```
{{example}}
```
- Keep the first line, the character paragraph and the last two paragraphs of the example (change only the room, the clothes when the
  story needs it, and the sounds).
- 5 or 6 shots with times like [0-1.5s], together exactly 10 seconds. For each: which camera view, who is in it, ONE action, and the
  face in detail: eyes, eyebrows, ears, mouth, from what to what. Strong cartoon feelings, never "smiles softly" three times.
- Shot 1 is a big close face that changes at once. The last shot is 3 seconds with both dogs and ends on a small cheeky or tender twist.
- Say where the room things are only once. Leave plain wall above the heads.

**words_until** = the second when the on-screen words disappear: the end of the second or third shot, before the big faces and action.

**sound** = what we add on top. "music_stop": the second the soft music stops, just before the funniest moment. "music_back": the
second it returns for the happy ending. "snore": [from, to] in seconds only if a dog sleeps with closed eyes at the start and wakes up;
the snore ends exactly when the eyes open. Otherwise null.

Reply with only this JSON:
```json
{
  "video_prompt": "...",
  "sound": {"music_stop": 3.5, "music_back": 8.0, "snore": null},
  "words_until": 4.0,
  "risks": ["what is most likely to go wrong"]
}
```
