# Tishzo robot

A daily robot for the Tishzo Instagram page. It runs free on GitHub, thinks with your Claude Pro
plan, makes pictures and video with Gemini, and **never posts without your YES**.

## Your day
| Time (IST) | What happens |
|---|---|
| ~8:30 AM | Email 1: **today's story** in simple words, with a link to the original reel and its views and likes. Reply **YES** or **NO** + what to change. NO = another story (free, up to 4 a day). |
| ~30 min after YES | Email 2: the **video** (attached) + a frame-by-frame check. Reply **YES** or **NO**. NO = not posted, nothing more spent. AGAIN + what to change = one new paid video. |
| 7 PM | Posts to Instagram, Facebook and YouTube with the AI label. (A YES after 7 PM posts right away, until 11 PM.) |

No reply = nothing posted. Any problem = one warning email, and it stops safely.

## How it decides (every morning)
1. **Learn**: reads your reels' numbers (views, skip rate, watch time, shares, saves, comments),
   writes a report card (`reports/`) and updates `playbook.md`.
2. **Debate**: Data Agent, Trend Agent (searches the web) and Viewer Agent each pitch an idea, attack
   each other's, and a Judge picks the winner (`research/`).
3. **Make**: your YES to the story → prompts written and attacked by agents → one 10 s video in 5-6 quick shots, from pictures of our puppies
   → our sound, words and name → Claude checks every half second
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

## Timer
GitHub's own schedule is often hours late. `timer.yml` waits 15 minutes in the environment `timer`, wakes the robot and starts
itself again. Needs once: Settings → Environments → `timer` → Wait timer 15 minutes.

## Test
`python tests/test_daily.py` plays whole days with fakes: free, posts nothing.

## Files
- `robot/scout.py` ranks other pages' reels by views and likes · `robot/sound.py` music, snore and mixing
- `robot/main.py` daily flow · `robot/claude.py` Claude Code (headless) · `robot/gemini.py` pictures
  and video · `robot/instagram.py` post + numbers · `robot/mailer.py` emails and
  replies · `robot/video.py` finishing · `robot/media.py` public video links
- `prompts/` what each agent is told (`rules.md` = the page rules) · `playbook.md` what it learned
- `data/` numbers, plans, spend · `reports/` report cards · `research/` debates · `state/` today
