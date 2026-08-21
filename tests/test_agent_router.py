"""Tests for tools/agent_router.py — engagement -> specialist deployment plan."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent_router import (
    ENGAGEMENTS,
    ALIASES,
    META,
    resolve_key,
    plan_for,
    plan_agents,
    _have_agents,
)

ROUTER = Path(__file__).resolve().parents[1] / "tools" / "agent_router.py"


def test_every_routed_agent_has_a_file():
    """The whole point: every specialist the router names must resolve to a
    real .omp/agents/<Name>.md, or a spawn will fail at runtime."""
    have = _have_agents()
    missing = []
    for key in ENGAGEMENTS:
        for a in plan_agents(key):
            if a not in have:
                missing.append((key, a))
    assert not missing, f"routed agents with no file: {missing}"


def test_meta_appended_to_every_plan():
    for key in ENGAGEMENTS:
        phases = [g["phase"] for g in plan_for(key)["groups"]]
        assert phases[-2:] == ["VALIDATE", "CHAIN"], key


def test_aliases_resolve():
    assert resolve_key("ai") == "llm"
    assert resolve_key("aws") == "cloud-aws"
    assert resolve_key("k8s") == "kubernetes"
    assert resolve_key("apk") == "android"
    assert resolve_key("nonsense-xyz") is None


def test_canonical_keys_resolve_to_themselves():
    for key in ENGAGEMENTS:
        assert resolve_key(key) == key


def test_web_engagement_has_the_big_hunt_group():
    plan = plan_for("web")
    hunt = next(g for g in plan["groups"] if g["phase"] == "HUNT")
    assert "XSSAgent" in hunt["parallel"]
    assert "SSTIAgent" in hunt["parallel"]
    assert len(hunt["parallel"]) >= 20


def test_plan_agents_deduplicates_and_preserves_order():
    agents = plan_agents("android")
    assert agents == list(dict.fromkeys(agents))  # no dupes
    assert agents[0] == "AppReviewAgent"


def test_aliases_all_point_to_real_engagements():
    for alias, target in ALIASES.items():
        assert target in ENGAGEMENTS, f"alias {alias} -> unknown {target}"


def test_cli_validate_passes():
    result = subprocess.run(
        [sys.executable, str(ROUTER), "--validate"], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_cli_json_plan_is_valid():
    result = subprocess.run(
        [sys.executable, str(ROUTER), "-e", "web", "--json"], capture_output=True, text=True
    )
    assert result.returncode == 0
    plan = json.loads(result.stdout)
    assert plan["engagement"] == "web"
    assert plan["groups"]


def test_cli_unknown_engagement_errors():
    result = subprocess.run(
        [sys.executable, str(ROUTER), "-e", "does-not-exist"], capture_output=True, text=True
    )
    assert result.returncode != 0
