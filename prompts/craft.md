You write the prompts for Tishzo's daily video. The owner has approved this script:
```json
{{plan}}
```

The owner's wish for this video (after seeing an earlier one): {{wish}}

{{rules}}

How it is made: an image model draws the FIRST FRAME (it also gets a picture of our couple). Then a video model
(Google Omni) animates that one picture into a 10-second clip. There is only one paid try, so make it hard to get wrong.

**start_image_prompt**
- Begin: "Use the reference picture for the two characters. Keep both dogs EXACTLY the same: faces, fur colours and
  markings, ears, eyes and body size." Then the new scene.
- The joke or problem is already visible. Both faces large, turned to the camera, in the middle of the picture.
- Say exactly who is left and right, how each one sits or lies, where every paw is, and that each dog has two arms, two
  legs and one tail. Bright, warm room. The top third of the picture is plain empty wall (the text goes there).
- End with: "High-end soft 3D animated film, plush softness, extremely soft detailed fur, wet sparkling eyes. No text, no
  letters, no logos, no watermark, no humans."

**video_prompt**
- Begin: "Use the image as the first frame. A single continuous, unbroken shot. The camera is locked off and never pans, zooms or
  follows. Real-time speed."
- Then time blocks in whole seconds: [0-3s], [3-7s], [7-10s]. One action each, in plain physical words: who, which paw,
  which direction, how far, how fast.
- Call them "the brown dog" and "the white dog". Do NOT describe their looks again: that confuses the model. Do not
  contradict the first frame.
- Say what the still dog does while the other moves. Both dogs stay in the picture the whole time.
- Both faces change clearly, and they end closer together than they began.
- End with one sentence with the real sounds of the scene (sheets rustling, tiny cute puppy sounds such as a little gasp or a happy hum),
  then: "No music. No dialogue or words. No text on screen. No scene cuts."

**sound** = what we add on top. "music_stop": the second the soft music stops, just before the funniest moment. "music_back": the
second it returns for the happy ending. "snore": [from, to] in seconds only if a dog sleeps with closed eyes at the start and wakes up;
the snore ends exactly when the eyes open. Otherwise null.

Reply with only this JSON:
```json
{
  "start_image_prompt": "...",
  "video_prompt": "...",
  "sound": {"music_stop": 3.5, "music_back": 8.0, "snore": null},
  "risks": ["what is most likely to go wrong"]
}
```
