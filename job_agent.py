#!/usr/bin/env python3
"""
Job Agent — a starter internship-hunting agent modeled on a real workflow:

  1. SEARCH    find postings (pluggable sources: RSS feeds, board APIs, manual URLs)
  2. GATE      check each posting against profile.json (degree, graduation window,
               required skills) — deterministic rules, no guessing
  3. DECIDE    clean pass -> queue for application; borderline -> ask the human;
               fail -> log and drop
  4. APPLY     (human-approved) fill the application truthfully from profile.json
  5. TRACK     every application, status, and deadline in applications.csv

The gate checker below runs today with no API key. To make it an LLM agent,
plug a model into llm_fit_review() — the model reads the posting and the
profile and explains borderline calls; the hard gates stay rule-based so the
agent can never talk itself into claiming a skill the candidate doesn't have.

Usage:
  python3 job_agent.py check posting.txt        # gate-check one posting
  python3 job_agent.py fetch <board>            # pull a Greenhouse board, gate-check its intern roles
  python3 job_agent.py explain posting.txt      # LLM explanation of the fit (needs ANTHROPIC_API_KEY)
  python3 job_agent.py add "Adobe" "PM Intern" "R173408" submitted
  python3 job_agent.py list                     # show the tracker
"""

import csv
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PROFILE = json.loads((HERE / "profile.json").read_text())
TRACKER = HERE / "applications.csv"
TRACKER_FIELDS = ["company", "role", "req_id", "status", "date", "notes"]

# ---------------------------------------------------------------- gates

UNDERGRAD_ONLY = ["undergraduate only", "pursuing a bachelor's", "pursuing a bachelor",
                  "rising junior", "rising senior", "bachelor's degree in progress"]
PHD_ONLY = ["phd only", "ph.d. candidates only", "doctoral candidates only"]
GRAD_WINDOW = re.compile(
    r"graduat\w+ (?:between|from|in|by)?\s*(?:december|dec|may|june|spring|fall)?\s*"
    r"(202[6-8])\b", re.I)


def gate_check(posting_text: str) -> dict:
    """Return {verdict, reasons} — verdict is PASS, BORDERLINE, or FAIL."""
    text = posting_text.lower()
    reasons, flags = [], []

    for phrase in UNDERGRAD_ONLY:
        start = 0
        while True:
            idx = text.find(phrase, start)
            if idx == -1:
                break
            # "pursuing a bachelor's or master's" is NOT undergrad-only —
            # check the surrounding sentence for a graduate option before failing.
            window = text[max(0, idx - 40):idx + len(phrase) + 60]
            if "master" not in window and "graduate" not in window:
                return {"verdict": "FAIL",
                        "reasons": [f"Undergraduate-only wording: '{phrase}'"]}
            start = idx + len(phrase)
    for phrase in PHD_ONLY:
        if phrase in text:
            return {"verdict": "FAIL", "reasons": [f"PhD-only wording: '{phrase}'"]}

    for m in GRAD_WINDOW.finditer(text):
        if int(m.group(1)) <= 2028:
            return {"verdict": "FAIL",
                    "reasons": [f"Graduation window ends {m.group(1)}; candidate graduates Dec 2029"]}

    # Required-skill scan: a never-claim skill in a "required/requirements/must have"
    # section fails the posting; elsewhere it is a borderline flag.
    required_zone = text
    for marker in ["requirements", "qualifications", "what you'll need", "must have"]:
        idx = text.find(marker)
        if idx != -1:
            required_zone = text[idx:idx + 3000]
            break
    for skill in PROFILE["never_claim_skills"]:
        if skill in required_zone:
            return {"verdict": "FAIL", "reasons": [f"Requires '{skill}' — on the never-claim list"]}
        if skill in text:
            flags.append(f"Mentions '{skill}' (preferred?) — human should confirm")

    if flags:
        return {"verdict": "BORDERLINE", "reasons": flags}
    return {"verdict": "PASS", "reasons": ["No gate violations found"]}


