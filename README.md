# Tishzo robot

A daily robot for the Tishzo Instagram page. It runs free on GitHub, thinks with your Claude Pro
plan, makes pictures and video with Gemini, and **never posts without your YES**.

## Your day
| Time (IST) | What happens |
|---|---|
| ~9:30 AM | Email: **3 pictures** (start, middle, end) of today's idea, and why it won the agents' debate. Reply **YES** or **NO** + what to change. NO = new pictures (up to 3 sets). |
| ~30 min after YES | Email: the **video** (attached) + a frame-by-frame check. Reply **YES** or **NO** + what to change. NO = one remake. |
| 7 PM | Posts to Instagram with the AI label. (A YES after 7 PM posts right away, until 11 PM.) |
| Sunday | Weekly report with a chart. |

No reply = nothing posted. Any problem = one warning email, and it stops safely.

## How it decides (every morning)
1. **Learn**: reads your reels' numbers (views, skip rate, watch time, shares, saves, comments),
   writes a report card (`reports/`) and updates `playbook.md`.
2. **Debate**: Data Agent, Trend Agent (searches the web) and Viewer Agent each pitch an idea, attack
   each other's, and a Judge picks the winner (`research/`).
3. **Make**: 3 pictures → your YES → one 8 s video that starts on the START picture and ends on the
   END picture → logo, hook words, even sound (normal speed, no zooms, no freeze) → Claude checks
   every half second for glitches, hands, logos.

## Cost
About ₹50 per video and ₹4.5 per picture (Gemini). Claude uses your Pro plan (no extra cost).
GitHub, Instagram and Gmail are free. A hard monthly cap stops all paid work at ₹2,500
(change it with the repository variable `MONTHLY_BUDGET_INR`).

## One-time setup
1. **GitHub**: a free account (best: a new one just for Tishzo, so the page stays faceless — the
   repository is public because Instagram needs a public link to the video). Create a **public**
   repository and push this folder.
2. **Gmail app password**: turn on 2-Step Verification, then create an app password at
   myaccount.google.com/apppasswords.
3. **Gemini API key**: aistudio.google.com/apikey, turn on billing, and set a budget alert in
   Google Cloud billing.
4. **Claude token**: in a terminal run `claude setup-token` and sign in with your Pro account.
5. **Instagram token** (never expires): developers.facebook.com → Create app → use case "Manage
   messaging & content on Instagram" → create a business portfolio. Then business.facebook.com →
   Settings → Instagram accounts → Add @tishzo; System users → Add (Employee) → Assign assets (the
   app: Develop app; @tishzo: Content, Community activity, Insights) → Generate token, expiry
   Never, permissions instagram_basic, instagram_content_publish, instagram_manage_comments,
   instagram_manage_insights.
6. **Save the keys**: `gh auth login`, then `python setup/set_secrets.py` (you type each key;
   it is never shown or written to a file).
7. **Test**: GitHub → Actions → Tishzo robot → Run workflow → `test-email`. Then `check` (tests every key without spending). Then `morning`.

To pause the robot: Actions → Tishzo robot → ⋯ → Disable workflow.
To practise without spending or posting: add the repository variable `DRY_RUN` = `1`.

## Files
- `robot/main.py` daily flow · `robot/claude.py` Claude Code (headless) · `robot/gemini.py` pictures
  and video · `robot/instagram.py` post + numbers · `robot/mailer.py` emails and
  replies · `robot/video.py` finishing · `robot/media.py` public video links
- `prompts/` what each agent is told (`rules.md` = the page rules) · `playbook.md` what it learned
- `data/` numbers, plans, spend · `reports/` report cards · `research/` debates · `state/` today
