# IEPC Email Invitation Tool (v2: spam-safe edition)

Sends up to **250 invitation emails a day** (Brevo's free plan allows 300) through Brevo **without wrecking your sender reputation**:
warm-up ramp, working one-click unsubscribe, automatic bounce/complaint suppression, spam checklist,
domain-authentication check, and hard stops whenever something looks unhealthy.

> **Honest limit:** no tool can *guarantee* inbox placement. Gmail/Outlook decide that. This tool removes every
> avoidable cause of spam-foldering. The two things only you control are **(1)** that your domain's DNS is
> authenticated (step 6) and **(2)** that you only email people who expect to hear from you.

## What it does for you

| Guardrail | How it works |
|---|---|
| **Daily limit: 250** | Hard-capped at 250/day (`DAILY_LIMIT`, ceiling `DAILY_LIMIT_CEILING`). Test emails count too. Even if `.env` says 300 it stops at 250. The rest of a long list continues the next day. |
| **Warm-up ("heating up")** | Daily cap ramps 20 → 30 → 40 → 50 → 75 → 100 → 125 → 150 → 200 → 250, one step per day you send. Pause >7 days and it steps back. |
| **Real unsubscribe** | Every email gets a signed one-click link, the `List-Unsubscribe` headers (Gmail/Yahoo's native Unsubscribe button), and a footer with your postal address. Unsubscribed people are blocked forever. |
| **Bounce + complaint handling** | Brevo reports bounces/spam complaints to your Render service; they join the suppression list automatically. 3 soft bounces = suppressed. |
| **Fail-closed** | If the unsubscribe list can't be checked, **nothing is sent**. |
| **Spam checklist** | ~50 blocked scam phrases, ~40 warn phrases, ALL CAPS, `!!!`, link shorteners, hidden text, fake `Re:`, phishing-style links, too many links/images, unfilled `{placeholders}`. Blocks stop the send. |
| **Test first** | Recommended (not required): send yourself a test of the exact wording before a real send. |
| **Domain check** | Looks up SPF / DKIM / DMARC and shows warnings. Missing records no longer block sending. |
| **Health monitor** | Pauses if bounces >3%, blocks >2%, or complaints >0.1% (Gmail's own line). Also aborts mid-run after 8 failures in a row. |
| **List hygiene** | On upload: removes duplicates, bad syntax, system addresses (`noreply@`, `postmaster@`…), disposable domains, typo domains (`gmial.com`), domains with no mail server, and anyone suppressed before. |
| **Human pacing** | Random 3–8 s pause between emails, plain-text twin of every email, no tracking pixels, one email at a time. |

## The dashboard (v3)
One page, seven tabs, everything updates live — no refreshing:

| Tab | What you get |
|---|---|
| **Dashboard** | “What to do next” banner, today's quota, a 4-step workflow, and the *Ready to send?* checklist. |
| **Contacts** | Drag-and-drop upload, cleaning summary, searchable/filterable list, and why anything was removed. |
| **Invitation** | Editor with **live email preview + spam check as you type**, placeholder buttons, test-send. |
| **Send live** | Progress ring, sent / not-sent counters, “next email in 4.2 s” countdown, ETA, safety-gate steps, and every recipient moving *waiting → sending → sent / not sent* with the reason for each failure. Stop button. |
| **Sent & not sent** | Permanent log of every attempt. Filter Sent / Not sent (failed, retry later, skipped), Today / All time, search, **export CSV**, one-click *Retry failed*. |
| **Replies** | Live feed with unread markers and search. |
| **Safety** | SPF/DKIM/DMARC status, warm-up chart, unsubscribe list, Brevo delivery stats. |

**Try it without sending anything:** `python -m tools.demo` (or double-click `run_demo.bat`) → http://127.0.0.1:8001 with fake contacts and fake sends.

## Setup (in this order)

### 1. Put the new files in your project
Unzip **over** your existing `new_agent` folder (keeps your `.env`, `.git` and `data/contacts.db`; the old database upgrades itself automatically).

### 2. Install (PowerShell, in the project folder)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m tools.make_secrets
```
`make_secrets` prints three random values. Keep that window handy.

### 3. Edit `.env` (compare with `.env.example`)
Add: `ORG_NAME`, `ORG_ADDRESS` (a real postal address), `UNSUBSCRIBE_SECRET`, `ADMIN_API_KEY`, `WEBHOOK_SECRET`, `PUBLIC_BASE_URL`.
The dashboard's **“Ready to send?”** list tells you exactly what's still missing.

### 4. Update the Render service (it hosts the unsubscribe page, so this is mandatory)
1. `git add . && git commit -m "v2" && git push` (Render redeploys). Start command stays: `uvicorn webhook.main:app --host 0.0.0.0 --port $PORT`
2. In Render → your service → **Environment**, add the **same** values: `UNSUBSCRIBE_SECRET`, `ADMIN_API_KEY`, `WEBHOOK_SECRET`, `ORG_NAME`, and (optional) `BREVO_API_KEY`.
3. **Keep it awake:** Render's free tier sleeps after ~15 min and takes ~1 minute to wake, which can make Gmail's one-click unsubscribe fail. Add a free [UptimeRobot](https://uptimerobot.com) monitor pinging `https://<your-service>/health` every 5 minutes (or use a paid instance).
4. Free-tier disk is wiped on redeploy. That's OK: the local app copies every unsubscribe into `contacts.db` before each send. Still, avoid redeploying while a campaign is running.

### 5. Connect Brevo's webhooks (once)
```powershell
python -m webhook.update_webhook https://reply-inbox-agent.onrender.com
python -m webhook.setup_event_webhook https://reply-inbox-agent.onrender.com
```
The first re-points reply capture (it now needs the secret key). The second sends bounces/complaints to your service.

### 6. Authenticate your domain (the biggest spam factor)
In Brevo: **Senders, Domains & Dedicated IPs → Domains → add/authenticate `iepcin.com`**, and add the DNS records it shows (SPF, DKIM, and the Brevo code). Then add DMARC at your DNS host:
`TXT  _dmarc.iepcin.com  →  v=DMARC1; p=none; rua=mailto:you@iepcin.com`
Check with the dashboard's **Check my domain** button, or `python -m monitor.dns_check`.

### 7. Run
```powershell
.\run_dashboard.bat        # or: python -m uvicorn ui.dashboard:app --port 8000
```
Open http://localhost:8000, then: **Upload list → Write invitation (read the checklist) → Send test to yourself → Send now.**
In the test email in Gmail: ⋮ → *Show original* → SPF, DKIM, DMARC should all say **PASS**. Also try [mail-tester.com](https://www.mail-tester.com) (aim for 9+/10).

## Daily use
Click **Send now** each day (or schedule `send_daily.bat`). Keep it running every day during warm-up. Skipping days slows the ramp.
Failed contacts from the old version? `python -m pipeline.tracker requeue` puts them back in the queue.

## Rules that protect you
* Only email people who know you. Complaints are what get a domain blacklisted.
* Keep the invitation short, plain text, 1–2 links, no images, no ALL CAPS, no "free/act now" wording.
* If the dashboard stops sending ("STOPPED — …"), read the reason; it is protecting your domain. Don't work around it.
* Replies and "stop emailing me" requests are normal. Reply politely; add anyone who asks to be removed (they're auto-suppressed via the link, or run `python -c "from pipeline.suppression import suppress; suppress('x@y.com','manual')"`).

## Tests
`pip install pytest httpx` then `python -m pytest -q tests`

## Ready-made HTML emails
Invitation tab → **Email design** → pick the template → set the subject → **Save** → **Send test** → send.
Templates are the `.html` files in `email_templates/`; drop in another file and restart to add one.
The file is not edited: the name, the one-click unsubscribe link and your postal address are filled in at send time.
Choose **Write my own message** to go back to the text editor.

## Email status
The **Email status** tab lists the actual addresses: unsubscribed, failed, bounced, complained,
filtered at upload (with the reason) and still waiting. Each list can be searched, copied or exported.
**Download Excel report** (here and on the Dashboard) saves all of them in one `.xlsx` file, one sheet per group.
