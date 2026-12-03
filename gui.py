#!/usr/bin/env python3
"""
Internship Job Agent — web GUI.

Run:  python3 gui.py        then open http://127.0.0.1:8765

Three panels, all powered by job_agent.py (the same engine as the CLI):
  1. Gate-check a posting  — paste posting text, get PASS / BORDERLINE / FAIL
  2. Scan a Greenhouse board — pull a company's live board and gate-check
     every intern role that matches your target keywords
  3. Application tracker — the submissions ledger, with duplicate blocking

Standard library only — no pip installs.
"""

import csv
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import job_agent

SETTINGS_FILE = Path(__file__).parent / "settings.json"
DEFAULT_SETTINGS = {
    "keywords": job_agent.ROLE_KEYWORDS,
    "terms": ["Summer 2027", "Spring 2027", "Fall 2027", "Winter", "co-op", "year-round"],
    "location_scope": "Anywhere in the US / remote",
    "verdict_filter": "ALL",
    "theme": "dark",
}


def _load_settings():
    if SETTINGS_FILE.exists():
        return {**DEFAULT_SETTINGS, **json.loads(SETTINGS_FILE.read_text())}
    return dict(DEFAULT_SETTINGS)

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Internship Job Agent</title>
<style>
  :root { --bg:#0f1420; --card:#1a2233; --line:#2b3852; --text:#e8edf5;
          --muted:#93a3bd; --pass:#2fbf71; --fail:#e5534b; --warn:#e8a33d;
          --input:#0d1220; }
  body.light { --bg:#f2f4f8; --card:#ffffff; --line:#d5dce8; --text:#182238;
          --muted:#5a6a85; --input:#ffffff; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
         background:var(--bg); color:var(--text); }
  header { padding:22px 28px 6px; }
  h1 { margin:0; font-size:24px; }
  header p { color:var(--muted); margin:6px 0 0; }
  main { display:grid; grid-template-columns:repeat(auto-fit,minmax(340px,1fr));
         gap:16px; padding:18px 28px 30px; }
  section { background:var(--card); border:1px solid var(--line);
            border-radius:12px; padding:16px 18px; }
  h2 { margin:0 0 4px; font-size:16px; }
  section p.hint { color:var(--muted); font-size:13px; margin:0 0 10px; }
  textarea, input, select { width:100%; background:var(--input); color:var(--text);
    border:1px solid var(--line); border-radius:8px; padding:9px 10px;
    font:inherit; font-size:14px; margin-bottom:8px; }
  textarea { min-height:120px; resize:vertical; }
  button { background:#2f6fed; color:#fff; border:0; border-radius:8px;
           padding:9px 16px; font:inherit; font-size:14px; cursor:pointer; }
  button:hover { background:#2a62d4; }
  .badge { display:inline-block; padding:2px 10px; border-radius:999px;
           font-weight:700; font-size:13px; }
  .PASS { background:rgba(47,191,113,.18); color:var(--pass); }
  .FAIL { background:rgba(229,83,75,.18); color:var(--fail); }
  .BORDERLINE { background:rgba(232,163,61,.18); color:var(--warn); }
  ul { margin:8px 0 0; padding-left:18px; color:var(--muted); font-size:14px; }
  table { width:100%; border-collapse:collapse; font-size:13.5px; }
  td, th { padding:6px 4px; border-bottom:1px solid var(--line);
           text-align:left; vertical-align:top; }
  a { color:#7aa7ff; }
  .row { display:flex; gap:8px; } .row > * { flex:1; }
  .out { margin-top:10px; } .small { color:var(--muted); font-size:12.5px; }
  .checks { display:flex; flex-wrap:wrap; gap:6px 14px; margin-bottom:10px; }
  .checks label { font-size:14px; color:var(--text); display:flex; gap:5px;
                  align-items:center; }
  .checks input { width:auto; margin:0; }
</style></head>
<body>
<header>
  <h1>🎯 Internship Job Agent</h1>
  <p>Find postings → gate-check them against your real profile → track every application. Borderlines go to a human. Duplicates are impossible.</p>
</header>
<main>
  <section>
    <h2>1 · Gate-check a posting</h2>
    <p class="hint">Paste a posting's text. The checker applies your profile's hard gates: degree level, graduation window, required skills.</p>
    <textarea id="posting" placeholder="Paste the job posting text here…"></textarea>
    <button onclick="checkPosting()">Check this posting</button>
    <div class="out" id="checkOut"></div>
  </section>

  <section>
    <h2>2 · Scan a company's board</h2>
    <p class="hint">Pulls the company's live Greenhouse board and gate-checks every intern role matching your keywords.</p>
    <input id="board" value="andurilindustries" placeholder="Greenhouse board name, e.g. andurilindustries">
    <button onclick="fetchBoard()">Scan board</button>
    <div class="out" id="boardOut"></div>
  </section>

  <section>
    <h2>3 · Application tracker</h2>
    <p class="hint">Every application, by req number. Adding the same req twice is blocked.</p>
    <div class="row">
      <input id="fCompany" placeholder="Company">
      <input id="fRole" placeholder="Role">
    </div>
    <div class="row">
      <input id="fReq" placeholder="Req ID">
      <select id="fStatus">
        <option>submitted</option><option>pending</option>
        <option>rejected</option><option>interview</option>
      </select>
    </div>
    <button onclick="addApp()">Add application</button>
    <div class="out" id="trackerOut"></div>
  </section>

  <section>
    <h2>4 · Customize</h2>
    <p class="hint">Make the agent yours. Settings save automatically and apply to board scans and gate checks.</p>
    <p class="small" style="margin:0 0 4px">Role types to look for</p>
    <div class="checks" id="kwChecks"></div>
    <p class="small" style="margin:0 0 4px">Terms in scope</p>
    <div class="checks" id="termChecks"></div>
    <div class="row">
      <div><p class="small" style="margin:0 0 4px">Location scope</p>
        <select id="locScope">
          <option>Anywhere in the US / remote</option>
          <option>Remote only</option>
          <option>Northeast (NJ / NY / PA)</option>
          <option>Custom — ask me each time</option>
        </select></div>
      <div><p class="small" style="margin:0 0 4px">Board scan shows</p>
        <select id="verdictFilter">
          <option value="ALL">All verdicts</option>
          <option value="PASS">PASS only</option>
          <option value="PASS_BORDERLINE">PASS + BORDERLINE</option>
          <option value="BORDERLINE">BORDERLINE only</option>
        </select></div>
      <div><p class="small" style="margin:0 0 4px">Theme</p>
        <select id="themeSel"><option value="dark">Dark</option>
        <option value="light">Light</option></select></div>
    </div>
    <p class="small" style="margin:8px 0 4px">Skills I can claim (comma-separated)</p>
    <textarea id="claimSkills" style="min-height:56px"></textarea>
    <p class="small" style="margin:0 0 4px">Skills I must never claim (comma-separated)</p>
    <textarea id="neverSkills" style="min-height:56px"></textarea>
    <button onclick="saveSettings()">Save customization</button>
    <span class="small" id="saveMsg"></span>
  </section>
</main>
<script>
async function api(path, body) {
  const res = await fetch(path, body ? {method:'POST',
    headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {});
  return res.json();
}
async function checkPosting() {
  const text = document.getElementById('posting').value;
  const out = document.getElementById('checkOut');
  out.innerHTML = '<span class="small">Checking…</span>';
  const r = await api('/api/check', {text});
  out.innerHTML = `<span class="badge ${r.verdict}">${r.verdict}</span><ul>` +
    r.reasons.map(x => `<li>${x}</li>`).join('') + '</ul>';
}
async function fetchBoard() {
  const board = document.getElementById('board').value.trim();
  const out = document.getElementById('boardOut');
  out.innerHTML = '<span class="small">Pulling the live board…</span>';
  const kw = SETTINGS.keywords.join(',');
  const r = await api('/api/fetch?board=' + encodeURIComponent(board) +
                      '&keywords=' + encodeURIComponent(kw));
  if (r.error) { out.innerHTML = '<span class="small">' + r.error + '</span>'; return; }
  const vf = SETTINGS.verdict_filter;
  const jobs = r.jobs.filter(j => vf === 'ALL' || j.verdict === vf ||
    (vf === 'PASS_BORDERLINE' && (j.verdict === 'PASS' || j.verdict === 'BORDERLINE')));
  out.innerHTML = `<p class="small">${jobs.length} of ${r.jobs.length} matched roles shown</p>` +
    jobs.map(j => `<div style="margin-bottom:8px">
      <span class="badge ${j.verdict}">${j.verdict}</span>
      <a href="${j.url}" target="_blank">${j.title}</a>
      <span class="small">req ${j.req_id}${j.tracked ? ' · already tracked' : ''}</span>
    </div>`).join('');
}
async function loadTracker() {
  const r = await api('/api/applications');
  const el = document.getElementById('trackerOut');
  const counts = {};
  r.rows.forEach(x => counts[x.status] = (counts[x.status]||0)+1);
  el.innerHTML = `<p class="small">${r.rows.length} tracked — ` +
    Object.entries(counts).map(([k,v]) => `${v} ${k}`).join(', ') + '</p>' +
    '<table>' + r.rows.map(x =>
      `<tr><td>${x.date}</td><td>${x.company}</td><td>${x.role}</td><td>${x.req_id}</td><td>${x.status}</td></tr>`
    ).join('') + '</table>';
}
async function addApp() {
  const body = { company: fCompany.value, role: fRole.value,
                 req_id: fReq.value, status: fStatus.value };
  const r = await api('/api/applications', body);
  if (r.error) alert(r.error); else loadTracker();
}
let SETTINGS = {keywords: [], terms: [], location_scope: '', verdict_filter: 'ALL', theme: 'dark'};
const ALL_KEYWORDS = ['data','analy','software','product','cyber','information','machine learning','engineer'];
const ALL_TERMS = ['Summer 2027','Spring 2027','Fall 2027','Winter','co-op','year-round'];
function checkBoxes(elId, items, selected) {
  document.getElementById(elId).innerHTML = items.map(x =>
    `<label><input type="checkbox" value="${x}" ${selected.includes(x) ? 'checked' : ''}> ${x}</label>`).join('');
}
function readBoxes(elId) {
  return [...document.querySelectorAll('#' + elId + ' input:checked')].map(x => x.value);
}
function applySettings() {
  checkBoxes('kwChecks', ALL_KEYWORDS, SETTINGS.keywords);
  checkBoxes('termChecks', ALL_TERMS, SETTINGS.terms);
  document.getElementById('locScope').value = SETTINGS.location_scope;
  document.getElementById('verdictFilter').value = SETTINGS.verdict_filter;
  document.getElementById('themeSel').value = SETTINGS.theme;
  document.body.classList.toggle('light', SETTINGS.theme === 'light');
}
async function loadSettings() {
  const s = await api('/api/settings');
  SETTINGS = s.settings;
  applySettings();
  document.getElementById('claimSkills').value = s.profile.claimable_skills.join(', ');
  document.getElementById('neverSkills').value = s.profile.never_claim_skills.join(', ');
}
async function saveSettings() {
  SETTINGS = { keywords: readBoxes('kwChecks'), terms: readBoxes('termChecks'),
    location_scope: locScope.value, verdict_filter: verdictFilter.value,
    theme: themeSel.value };
  const split = v => v.split(',').map(x => x.trim().toLowerCase()).filter(Boolean);
  await api('/api/settings', { settings: SETTINGS,
    claimable_skills: split(claimSkills.value),
    never_claim_skills: split(neverSkills.value) });
  applySettings();
  document.getElementById('saveMsg').textContent = 'Saved ✓';
  setTimeout(() => saveMsg.textContent = '', 2500);
}
loadSettings();
loadTracker();
</script>
</body></html>"""


def _tracker_rows():
    job_agent._ensure_tracker()
    with job_agent.TRACKER.open() as f:
        return list(csv.DictReader(f))


class Handler(BaseHTTPRequestHandler):
    def _send(self, payload, status=200, content_type="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self._send(PAGE.encode(), content_type="text/html; charset=utf-8")
        elif self.path.startswith("/api/fetch"):
            from urllib.parse import urlparse, parse_qs
            qs = parse_qs(urlparse(self.path).query)
            board = qs.get("board", [""])[0]
            kw = qs.get("keywords", [""])[0]
            keywords = [k for k in kw.split(",") if k] or None
            try:
                jobs = [{k: j[k] for k in ("title", "req_id", "url", "verdict", "reasons", "tracked")}
                        for j in job_agent.board_jobs(board, keywords)]
                self._send({"jobs": jobs})
            except Exception as e:  # board name wrong / board offline
                self._send({"error": f"Could not pull that board: {e}"})
        elif self.path == "/api/settings":
            self._send({"settings": _load_settings(), "profile": job_agent.PROFILE})
        elif self.path == "/api/applications":
            self._send({"rows": _tracker_rows()})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/api/check":
            self._send(job_agent.gate_check(data.get("text", "")))
        elif self.path == "/api/settings":
            SETTINGS_FILE.write_text(json.dumps(data.get("settings", {}), indent=1))
            profile = job_agent.PROFILE
            profile["claimable_skills"] = data.get("claimable_skills", profile["claimable_skills"])
            profile["never_claim_skills"] = data.get("never_claim_skills", profile["never_claim_skills"])
            (job_agent.HERE / "profile.json").write_text(json.dumps(profile, indent=1))
            job_agent.reload_profile()
            self._send({"ok": True})
        elif self.path == "/api/applications":
            req_id = data.get("req_id", "")
            if req_id and job_agent.already_applied(req_id):
                self._send({"error": f"Duplicate blocked: req {req_id} is already tracked."})
                return
            from datetime import date
            job_agent._ensure_tracker()
            with job_agent.TRACKER.open("a", newline="") as f:
                csv.DictWriter(f, fieldnames=job_agent.TRACKER_FIELDS).writerow(
                    {"company": data.get("company", ""), "role": data.get("role", ""),
                     "req_id": req_id, "status": data.get("status", "submitted"),
                     "date": date.today().isoformat(), "notes": ""})
            self._send({"ok": True})
        else:
            self._send({"error": "not found"}, 404)

    def log_message(self, *a):  # keep the console quiet
        pass


if __name__ == "__main__":
    print("Internship Job Agent GUI → http://127.0.0.1:8765  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
