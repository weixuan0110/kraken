---
description: After a finding is validated, auto-generate the full deliverable — impact, remediation, PoC narrative, CVSS, and a single runnable poc.sh test script — into the finding folder. Usage: /autoreport <target> <finding-slug>
---

# /autoreport

One command to turn a validated finding into a complete, client-ready
deliverable. This is the "produce everything after the bug is confirmed"
step: impact, remediation, proof of concept, and **one runnable script that
tests the PoC** and prints PASS/FAIL.

## Pre-condition

The finding must already be **validated** (`/validate` passed — 7-Question
Gate + 4 gates) and reproduced. `/autoreport` writes up a confirmed bug; it
does not decide whether the bug is real. If validation hasn't run, run
`/validate` first.

## Usage

```
/autoreport target.com idor-invoice-download
```

## What it produces

Everything lands in `findings/<target>/<finding-slug>/`:

```
findings/<target>/<finding-slug>/
├── report.md              # platform format (H1/Bugcrowd/Intigriti/Immunefi)
├── impact.md              # who/what/how-many/$-value — concrete, no "could"
├── remediation.md         # specific fix (code-level where possible) + refs
├── poc/
│   ├── finding.json       # machine spec of the repro (methods, URLs, expectations)
│   └── poc.sh             # ONE runnable script — replays the bug, prints PASS/FAIL
├── evidence/              # screenshots / recording from /report-capture
└── evidence-manifest.json # maps each evidence file to a repro step
```

## Steps

1. **Gather the finding facts.** Pull from the validated finding: bug class,
   exact endpoint(s), method(s), the two test accounts and their IDs, the
   request that triggers the bug, and the response that proves impact. If a
   proxy MCP (`burp` / `caido`) is connected, pull the exact request/response
   from proxy history instead of asking the user to paste them.

2. **Write the report.** Use the `report-writer` agent
   (`.omp/agents/report-writer.md`) and `rules/reporting.md` — impact-first,
   no theoretical language, CVSS 4.0 with a justified vector string. Split
   the standalone `impact.md` and `remediation.md` out of the report body so
   each can be read on its own:
   - **impact.md** — exact attacker capability, affected user count / data
     type, business/$ consequence, and whether it's automatable.
   - **remediation.md** — the specific fix (the missing authorization check,
     the parameterized query, the corrected redirect allowlist, …), plus 1-2
     references (OWASP / CWE) and a one-line "how to verify the fix" note.

3. **Build the PoC spec.** Write `poc/finding.json` describing the exact
   reproduction as data — see `python3 tools/poc_scaffold.py --print-example`
   for the schema. Every step is a method + URL + success expectation
   (status code and/or a proof string that must appear in the response).
   Credentials go in as **env-var names**, never values.

4. **Generate the runnable PoC script.**
   ```bash
   python3 tools/poc_scaffold.py \
     --spec findings/<target>/<slug>/poc/finding.json \
     --out  findings/<target>/<slug>/poc/poc.sh
   ```
   The generated `poc.sh` is self-contained: it re-checks scope with
   `tools/scope_checker.py` before every request, replays the steps, and
   exits `0` on PASS (bug reproduced) or `1` on FAIL. State-changing steps
   are emitted **commented out** with a warning — a PoC must not silently
   mutate a client's data every time it runs.

5. **Attach evidence.** If `/report-capture` produced screenshots or a
   recording, make sure `evidence-manifest.json` maps each file to the repro
   step it documents, and reference it from `report.md`'s supporting-materials
   section.

6. **Final gate.** Before declaring done, confirm: report has no "could
   potentially" language; CVSS matches actual impact (no over/under-claim);
   `poc.sh` passes `bash -n`; and every URL in `finding.json` is in scope.

## Note on running the PoC

`/autoreport` **writes** `poc.sh`; it does not run it. Running it sends live
traffic and is a deliberate, separate step — and it obeys the current
`KRAKEN_MODE`: in `recon-only` the PoC's own scope gate plus Kraken's method
gate will refuse any non-GET/HEAD/OPTIONS step. Run PoCs under `/pentest` or
`/bugbounty` with authorization confirmed.
