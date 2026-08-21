---
description: Capture screenshot and screen-recording evidence for a finding that has already been reproduced under /pentest or /bugbounty, and index it for /report. Usage: /report-capture <target> <finding-slug>
---

# /report-capture

Evidence capture, not a testing mode. This doesn't grant any additional
access — it documents a repro that already happened under `pentest` or
`bugbounty` rules. Full rules: `rules/modes.md`.

## Usage

```
/report-capture target.com idor-invoice-download
```

## Screenshots — via omp's native `browser` tool

Drive the actual repro steps with the `browser` tool (no MCP setup needed —
see `docs/tools/browser.md` in the omp repo) and capture each one:

1. `browser({ action: "open", name: "repro", url: "https://target.com/..." })`
   to start the walkthrough.
2. Step through the repro one action at a time — navigate, click, submit —
   using `browser({ action: "run", name: "repro", code: "..." })`.
3. At each meaningful step (before state, the request/action that triggers
   the bug, the resulting impact), call
   `tab.screenshot({ fullPage: true })` from within the `run` code, or set
   `browser.screenshotDir` so screenshots persist automatically.
4. Move/rename the saved screenshots into:
   ```
   findings/<target>/<finding-slug>/evidence/NN-short-description.png
   ```
   Numbered so the sequence reads in order.

Screenshots taken this way inherit whatever mode (`pentest`/`bugbounty`) was
active for the repro itself — `/report-capture` does not change
`KRAKEN_MODE` or bypass `tools/safe_http.py` / the `.omp/hooks/pre/kraken.ts`
gate; it just documents actions that already passed them.

## Screen recording — companion script, human-in-the-loop

Neither the `browser` tool nor the agent itself can trigger OS-level video
capture. `tools/screen_record.sh` is a small ffmpeg wrapper the **user**
runs locally while the agent drives the browser walkthrough:

```bash
./tools/screen_record.sh start findings/target.com/idor-invoice-download/evidence/repro.mp4
# ... agent drives the repro in the browser now, via the `browser` tool ...
./tools/screen_record.sh stop
```

This is a manual step by design — say so explicitly rather than implying
the agent captured video itself.

## Evidence manifest

After capture, write (or update)
`findings/<target>/<finding-slug>/evidence-manifest.json`:

```json
{
  "finding": "idor-invoice-download",
  "captured": "2026-08-21T00:00:00Z",
  "items": [
    {"file": "evidence/01-victim-invoice-owner-view.png", "step": "Victim (account A) viewing their own invoice #4471"},
    {"file": "evidence/02-attacker-request.png", "step": "Attacker (account B) requesting /invoices/4471 directly"},
    {"file": "evidence/03-attacker-sees-victim-data.png", "step": "Response: account B receives account A's invoice PDF"},
    {"file": "evidence/repro.mp4", "step": "Full walkthrough, unedited"}
  ]
}
```

`.omp/commands/report.md` reads this manifest directly for the "Supporting
materials" section — keep it up to date rather than leaving evidence
undocumented in the folder.

## Usually you want `/autoreport` instead

`/report-capture` is the evidence step on its own. To produce the whole
deliverable in one go — impact, remediation, report, this evidence, **and** a
runnable `poc.sh` — run `/autoreport <target> <finding-slug>`, which folds
this capture step in.
