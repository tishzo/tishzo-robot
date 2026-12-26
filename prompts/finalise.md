You make the final prompts for Tishzo's daily video. Script the owner approved:
```json
{{plan}}
```

{{rules}}

Draft:
```json
{{craft}}
```

What the reviewers found:
```json
{{reviews}}
```

Apply every fix that makes the result safer or clearer, and drop anything that adds actions. The story must stay the one the
owner approved. Keep the opening sentences of both prompts. Keep video_prompt under 230 words. Check that the two prompts agree
about left and right, paws and room.

Reply with only this JSON:
```json
{
  "start_image_prompt": "...",
  "video_prompt": "...",
  "sound": {"music_stop": 3.5, "music_back": 8.0, "snore": null},
  "changes": ["the most important changes, short"]
}
```
