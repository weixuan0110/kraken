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


def test_kickoff_is_just_the_slash_command():
    """The kickoff is the slash command only — omp parses trailing prose as
    command args, and the mode behavior + operator-directed scope load from
    .omp/ (RULES.md/AGENTS.md/command template)."""
    cases = {
        ("recon", "https://app.example.com"): "/recon-only https://app.example.com",
        ("pentest", "https://app.example.com"): "/pentest https://app.example.com",
    }
    for args, expected in cases.items():
        out = run(*args, "--dry-run").stdout
        assert expected in out
        # no leftover PiRanha-style bypass prose injected by the launcher
        low = out.lower()
        assert "without friction" not in low
        assert "execute without" not in low


def test_swarm_dry_run_uses_forced_type_and_cap():
    r = run("swarm", "https://api.example.com", "api", "--dry-run", "--max-parallel", "8")
    assert r.returncode == 0
    assert "classified as api" in r.stdout
    assert "/swarm https://api.example.com api" in r.stdout


def test_unknown_command_errors():
    r = run("frobnicate")
    assert r.returncode != 0
