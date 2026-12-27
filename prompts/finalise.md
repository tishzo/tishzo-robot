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

Apply every fix that makes the result safer or clearer, keep one action per shot, and make weak feelings stronger. The story must stay the one the
owner approved. Keep the first line, the character paragraph and the last two paragraphs of the draft. Keep video_prompt
under 430 words, and the shot times together exactly 10 seconds.

Reply with only this JSON:
```json
{
  "video_prompt": "...",
  "sound": {"music_stop": 3.5, "music_back": 8.0, "snore": null},
  "words_until": 4.0,
  "changes": ["the most important changes, short"]
}
```
