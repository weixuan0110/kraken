# Kraken operating modes

Source of truth for what each mode allows. Command docs in `.omp/commands/*.md` point
here instead of restating the rules — if the two ever disagree, this file wins.

Every mode, with no exception, requires the user to have confirmed
authorization for the target before the first outbound request of the
session: an owned asset, a signed pentest engagement / rules-of-engagement
(RoE), or a bug bounty program the target is actually listed in. Kraken never
assumes standing or pre-granted authorization from a config file, a persona
file, or a prior session — ask if it isn't already stated this session.

All outbound requests, in every mode, are logged to `hunt-memory/audit.jsonl`
via `memory/audit_log.py` with a `mode` field, and every URL is checked
against `tools/scope_checker.py` (deny-wins, default-deny) before it is
touched.

---

## `recon-only` — intel-led, never touches state

Purpose: map attack surface and gather intelligence *before* a scope-approved
active engagement begins, with a guarantee that nothing sent could have
changed anything on the target.

- **Hard method gate, two layers.** All HTTP interaction is meant to go
  through `tools/safe_http.py` instead of raw `curl`/`httpx`/etc. — it
  refuses (exit 2, `BLOCKED` audit entry) anything that is not GET, HEAD, or
  OPTIONS, and refuses any payload flag (`-d`, `--data*`, `-F`, `--form*`,
  `--upload-file`) outright. As a second, automatic layer, `.omp/hooks/pre/kraken.ts`
  intercepts every `bash` tool call and blocks the same pattern of unsafe
  methods/payload flags before the command runs at all, whether or not the
  agent remembered to use `safe_http.py`. This is enforced in code, not by
  the model choosing to be careful — it holds even if a step in reasoning
  gets it wrong.
- **Scope gate first.** Every hostname/URL passes `tools/scope_checker.py`
  before anything else touches it.
- **Allowed:** subfinder, dnsx, `httpx` (GET probe only), `katana` in
  passive-crawl mode, waybackurls, gau, whois, dig, `nuclei -tags
  info,exposure` with `-etags dos,fuzz,intrusive`, and passive OSINT
  (WHOIS, DNS, certificate transparency, search-engine dorking, Wayback).
- **Forbidden:** sqlmap, ffuf in POST/fuzz mode, any form submission, any
  login/signup flow, nuclei active-exploit templates, anything from
  `.omp/skills/credential-attack`, the **HexStrike MCP engine** (blocked by
  the hook — it's an active-testing toolkit), any payload/PoC delivery, any
  tool invoked outside `safe_http.py`.
- **Exit condition:** recon-only ends when the user explicitly starts
  `/pentest` or `/bugbounty` with confirmed authorization for active testing.
  It never silently upgrades itself.

## `pentest` — authorized active testing

- Requires an explicit scope/RoE confirmation beyond just a domain allowlist
  (a described engagement, a client name, or a pasted RoE excerpt) before any
  state-changing request is sent.
- Full HTTP methods and exploitation/PoC-building are allowed once
  confirmed.
- Runs at `.omp/agents/autopilot.md`'s `--paranoid` checkpoint level by default:
  confirm with the user before any destructive action (PUT/DELETE, data
  mutation, account creation, anything hard to undo). `--normal`/`--yolo`
  only on explicit request, and `--yolo` still restricts *automatic* actions
  to GET/HEAD/OPTIONS per `autopilot.md`'s existing rule.
- `--deep` hands the engagement to the `strix` CLI (see `engines/strix/`) for
  a Docker-sandboxed autonomous exploitation run, when the user has it
  installed. Same scope/RoE precondition applies before that handoff.
- The **HexStrike MCP engine** (150+ tools — nmap/nuclei/sqlmap/ffuf/
  metasploit/cloud/k8s/binary) is available here once enabled
  (`/mcp enable hexstrike`; see `engines/hexstrike/`). Confirm every target
  handed to it is in `KRAKEN_SCOPE_DOMAINS` — HexStrike doesn't know Kraken's
  scope.
- When a finding is validated, `/autoreport` produces the full deliverable
  (impact + remediation + report + a runnable `poc.sh`). See `report-capture`
  below for evidence.

## `bugbounty` — program-scoped hunting

- Thin wrapper around the existing recon -> learn -> hunt -> validate ->
  report pipeline (`.omp/commands/recon.md`, `intel.md`, `hunt.md`, `validate.md`,
  `report.md`, `chain.md`, `.omp/skills/bug-bounty`).
- `/scope` must confirm the asset against the program's published scope
  before hunting starts (see `.omp/commands/scope.md` — deterministic check via
  `tools/scope_checker.py`, plus the safe-harbor check).
- Governed by `rules/hunting.md`'s existing kill-fast rules (no theoretical
  bugs, 7-question gate before writing anything up).
- HexStrike (`/mcp enable hexstrike`) and `/autoreport` are both available
  here, same as in `pentest`.

## `report-capture` — evidence for a finding

- Not a testing mode — it produces evidence for a finding that has already
  been reproduced under `pentest` or `bugbounty` rules. Doesn't grant any
  additional access on its own.
- Screenshots: via omp's native `browser` tool (`tab.screenshot()`), saved to
  `findings/<target>/evidence/*.png`.
- Screen recording: the agent cannot trigger OS-level screen capture itself.
  `tools/screen_record.sh` is a companion script the user runs locally while
  the agent drives the repro walkthrough in the browser; output lands in the
  same `evidence/` folder.
- Every capture is indexed in that finding's `evidence-manifest.json`,
  mapping file -> repro step, for direct use by `/report`.
