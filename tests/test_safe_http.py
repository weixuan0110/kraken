"""Tests for tools/safe_http.py — the hard, code-level method + scope gate.

Safety-critical: recon-only must never allow anything but GET/HEAD/OPTIONS
with no payload, regardless of what the caller asks for.
"""

import json

import pytest

from safe_http import decide


SCOPE_ENV = {"KRAKEN_SCOPE_DOMAINS": "target.com,*.target.com"}


@pytest.fixture(autouse=True)
def _isolate_audit_log(tmp_path, monkeypatch):
    monkeypatch.setenv("KRAKEN_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    for k, v in SCOPE_ENV.items():
        monkeypatch.setenv(k, v)
    return tmp_path / "audit.jsonl"


class TestFailClosed:
    def test_no_scope_domains_blocks(self, monkeypatch):
        monkeypatch.delenv("KRAKEN_SCOPE_DOMAINS", raising=False)
        code, msg = decide("recon-only", ["https://target.com"])
        assert code == 4
        assert "KRAKEN_SCOPE_DOMAINS" in msg

    def test_unknown_mode_blocks(self):
        code, msg = decide("yolo-mode-that-does-not-exist", ["https://target.com"])
        assert code == 4

    def test_missing_url_blocks(self):
        code, msg = decide("recon-only", ["-X", "GET"])
        assert code == 4


class TestReconOnlyMethodGate:
    def test_get_allowed(self):
        code, msg = decide("recon-only", ["https://target.com/x"])
        assert code == 0

    def test_head_allowed(self):
        code, msg = decide("recon-only", ["-X", "HEAD", "https://target.com/x"])
        assert code == 0

    def test_post_via_dash_x_blocked(self):
        code, msg = decide("recon-only", ["-X", "POST", "https://target.com/x"])
        assert code == 2
        assert "POST" in msg

    def test_put_blocked(self):
        code, msg = decide("recon-only", ["-X", "PUT", "https://target.com/x"])
        assert code == 2

    def test_delete_blocked(self):
        code, msg = decide("recon-only", ["--request", "DELETE", "https://target.com/x"])
        assert code == 2

    def test_get_with_data_flag_blocked(self):
        """curl -d silently promotes GET to POST — must be caught even without -X."""
        code, msg = decide("recon-only", ["-d", "a=b", "https://target.com/x"])
        assert code == 2

    def test_data_raw_blocked(self):
        code, msg = decide("recon-only", ["--data-raw", '{"a":1}', "https://target.com/x"])
        assert code == 2

    def test_form_upload_blocked(self):
        code, msg = decide("recon-only", ["-F", "file=@x.txt", "https://target.com/x"])
        assert code == 2

    def test_out_of_scope_blocked(self):
        code, msg = decide("recon-only", ["https://evil.com/x"])
        assert code == 2
        assert "not in scope" in msg


class TestPentestApprovalFlow:
    def test_post_without_approval_blocked(self, monkeypatch):
        monkeypatch.delenv("KRAKEN_APPROVED_UNSAFE", raising=False)
        code, msg = decide("pentest", ["-X", "POST", "https://target.com/x"])
        assert code == 3

    def test_post_with_approval_allowed(self, monkeypatch):
        monkeypatch.setenv("KRAKEN_APPROVED_UNSAFE", "1")
        code, msg = decide("pentest", ["-X", "POST", "https://target.com/x"])
        assert code == 0

    def test_get_allowed_without_approval(self, monkeypatch):
        monkeypatch.delenv("KRAKEN_APPROVED_UNSAFE", raising=False)
        code, msg = decide("pentest", ["https://target.com/x"])
        assert code == 0

    def test_bugbounty_mode_same_rules_as_pentest(self, monkeypatch):
        monkeypatch.delenv("KRAKEN_APPROVED_UNSAFE", raising=False)
        code, msg = decide("bugbounty", ["-X", "PATCH", "https://target.com/x"])
        assert code == 3


class TestAuditTrail:
    def test_blocked_recon_only_is_logged(self, _isolate_audit_log):
        decide("recon-only", ["-X", "POST", "https://target.com/x"])
        lines = _isolate_audit_log.read_text().strip().splitlines()
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["mode"] == "recon-only"
        assert entry["scope_check"] == "blocked"
        assert "POST" in entry["blocked_reason"]

    def test_allowed_request_is_logged_as_pass(self, _isolate_audit_log):
        decide("recon-only", ["https://target.com/x"])
        lines = _isolate_audit_log.read_text().strip().splitlines()
        entry = json.loads(lines[0])
        assert entry["scope_check"] == "pass"
        assert entry["mode"] == "recon-only"
