#!/usr/bin/env python3
"""
poc_scaffold.py — generate a single, self-contained, runnable PoC script for a
validated finding.

This is the "one script to run the test for the PoC" piece of Kraken's
auto-report deliverable. Given a finding spec (JSON), it emits a standalone
`poc.sh` that:

  - re-checks scope with tools/scope_checker.py before sending anything
    (a PoC handed to a client must not fire outside the agreed scope),
  - replays the exact request(s) that demonstrate the bug,
  - evaluates a success condition (string present / status code / two-account
    diff) and prints a clear PASS / FAIL verdict with an exit code,
  - never hard-codes secrets: tokens/cookies are read from env vars the
    script documents at the top.

It does NOT send any traffic itself — it only writes the script. Running the
PoC is a deliberate, separate human/agent step.

Usage:
    python3 tools/poc_scaffold.py --spec finding.json --out findings/<t>/<slug>/poc/poc.sh
    python3 tools/poc_scaffold.py --print-example      # show the spec schema

Spec schema (JSON):
{
  "title": "IDOR in /api/invoices/{id} allows any user to read others' invoices",
  "target": "api.target.com",
  "scope_domains": ["target.com", "*.target.com"],
  "scope_exclude": ["staging.target.com"],
  "bug_class": "idor",
  "auth": {                       // optional; names of env vars, never values
    "attacker_header_env": "KRAKEN_ATTACKER_AUTH",
    "victim_header_env": "KRAKEN_VICTIM_AUTH"
  },
  "steps": [
    {
      "name": "Attacker requests victim's invoice",
      "method": "GET",
      "url": "https://api.target.com/api/invoices/4471",
      "auth_env": "KRAKEN_ATTACKER_AUTH",   // which header to send, optional
      "expect": {
        "status": 200,
        "body_contains": "victim@example.com"   // proof string
      }
    }
  ]
}

Only GET/HEAD/OPTIONS steps are emitted verbatim. A step with a
state-changing method is emitted commented-out with a loud warning, because a
PoC that mutates a client's data on every run is a liability — the operator
must consciously uncomment it.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

EXAMPLE_SPEC = {
    "title": "IDOR in /api/invoices/{id} allows any user to read others' invoices",
    "target": "api.target.com",
    "scope_domains": ["target.com", "*.target.com"],
    "scope_exclude": [],
    "bug_class": "idor",
    "auth": {
        "attacker_header_env": "KRAKEN_ATTACKER_AUTH",
        "victim_header_env": "KRAKEN_VICTIM_AUTH",
    },
    "steps": [
        {
            "name": "Attacker (account B) requests account A's invoice by id",
            "method": "GET",
            "url": "https://api.target.com/api/invoices/4471",
            "auth_env": "KRAKEN_ATTACKER_AUTH",
            "expect": {"status": 200, "body_contains": "victim@example.com"},
        }
    ],
}


def _emit_step(idx: int, step: dict) -> str:
    name = step.get("name", f"step {idx}")
    method = step.get("method", "GET").upper()
    url = step["url"]
    auth_env = step.get("auth_env")
    expect = step.get("expect", {})
    want_status = expect.get("status")
    want_body = expect.get("body_contains")

    header_arg = ""
    if auth_env:
        header_arg = f' -H "Authorization: ${{{auth_env}}}"'

    lines = [
        f'echo "── Step {idx}: {name}"',
        f'echo "   {method} {url}"',
        f"scope_check {shlex.quote(url)}",
    ]

    if method not in SAFE_METHODS:
        lines += [
            "cat <<'WARN'",
            "  !! This step uses a STATE-CHANGING method and is commented out.",
            "  !! Running it will modify data on the target. Uncomment only if the",
            "  !! rules of engagement explicitly allow it, and expect side effects.",
            "WARN",
            f"# resp=$(curl -sS -o \"$body_file\" -w '%{{http_code}}' -X {method}{header_arg} {shlex.quote(url)})",
            'status="(skipped: unsafe method)"',
            "",
        ]
        # Cannot evaluate expectations on a skipped step.
        lines += [
            'echo "   SKIPPED (unsafe method) — not counted toward PASS/FAIL"',
            "echo",
        ]
        return "\n".join(lines) + "\n"

    lines += [
        f"status=$(curl -sS -o \"$body_file\" -w '%{{http_code}}'{header_arg} {shlex.quote(url)})",
    ]

    checks = []
    if want_status is not None:
        checks.append(
            f'if [ "$status" = "{want_status}" ]; then pass "status {want_status}"; '
            f'else fail "expected status {want_status}, got $status"; fi'
        )
    if want_body:
        q = shlex.quote(want_body)
        checks.append(
            f'if grep -qF -- {q} "$body_file"; then pass "response contains proof string"; '
            f'else fail "proof string not found in response"; fi'
        )
    if not checks:
        checks.append('note "no expectation set for this step"')

    lines += checks
    lines.append("echo")
    return "\n".join(lines) + "\n"


def build_script(spec: dict) -> str:
    title = spec.get("title", "Untitled finding")
    domains = spec.get("scope_domains", [])
    exclude = spec.get("scope_exclude", [])
    auth = spec.get("auth", {})
    steps = spec.get("steps", [])

    if not domains:
        raise ValueError("spec.scope_domains is required — a PoC must be scope-gated")
    if not steps:
        raise ValueError("spec.steps is empty — nothing to reproduce")

    domain_args = " ".join(f"--domain {shlex.quote(d)}" for d in domains)
    exclude_args = " ".join(f"--exclude-domain {shlex.quote(x)}" for x in exclude)

    env_docs = []
    for k, v in auth.items():
        env_docs.append(f"#   {v}   ({k})")
    for st in steps:
        e = st.get("auth_env")
        if e and all(e not in a for a in auth.values()):
            env_docs.append(f"#   {e}")
    env_block = "\n".join(dict.fromkeys(env_docs)) or "#   (none — this PoC needs no credentials)"

    step_blocks = "\n".join(_emit_step(i + 1, st) for i, st in enumerate(steps))

    # Locate scope_checker.py relative to the PoC script at runtime.
    return f"""#!/usr/bin/env bash
