"""Tests for the `kraken` launcher binary (cli/kraken.ts).

Runs the compiled binary at dist/kraken if present, otherwise `bun cli/kraken.ts`.
Skips entirely if neither is available (e.g. CI without bun), since the binary is
a thin launcher over the already-tested Python router.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "dist" / "kraken"
CLI_TS = ROOT / "cli" / "kraken.ts"


def _runner():
    if BIN.exists():
        return [str(BIN)]
    if shutil.which("bun"):
        return ["bun", str(CLI_TS)]
    return None


RUNNER = _runner()
pytestmark = pytest.mark.skipif(RUNNER is None, reason="neither dist/kraken nor bun available")


def run(*args):
    return subprocess.run(RUNNER + list(args), capture_output=True, text=True, cwd=ROOT)


def test_version():
    r = run("version")
    assert r.returncode == 0
    assert r.stdout.strip().startswith("kraken ")


@pytest.mark.parametrize(
    "target,expected",
    [
        ("example.com", "web"),
        ("https://app.example.com/graphql", "api"),
        ("10.0.0.0/24", "network"),
        ("app.apk", "android"),
        ("payload.ipa", "ios"),
        ("s3.amazonaws.com", "cloud-aws"),
    ],
)
def test_classify(target, expected):
    r = run("classify", target)
    assert r.returncode == 0
    assert r.stdout.strip() == expected


def test_plan_json_matches_router():
    r = run("plan", "web", "--json")
    assert r.returncode == 0
    import json

    plan = json.loads(r.stdout)
    assert plan["engagement"] == "web"
    phases = [g["phase"] for g in plan["groups"]]
    assert phases[-2:] == ["VALIDATE", "CHAIN"]
    assert plan["totalAgents"] >= 20


def test_recon_dry_run_sets_mode_and_stays_read_only():
    r = run("recon", "https://app.example.com", "--dry-run")
    assert r.returncode == 0
    out = r.stdout
    # mode + scope wired into the launch environment
    assert "KRAKEN_MODE=recon-only" in out
    assert "KRAKEN_SCOPE_DOMAINS=app.example.com" in out
    # recon-only downgrades to the passive plan, not the web hunt plan
    assert "ReconAgent" in out
    assert "XSSAgent" not in out
    # read-only guarantee is present
    assert "GET/HEAD/OPTIONS" in out


def test_kickoff_has_no_blanket_authorization_bypass():
    """Kraken must NEVER carry PiRanha's 'pre-authorized, don't pause to ask'
    kickoff. Every mode's kickoff must instead require confirming authorization."""
    for args in (
        ["recon", "https://app.example.com", "--dry-run"],
        ["pentest", "https://app.example.com", "--dry-run"],
        ["swarm", "https://app.example.com", "web", "--dry-run"],
    ):
        out = run(*args).stdout.lower()
        assert "pre-authorized" not in out
        assert "without friction" not in out
        assert "do not pause to ask" not in out
        # positive: the kickoff points at the authorization rule
        assert "authoriz" in out


def test_swarm_dry_run_uses_forced_type_and_cap():
    r = run("swarm", "https://api.example.com", "api", "--dry-run", "--max-parallel", "8")
    assert r.returncode == 0
    assert "classified as api" in r.stdout
    assert "/swarm https://api.example.com api" in r.stdout


def test_unknown_command_errors():
    r = run("frobnicate")
    assert r.returncode != 0