def llm_fit_review(posting_text: str) -> str:
    """
    LLM step: ask a model to explain the fit in plain language. The rule-based
    gates above stay in charge — the model explains, it never overrides.

    Needs an API key in the environment:  export ANTHROPIC_API_KEY=...
    Without a key it explains how to enable it and returns the rule verdict.
    """
    verdict = gate_check(posting_text)
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return (f"[LLM not configured — set ANTHROPIC_API_KEY to enable explanations]\n"
                f"Rule-based verdict: {verdict['verdict']} — {'; '.join(verdict['reasons'])}")
    prompt = (
        "You are the fit reviewer for a job agent. Candidate profile:\n"
        + json.dumps(PROFILE, indent=1)
        + "\n\nJob posting:\n" + posting_text[:8000]
        + "\n\nIn 3-5 plain sentences: does this posting fit the candidate? Name the "
          "single biggest concern, if any. Never suggest claiming a skill that is "
          "not in claimable_skills."
    )
    body = json.dumps({
        "model": os.environ.get("AGENT_MODEL", "claude-sonnet-4-5"),
        "max_tokens": 400,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    return data["content"][0]["text"]


# ---------------------------------------------------------------- board feed

ROLE_KEYWORDS = ["data", "analy", "software", "product", "intern", "cyber",
                 "information", "machine learning", "engineer"]


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def reload_profile():
    """Re-read profile.json (the GUI's settings panel can edit it)."""
    global PROFILE
    PROFILE = json.loads((HERE / "profile.json").read_text())
    return PROFILE


def board_jobs(board: str, keywords: list | None = None) -> list[dict]:
    """Structured board pull for the GUI: [{title, req_id, url, verdict, reasons, tracked}]"""
    keywords = keywords or ROLE_KEYWORDS
    url = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
    req = urllib.request.Request(url, headers={"User-Agent": "job-agent/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        jobs = json.loads(resp.read())["jobs"]
    out = []
    for job in jobs:
        title = job["title"]
        if "intern" not in title.lower():
            continue
        if not any(k in title.lower() for k in keywords):
            continue
        req_id = str(job["id"])
        text = _strip_html(job.get("content", ""))
        result = gate_check(f"{title}\n{text}")
        out.append({"title": title, "req_id": req_id, "url": job["absolute_url"],
                    "verdict": result["verdict"], "reasons": result["reasons"],
                    "tracked": already_applied(req_id), "text": f"{title}\n\n{text}"})
    return out


def fetch_board(board: str):
    """Pull a company's Greenhouse board (public API) and gate-check its roles."""
    jobs = board_jobs(board)
    print(f"{board}: intern roles matching your keywords:")
    postings_dir = HERE / "postings"
    postings_dir.mkdir(exist_ok=True)
    for job in jobs:
        dup = " [already tracked]" if job["tracked"] else ""
        print(f"\n{job['verdict']:<10} {job['title']}  (req {job['req_id']}){dup}")
        for r in job["reasons"]:
            print(f"           - {r}")
        print(f"           {job['url']}")
        if job["verdict"] in ("PASS", "BORDERLINE") and not job["tracked"]:
            (postings_dir / f"{board}-{job['req_id']}.txt").write_text(job["text"])
    print(f"\n{len(jobs)} intern roles matched. "
          f"PASS/BORDERLINE postings were saved to postings/ for review.")


# ---------------------------------------------------------------- tracker

def _ensure_tracker():
    if not TRACKER.exists():
        with TRACKER.open("w", newline="") as f:
            csv.DictWriter(f, fieldnames=TRACKER_FIELDS).writeheader()


def already_applied(req_id: str) -> bool:
    _ensure_tracker()
    with TRACKER.open() as f:
        return any(row["req_id"] == req_id for row in csv.DictReader(f))


def add_application(company, role, req_id, status, notes=""):
    if req_id and already_applied(req_id):
        print(f"DUPLICATE BLOCKED: req {req_id} is already in the tracker.")
        return
    from datetime import date
    _ensure_tracker()
    with TRACKER.open("a", newline="") as f:
        csv.DictWriter(f, fieldnames=TRACKER_FIELDS).writerow(
            {"company": company, "role": role, "req_id": req_id,
             "status": status, "date": date.today().isoformat(), "notes": notes})
    print(f"Tracked: {company} — {role} ({req_id}) [{status}]")


def list_applications():
    _ensure_tracker()
    with TRACKER.open() as f:
        rows = list(csv.DictReader(f))
    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"{len(rows)} applications tracked: {counts}")
    for r in rows:
        print(f"  {r['date']}  {r['company']:<22} {r['role']:<45} {r['req_id']:<12} {r['status']}")


# ---------------------------------------------------------------- main

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "check" and len(sys.argv) > 2:
        result = gate_check(Path(sys.argv[2]).read_text())
        print(result["verdict"])
        for r in result["reasons"]:
            print(" -", r)
    elif cmd == "fetch" and len(sys.argv) > 2:
        fetch_board(sys.argv[2])
    elif cmd == "explain" and len(sys.argv) > 2:
        print(llm_fit_review(Path(sys.argv[2]).read_text()))
    elif cmd == "add" and len(sys.argv) > 5:
        add_application(*sys.argv[2:6])
    else:
        list_applications()
