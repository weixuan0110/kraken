"""Tests for tools/poc_scaffold.py — runnable PoC script generation."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from poc_scaffold import build_script, EXAMPLE_SPEC


def test_example_spec_builds():
    script = build_script(EXAMPLE_SPEC)
    assert script.startswith("#!/usr/bin/env bash")
    assert "VERDICT: PASS" in script


def test_scope_domains_required():
    spec = dict(EXAMPLE_SPEC)
    spec = {**EXAMPLE_SPEC, "scope_domains": []}
    with pytest.raises(ValueError, match="scope_domains"):
        build_script(spec)


def test_empty_steps_rejected():
    spec = {**EXAMPLE_SPEC, "steps": []}
    with pytest.raises(ValueError, match="steps"):
        build_script(spec)


def test_get_step_sends_request():
    script = build_script(EXAMPLE_SPEC)
    assert "curl -sS" in script
    assert "grep -qF -- victim@example.com" in script
    assert "status" in script


def test_unsafe_method_is_commented_out():
    spec = {
        "title": "t",
        "scope_domains": ["target.com"],
        "steps": [{"name": "mutate", "method": "DELETE", "url": "https://target.com/x"}],
    }
    script = build_script(spec)
    # The curl for the DELETE must be commented out, not live.
    assert "# resp=$(curl" in script
    assert "STATE-CHANGING method" in script
    # No live DELETE curl line
    assert "\ncurl -sS -o \"$body_file\" -w '%{http_code}' -X DELETE" not in script


def test_scope_check_precedes_every_request():
    script = build_script(EXAMPLE_SPEC)
    # scope_check appears before the curl for the step
    scope_idx = script.index("scope_check https://api.target.com/api/invoices/4471")
    curl_idx = script.index("status=$(curl")
    assert scope_idx < curl_idx


def test_generated_script_has_valid_bash_syntax(tmp_path):
    out = tmp_path / "poc.sh"
    out.write_text(build_script(EXAMPLE_SPEC), encoding="utf-8")
    result = subprocess.run(["bash", "-n", str(out)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_cli_print_example_is_valid_json():
    tool = Path(__file__).resolve().parents[1] / "tools" / "poc_scaffold.py"
    result = subprocess.run(
        [sys.executable, str(tool), "--print-example"], capture_output=True, text=True
    )
    assert result.returncode == 0
    parsed = json.loads(result.stdout)
    assert "steps" in parsed and "scope_domains" in parsed
