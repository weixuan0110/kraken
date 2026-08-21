#!/usr/bin/env python3
"""
safe_http.py — hard, code-level HTTP method + scope gate for Kraken.

This is the enforcement point behind rules/modes.md. It does not rely on the
model choosing to be careful: every outbound HTTP call Kraken makes in
`recon-only` mode is expected to go through this wrapper instead of raw
curl/httpx, and the wrapper itself refuses anything that is not GET/HEAD/
OPTIONS or that carries a payload flag, before a byte reaches the network.

Usage:
    # Ask "would this be allowed?" without sending anything:
    python3 tools/safe_http.py check <curl-args...>

    # Run it for real if (and only if) it's allowed:
    python3 tools/safe_http.py exec <curl-args...>

Environment:
    KRAKEN_MODE            recon-only | bugbounty | pentest   (required, no default —
                            fail-closed if unset, since that means no mode command
                            has actually run yet)
    KRAKEN_SCOPE_DOMAINS    comma-separated allowlist patterns, e.g. "*.target.com,target.com"
    KRAKEN_SCOPE_EXCLUDE    comma-separated excluded patterns (optional)
    KRAKEN_APPROVED_UNSAFE  "1" — the user has explicitly confirmed a non-GET/HEAD/OPTIONS
                            request this turn. Only consulted in pentest/bugbounty mode;
                            recon-only ignores it entirely (nothing unsafe is ever allowed).
    KRAKEN_AUDIT_LOG        path to the audit log (default: hunt-memory/audit.jsonl)
    KRAKEN_SESSION_ID       optional session id tag for audit entries

Exit codes:
    0  allowed (and, for `exec`, the wrapped command's own exit code is propagated)
    2  blocked — scope failure or unsafe method in recon-only mode
    3  blocked — unsafe method in pentest/bugbounty mode without KRAKEN_APPROVED_UNSAFE=1
    4  misconfigured — KRAKEN_MODE or KRAKEN_SCOPE_DOMAINS not set
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from memory.audit_log import AuditLog  # noqa: E402
from tools.scope_checker import ScopeChecker  # noqa: E402

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# curl/httpx-style flags that indicate a request body / mutation, independent
# of whatever -X says (curl silently switches to POST just from seeing -d).
PAYLOAD_FLAGS = {
    "-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--data-ascii",
    "-F", "--form", "--form-string",
    "-T", "--upload-file",
    "--json",
}
METHOD_FLAGS = {"-X", "--request"}


def _split_patterns(value: str | None) -> list[str]:
    if not value:
        return []
    return [p.strip() for p in value.split(",") if p.strip()]


def _parse_curl_args(args: list[str]) -> tuple[str, str | None, list[str]]:
    """Best-effort extraction of (method, url, payload_flags_seen) from curl-style args."""
    method = "GET"
    url = None
    payload_flags: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in METHOD_FLAGS and i + 1 < len(args):
            method = args[i + 1].upper()
            i += 2
            continue
        if a.startswith("--request="):
            method = a.split("=", 1)[1].upper()
            i += 1
            continue
        if a in PAYLOAD_FLAGS:
            payload_flags.append(a)
            # most of these take a value arg right after; skip it too if present
            if i + 1 < len(args):
                i += 2
            else:
                i += 1
            continue
        if any(a.startswith(f + "=") for f in PAYLOAD_FLAGS):
            payload_flags.append(a.split("=", 1)[0])
            i += 1
            continue
        if not a.startswith("-") and url is None:
            url = a
            i += 1
            continue
        i += 1

    if payload_flags and method == "GET":
        # curl itself would have promoted this to POST; mirror that so the
        # method check below sees the truth, not the caller's optimistic -X.
        method = "POST"

    return method, url, payload_flags


def _audit(mode: str, url: str, method: str, scope_check: str, blocked_reason: str | None = None) -> None:
    log_path = os.environ.get("KRAKEN_AUDIT_LOG", "hunt-memory/audit.jsonl")
    session_id = os.environ.get("KRAKEN_SESSION_ID")
    try:
        AuditLog(log_path).log_request(
            url=url or "(no url parsed)",
            method=method,
            scope_check=scope_check,
            session_id=session_id,
            mode=mode,
            blocked_reason=blocked_reason,
        )
    except Exception as exc:  # audit logging must never crash the gate itself
        print(f"warning: could not write audit log entry: {exc}", file=sys.stderr)


def decide(mode: str, args: list[str]) -> tuple[int, str]:
    """Return (exit_code, message). exit_code 0 == allowed."""
    domains = _split_patterns(os.environ.get("KRAKEN_SCOPE_DOMAINS"))
    excluded = _split_patterns(os.environ.get("KRAKEN_SCOPE_EXCLUDE"))

    method, url, payload_flags = _parse_curl_args(args)

    if not domains:
        _audit(mode, url or "", method, "blocked", "KRAKEN_SCOPE_DOMAINS not set")
        return 4, "BLOCKED: KRAKEN_SCOPE_DOMAINS is not set — nothing is in scope by default. Run /scope first."

    if not url:
        return 4, "BLOCKED: could not find a URL in the given arguments."

    checker = ScopeChecker(domains, excluded)
    if not checker.is_in_scope(url):
        _audit(mode, url, method, "fail")
        return 2, f"BLOCKED: {url} is not in scope (domains={domains}, excluded={excluded})."

    if mode == "recon-only":
        if payload_flags:
            _audit(mode, url, method, "blocked", f"payload flags in recon-only: {payload_flags}")
            return 2, f"BLOCKED (recon-only): payload flags are never allowed here: {payload_flags}"
        if method not in SAFE_METHODS:
            _audit(mode, url, method, "blocked", f"unsafe method in recon-only: {method}")
            return 2, f"BLOCKED (recon-only): method {method} is not GET/HEAD/OPTIONS."
        _audit(mode, url, method, "pass")
        return 0, f"ALLOWED (recon-only): {method} {url}"

    if mode in ("pentest", "bugbounty"):
        if method not in SAFE_METHODS or payload_flags:
            if os.environ.get("KRAKEN_APPROVED_UNSAFE") != "1":
                _audit(mode, url, method, "blocked", "unsafe method without KRAKEN_APPROVED_UNSAFE=1")
                return 3, (
                    f"BLOCKED ({mode}): {method} {url} is a state-changing request and hasn't been "
                    "confirmed by the user this turn. Confirm with the user, then set "
                    "KRAKEN_APPROVED_UNSAFE=1 for this call."
                )
        _audit(mode, url, method, "pass")
        return 0, f"ALLOWED ({mode}): {method} {url}"

    _audit(mode or "(unset)", url, method, "blocked", f"unknown KRAKEN_MODE: {mode!r}")
    return 4, f"BLOCKED: unknown or unset KRAKEN_MODE ({mode!r}). Run /mode first."


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("check", "exec"):
        print(__doc__)
        return 4

    action = argv[0]
    curl_args = argv[1:]
    mode = os.environ.get("KRAKEN_MODE", "")

    code, message = decide(mode, curl_args)
    print(message, file=sys.stderr if code != 0 else sys.stdout)

    if code != 0 or action == "check":
        return code

    cmd = ["curl", *curl_args]
    try:
        result = subprocess.run(cmd)
        return result.returncode
    except FileNotFoundError:
        print("error: curl not found on PATH", file=sys.stderr)
        return 127


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
