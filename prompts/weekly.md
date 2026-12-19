Write Tishzo's weekly summary for the owner. Today is {{date}}. Keep it very simple and short:
plain words, no jargon.

Judge reels mostly by share_rate (shares per 100 reached) and watch_pct (over 100% = people
replayed the loop), then views. Numbers:
```json
{{history}}
```

Playbook:
{{playbook}}

Reply with only this JSON:
```json
{
  "best_reel": "title or link + views + shares",
  "worst_reel": "title or link + views",
  "lesson": "the one thing we learned this week",
  "next_week": "the one thing we will do more of next week",
  "best_formula": "current best formula in one sentence"
}
```
