---
description: Intel-led reconnaissance that never sends anything but GET/HEAD/OPTIONS and never touches anything out of scope — hard-enforced in code, not just by instruction. Usage: /recon-only <target>
---

# /recon-only

Map a target's attack surface and gather intelligence **before** any active,
scope-approved engagement begins — with a code-level guarantee that nothing
sent could have changed state on the target. Full rules: `rules/modes.md`.

## Usage

```
/recon-only target.com
```

## Step 0 — scope, every time

Before anything else:

```bash
export KRAKEN_MODE=recon-only
export KRAKEN_SCOPE_DOMAINS="target.com,*.target.com"   # from /scope or the user
export KRAKEN_SCOPE_EXCLUDE="staging.target.com"        # if any
export KRAKEN_AUDIT_LOG="hunt-memory/audit.jsonl"
```

If the user hasn't stated what's in scope, ask — do not guess a wildcard.
`recon-only` still requires authorization to look at the target at all; it
only limits what "looking" is allowed to do.

## The hard gate

**All HTTP interaction in this mode goes through `tools/safe_http.py`
instead of raw `curl`/`httpx`/etc.** Do not shell out to curl directly in
this mode — the wrapper is what makes the "never mutates state" guarantee
real instead of aspirational.

```bash
# check without sending anything
python3 tools/safe_http.py check https://target.com/some/path

# send it for real, only if allowed
python3 tools/safe_http.py exec https://target.com/some/path
```

The wrapper rejects (exit 2, logged to `hunt-memory/audit.jsonl` as
`scope_check: blocked`):
- any method other than GET/HEAD/OPTIONS, whether via `-X`/`--request` or
  implied by a payload flag (curl silently turns `-d` into POST — the
  wrapper catches that too),
- any `-d`/`--data*`/`-F`/`--form*`/`-T`/`--upload-file` flag, full stop,
- anything outside `KRAKEN_SCOPE_DOMAINS`.

If a tool other than curl needs to make a request (httpx, katana, nuclei),
configure it for GET-only / passive mode per the allowlist below and still
scope-check the target list through `tools/scope_checker.py` first — the
method gate in `safe_http.py` is specifically for ad hoc curl-style calls;
the passive recon tools below have their own read-only flags.

## Allowed toolset

| Purpose | Tool | Flags to use |
|---|---|---|
| Subdomain enum | subfinder, dnsx | default (passive) |
| Live host probe | httpx | GET probe only, no `-x` custom method |
| Crawl | katana | `-passive` (no active form/JS-driven crawling) |
| Historical URLs | waybackurls, gau | default |
| Template scan | nuclei | `-tags info,exposure -etags dos,fuzz,intrusive` |
| WHOIS/DNS | whois, dig | default |
| OSINT | WHOIS, DNS, cert transparency, dorking, Wayback | default |

## Forbidden in this mode

sqlmap, ffuf in POST/fuzz mode, any form submission, any login/signup flow,
nuclei active-exploit templates, anything from `.omp/skills/credential-attack`,
any payload/PoC delivery, and any HTTP call that bypasses `safe_http.py`.

## Output

Write findings to `recon/<target>/` per the existing recon conventions
(`.omp/commands/recon.md`, `.omp/commands/surface.md`) — subdomains, live hosts,
crawled URLs, fingerprinted tech stack, and a prioritized intel summary
(`/intel` can run on top of this). No vulnerability testing, no PoC, no
findings/ entries — those belong to `/pentest` or `/bugbounty` once scope for
active testing is separately confirmed.

## Exit condition

This mode does not upgrade itself. To move from mapped surface to active
testing, the user runs `/pentest` or `/bugbounty` explicitly, with
authorization for active testing confirmed at that point.
