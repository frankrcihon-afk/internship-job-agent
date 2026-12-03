# Job Agent — an internship-hunting agent

**▶ Live web app: https://frankrcihon-afk.github.io/internship-job-agent/** — the full GUI in your browser, no install. (The Python version below adds the shared CSV tracker and LLM explanations.)

Built by [SumThing Data](https://linktr.ee/sumthingdata) — *Your numbers, explained.*
A starter agent that does the same job as a human-run internship pipeline:
**find postings → check them against your real eligibility → apply truthfully →
track everything → only bother the human for decisions and secrets.**

## How it maps to the real workflow

| Stage | What it does | Rule it never breaks |
|---|---|---|
| **Search** | Pulls postings from job boards / feeds | Verify the posting is live on the employer's *official* board before trusting it |
| **Gate** | Rule-based check against `profile.json`: degree level, graduation window, required skills | Never claim a skill that isn't in `claimable_skills`; required never-claim skill = automatic fail |
| **Decide** | PASS → queue to apply. BORDERLINE → ask the human, naming the one concern. FAIL → log and drop | A borderline is never applied to silently |
| **Apply** | Fills the employer's form from the profile, with the tailored resume | Human sets every password; human answers legal attestation/disclosure questions the profile doesn't cover |
| **Track** | `applications.csv` — company, role, req ID, status, date | Same req ID can never be applied to twice |
| **Report** | Daily summary: new submissions, rejections, deadlines, open human-only steps | One consolidated ask, not scattered pings |

## Run the GUI

```bash
python3 gui.py        # then open http://127.0.0.1:8765
```

A four-panel web interface over the same engine — no dependencies beyond
Python's standard library:

1. **Gate-check a posting** — paste posting text, get PASS / BORDERLINE /
   FAIL with the reasons.
2. **Scan a company's board** — pulls a live Greenhouse board and
   gate-checks every matching intern role.
3. **Application tracker** — the submissions ledger, duplicates blocked.
4. **Customize** — tailor the agent to any user:
   - **Role types** to look for (data, software, product, cyber, …)
   - **Terms in scope** (Summer / Spring / Fall / co-op / year-round)
   - **Location scope** (anywhere, remote-only, a region)
   - **Scan filter** (all verdicts, PASS only, PASS + BORDERLINE, …)
   - **Theme** (dark / light)
   - **Claimable skills and never-claim skills** — editing these rewrites
     `profile.json`, and the gate checker obeys the new lists immediately.

Settings persist in `settings.json`; the profile persists in
`profile.json`.

## Files

- `profile.json` — the candidate: education, target roles, claimable vs. never-claim
  skills, hard gates. **This file is the agent's conscience** — every decision
  traces back to it.
- `job_agent.py` — the gate checker + tracker. Runs today, no API key needed:
  - `python3 job_agent.py check posting.txt` → PASS / BORDERLINE / FAIL with reasons
  - `python3 job_agent.py fetch <greenhouse-board>` → scan a company's live board
  - `python3 job_agent.py explain posting.txt` → LLM fit explanation (needs `ANTHROPIC_API_KEY`)
  - `python3 job_agent.py add "Adobe" "PM Intern" "R173408" submitted`
  - `python3 job_agent.py list`
- `gui.py` — the web GUI described above.
- `applications.csv` — created on first `add`; the submission ledger.

## Making it a full LLM agent

1. **Model**: get an API key (Anthropic / OpenAI) and implement `llm_fit_review()`
   in `job_agent.py`. The model's job is *explaining* borderline fits — the
   rule-based gates stay in charge, so the agent can't talk itself into
   overstating the candidate.
2. **Search tool**: add a source — Greenhouse/Lever board APIs are public JSON;
   Workday boards need a browser. Start with one board you care about.
3. **Browser tool**: applying means real forms on real sites (Playwright works).
   Keep the human in the loop for passwords, CAPTCHAs, and attestations.
4. **Schedule**: run the search+gate stages daily (cron), and deliver one
   morning briefing instead of real-time noise.
5. **Guardrails**: spend/loop limits, duplicate check before every submission,
   and a log of every answer the agent gave, so mistakes get caught the same day.

## Design lessons baked in

- **Verify at apply time, not just search time** — aggregator mirrors lag the
  real boards; postings close and req numbers change.
- **A confirmation page is not proof** — check the employer's portal or the
  confirmation email before counting a submission.
- **Secrets stay with the human** — passwords are entered by the candidate
  through a secure flow, never stored in the profile or the code.
- **Silence is not approval** — an unanswered borderline stays unanswered.