# PoC — {title}
#
# Generated by Kraken tools/poc_scaffold.py. Self-contained: it re-checks
# scope before every request and prints a PASS/FAIL verdict.
#
# Required environment variables (never hard-coded here — export before running):
{env_block}
#
# Usage:
#   export KRAKEN_SCOPE_CHECKER=/path/to/kraken/tools/scope_checker.py   # optional override
#   bash poc.sh
#
# Exit code: 0 = all checks PASSED (bug reproduced), 1 = at least one FAILED.

set -uo pipefail

PASS_COUNT=0
FAIL_COUNT=0
body_file="$(mktemp)"
trap 'rm -f "$body_file"' EXIT

# Resolve the deterministic scope checker. Override with KRAKEN_SCOPE_CHECKER.
SCOPE_CHECKER="${{KRAKEN_SCOPE_CHECKER:-}}"
if [ -z "$SCOPE_CHECKER" ]; then
  for cand in \\
    "$(dirname "$0")/../../../../tools/scope_checker.py" \\
    "$(dirname "$0")/../../../tools/scope_checker.py" \\
    "$(dirname "$0")/scope_checker.py"; do
    [ -f "$cand" ] && SCOPE_CHECKER="$cand" && break
  done
fi

scope_check() {{
  local url="$1"
  if [ -z "$SCOPE_CHECKER" ] || [ ! -f "$SCOPE_CHECKER" ]; then
    echo "   !! scope_checker.py not found — refusing to send (set KRAKEN_SCOPE_CHECKER)"; exit 2
  fi
  if ! python3 "$SCOPE_CHECKER" "$url" {domain_args} {exclude_args} >/dev/null 2>&1; then
    echo "   !! $url is OUT OF SCOPE — refusing to send"; exit 2
  fi
}}

pass() {{ echo "   PASS: $1"; PASS_COUNT=$((PASS_COUNT+1)); }}
fail() {{ echo "   FAIL: $1"; FAIL_COUNT=$((FAIL_COUNT+1)); }}
note() {{ echo "   note: $1"; }}

echo "=================================================================="
echo "PoC: {title}"
echo "=================================================================="
echo

{step_blocks}
echo "=================================================================="
echo "RESULT: $PASS_COUNT passed, $FAIL_COUNT failed"
if [ "$FAIL_COUNT" -eq 0 ]; then
  echo "VERDICT: PASS — finding reproduced."
  exit 0
else
  echo "VERDICT: FAIL — finding did NOT reproduce as specified."
  exit 1
fi
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a runnable PoC script from a finding spec.")
    parser.add_argument("--spec", help="Path to finding spec JSON")
    parser.add_argument("--out", help="Path to write the poc.sh script")
    parser.add_argument("--print-example", action="store_true", help="Print an example spec and exit")
    args = parser.parse_args(argv)

    if args.print_example:
        print(json.dumps(EXAMPLE_SPEC, indent=2))
        return 0

    if not args.spec:
        parser.error("--spec is required (or use --print-example)")

    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    script = build_script(spec)

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(script, encoding="utf-8")
        out.chmod(0o755)
        print(f"wrote {out}")
    else:
        sys.stdout.write(script)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
