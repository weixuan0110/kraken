#!/usr/bin/env python3
"""
agent_router.py — deterministic engagement -> specialist deployment plan.

Ported from PiRanha's agent-router.ts. The kraken-orchestrator agent calls
this to learn WHICH specialist subagents to fan out, in WHAT parallel groups,
for a given engagement type. Agents inside a group run in PARALLEL (omp `task`
fan-out); groups run SEQUENTIALLY — a later group depends on what an earlier
one learned. ValidatorAgent then ExploitChainAgent (META) are appended to
every plan.

This is the "PiRanha structure" (routing table) feeding the "strix style"
(recursive parallel subagent spawning) that the orchestrator implements.

Usage:
    python3 tools/agent_router.py --list
    python3 tools/agent_router.py --engagement web
    python3 tools/agent_router.py --engagement aws --json
    python3 tools/agent_router.py --validate            # all agents resolve to files
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parent.parent / ".omp" / "agents"

# ValidatorAgent then ExploitChainAgent close out every engagement.
META = [
    {"phase": "VALIDATE", "parallel": ["ValidatorAgent"],
     "note": "reproduce, kill false positives, de-dup by root cause, score CVSS 3.1/4.0"},
    {"phase": "CHAIN", "parallel": ["ExploitChainAgent"],
     "note": "correlate validated findings into ATT&CK kill chains; elevate combined CVSS"},
]

ALIASES = {
    "ai": "llm", "chatbot": "llm", "rag": "llm",
    "apk": "android",
    "ipa": "ios",
    "native": "binary", "binexp": "binary",
    "iot": "firmware", "embedded": "firmware",
    "desktop": "thick-client", "electron": "thick-client", "dotnet": "thick-client", "java": "thick-client",
    "aws": "cloud-aws", "azure": "cloud-azure", "gcp": "cloud-gcp",
    "k8s": "kubernetes", "container": "kubernetes",
    "internal": "network", "ad": "network", "active-directory": "network",
}

ENGAGEMENTS: dict[str, dict] = {
    "web": {
        "description": "Web application (HTTP/HTTPS URL)",
        "skills": ["web2-vuln-classes", "web2-recon", "bug-bounty"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent"], "note": "produce app profile before any payload fires"},
            {"phase": "AUTH", "parallel": ["AuthAgent", "OAuthAgent"], "note": "establish auth model first — IDOR/BFLA depend on it"},
            {"phase": "HUNT", "parallel": [
                "XSSAgent", "SQLiAgent", "NoSQLiAgent", "SSRFAgent", "IDORAgent", "CORSAgent",
                "FileUploadAgent", "XXEAgent", "RCEAgent", "SSTIAgent", "CommandInjectionAgent",
                "DeserializationAgent", "PathTraversalAgent", "OpenRedirectAgent", "CRLFAgent",
                "SecretsExposureAgent", "BusinessLogicAgent", "CSRFAgent", "CachePoisoningAgent",
                "HTTPSmugglingAgent", "RaceConditionAgent", "PrototypePollutionAgent",
                "GraphQLAgent", "WebSocketAgent",
            ], "note": "hypothesis-driven parallel hunters (orchestrator caps concurrency, see --max-parallel)"},
        ],
    },
    "api": {
        "description": "REST / GraphQL / gRPC / WebSocket API",
        "skills": ["web2-vuln-classes", "graphql-audit"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent"]},
            {"phase": "AUTH", "parallel": ["AuthAgent", "OAuthAgent"]},
            {"phase": "HUNT", "parallel": [
                "APIAgent", "GraphQLAgent", "WebSocketAgent", "IDORAgent", "SQLiAgent", "NoSQLiAgent",
                "RCEAgent", "CommandInjectionAgent", "DeserializationAgent", "SSRFAgent", "CRLFAgent",
                "RaceConditionAgent", "BusinessLogicAgent",
            ]},
        ],
    },
    "llm": {
        "description": "AI/LLM application (chatbot, RAG, copilot, agent)",
        "skills": ["web2-vuln-classes", "bug-bounty"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent"], "note": "detect chat/RAG vs tool-using agent surface"},
            {"phase": "AUTH", "parallel": ["AuthAgent"]},
            {"phase": "HUNT", "parallel": [
                "LLMSecurityAgent", "AIAgentExploitationAgent", "LLMAgent", "IDORAgent", "SSRFAgent",
                "XSSAgent", "APIAgent", "FileUploadAgent",
            ], "note": "LLMSecurity owns OWASP-LLM text/RAG; AIAgentExploitation owns tool-calling/MCP action surface"},
        ],
    },
    "android": {
        "description": "Android APK / mobile app",
        "skills": ["mobile-pentest"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent"]},
            {"phase": "PLATFORM", "parallel": ["AndroidAgent"], "note": "decompile, components, storage, pinning bypass"},
            {"phase": "BACKEND", "parallel": ["APIAgent", "AuthAgent", "OAuthAgent", "IDORAgent", "SSRFAgent", "SecretsExposureAgent"], "note": "the app's server-side is where most bounties land"},
            {"phase": "NATIVE", "parallel": ["ReverseEngineeringAgent"], "note": "only if native .so / packed logic present"},
        ],
    },
    "ios": {
        "description": "iOS IPA / mobile app",
        "skills": ["mobile-pentest"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent"]},
            {"phase": "PLATFORM", "parallel": ["iOSAgent"], "note": "Mach-O, keychain, URL schemes, pinning/jailbreak bypass"},
            {"phase": "BACKEND", "parallel": ["APIAgent", "AuthAgent", "OAuthAgent", "IDORAgent", "SSRFAgent", "SecretsExposureAgent"]},
            {"phase": "NATIVE", "parallel": ["ReverseEngineeringAgent"]},
        ],
    },
    "mobile": {
        "description": "Mobile app, platform unknown (Android + iOS)",
        "skills": ["mobile-pentest"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent"]},
            {"phase": "PLATFORM", "parallel": ["AndroidAgent", "iOSAgent"]},
            {"phase": "BACKEND", "parallel": ["APIAgent", "AuthAgent", "OAuthAgent", "IDORAgent", "SSRFAgent", "SecretsExposureAgent"]},
            {"phase": "NATIVE", "parallel": ["ReverseEngineeringAgent"]},
        ],
    },
    "binary": {
        "description": "Native binary / executable target",
        "skills": ["client-reverse"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["ReverseEngineeringAgent"], "note": "static + dynamic understanding before fuzzing"},
            {"phase": "DISCOVER", "parallel": ["MemoryCorruptionAgent"], "note": "fuzz, sanitize, triage to a controllable primitive"},
            {"phase": "WEAPONIZE", "parallel": ["ExploitDevAgent"], "note": "build the working exploit under mitigations"},
        ],
    },
    "firmware": {
        "description": "Firmware / embedded / IoT image or device",
        "skills": ["client-reverse"],
        "groups": [
            {"phase": "EXTRACT", "parallel": ["FirmwareAgent"], "note": "acquire, unpack, analyze filesystem + config"},
            {"phase": "UNDERSTAND", "parallel": ["ReverseEngineeringAgent", "SecretsExposureAgent"]},
            {"phase": "DISCOVER", "parallel": ["MemoryCorruptionAgent", "NetworkServiceAgent"], "note": "native bugs + emulated network services"},
            {"phase": "WEAPONIZE", "parallel": ["ExploitDevAgent"]},
        ],
    },
    "thick-client": {
        "description": "Desktop / Electron / .NET / Java thick client",
        "skills": ["client-reverse"],
        "groups": [
            {"phase": "UNDERSTAND", "parallel": ["AppReviewAgent", "DesktopAppAgent", "ReverseEngineeringAgent"]},
            {"phase": "HUNT", "parallel": ["AuthAgent", "APIAgent", "SQLiAgent", "RCEAgent", "DeserializationAgent", "CommandInjectionAgent"]},
        ],
    },
    "cloud": {
        "description": "Cloud environment, provider unknown (use cloud-aws|cloud-azure|cloud-gcp|kubernetes for provider-deep)",
        "skills": ["security-arsenal"],
        "groups": [
            {"phase": "RECON", "parallel": ["ReconAgent"]},
            {"phase": "PIVOT", "parallel": ["CloudExploitationAgent"], "note": "turn foothold into a cloud session, detect provider"},
            {"phase": "EXPOSURE", "parallel": ["SecretsExposureAgent", "SupplyChainAgent"]},
        ],
    },
    "cloud-aws": {
        "description": "AWS account / AWS-hosted target",
        "skills": ["security-arsenal"],
        "groups": [
            {"phase": "RECON", "parallel": ["ReconAgent"]},
            {"phase": "PIVOT", "parallel": ["CloudExploitationAgent"], "note": "entry: SSRF->IMDS / leaked key -> AWS session"},
            {"phase": "PROVIDER", "parallel": ["AWSAgent"], "note": "IAM priv-esc, S3/Lambda/Cognito/Secrets"},
            {"phase": "CLUSTER", "parallel": ["KubernetesAgent"], "note": "only if EKS present"},
            {"phase": "EXPOSURE", "parallel": ["SecretsExposureAgent", "SupplyChainAgent"]},
        ],
    },
    "cloud-azure": {
        "description": "Azure subscription / Entra ID tenant",
        "skills": ["security-arsenal"],
        "groups": [
            {"phase": "RECON", "parallel": ["ReconAgent"]},
            {"phase": "PIVOT", "parallel": ["CloudExploitationAgent"], "note": "entry: managed-identity IMDS / leaked cred -> Azure session"},
            {"phase": "PROVIDER", "parallel": ["AzureAgent"], "note": "Entra ID, managed identities, Key Vault, Storage, Automation"},
            {"phase": "CLUSTER", "parallel": ["KubernetesAgent"], "note": "only if AKS present"},
            {"phase": "EXPOSURE", "parallel": ["SecretsExposureAgent", "SupplyChainAgent"]},
        ],
    },
    "cloud-gcp": {
        "description": "GCP project / organization",
        "skills": ["security-arsenal"],
        "groups": [
            {"phase": "RECON", "parallel": ["ReconAgent"]},
            {"phase": "PIVOT", "parallel": ["CloudExploitationAgent"], "note": "entry: metadata SA token / leaked key -> GCP session"},
            {"phase": "PROVIDER", "parallel": ["GCPAgent"], "note": "SA impersonation, IAM priv-esc, GCS, Functions/Run"},
            {"phase": "CLUSTER", "parallel": ["KubernetesAgent"], "note": "only if GKE present"},
            {"phase": "EXPOSURE", "parallel": ["SecretsExposureAgent", "SupplyChainAgent"]},
        ],
    },
    "kubernetes": {
        "description": "Kubernetes cluster / container platform",
        "skills": ["security-arsenal"],
        "groups": [
            {"phase": "PIVOT", "parallel": ["CloudExploitationAgent"], "note": "entry: exposed control plane / SSRF / pod foothold"},
            {"phase": "CLUSTER", "parallel": ["KubernetesAgent"], "note": "RBAC priv-esc, node escape, service-account abuse"},
            {"phase": "EXPOSURE", "parallel": ["SecretsExposureAgent"]},
        ],
    },
    "network": {
        "description": "Internal network / Active Directory / on-prem",
        "skills": ["security-arsenal"],
        "groups": [
            {"phase": "RECON", "parallel": ["ReconAgent"]},
            {"phase": "SERVICES", "parallel": ["NetworkServiceAgent"], "note": "enumerate + exploit exposed services, weak/default creds"},
            {"phase": "DIRECTORY", "parallel": ["ActiveDirectoryAgent"], "note": "Kerberos, ADCS, delegation, NTLM relay, BloodHound paths"},
            {"phase": "HOST", "parallel": ["WindowsAgent"], "note": "single-host Windows privilege escalation"},
            {"phase": "MOVE", "parallel": ["LateralMovementAgent"], "note": "PtH/PtT, pivoting, credential harvesting"},
            {"phase": "WEAPONIZE", "parallel": ["ExploitDevAgent"], "note": "only for service CVEs needing a custom exploit"},
        ],
    },
    "recon": {
        "description": "Recon / attack-surface mapping only",
        "skills": ["web2-recon"],
        "groups": [
            {"phase": "DISCOVER", "parallel": ["ReconAgent", "SubdomainTakeoverAgent"]},
            {"phase": "EXPOSURE", "parallel": ["SecretsExposureAgent"]},
        ],
    },
}


def resolve_key(k: str) -> str | None:
    k = k.lower().strip()
    if k in ENGAGEMENTS:
        return k
    return ALIASES.get(k)


def plan_for(key: str) -> dict:
    eng = ENGAGEMENTS[key]
    return {
        "engagement": key,
        "description": eng["description"],
        "skills": eng["skills"],
        "groups": eng["groups"] + META,
    }


def plan_agents(key: str) -> list[str]:
    seen: list[str] = []
    for g in plan_for(key)["groups"]:
        for a in g["parallel"]:
            if a not in seen:
                seen.append(a)
    return seen


def _have_agents() -> set[str]:
    return {p.stem for p in AGENTS_DIR.glob("*.md")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Resolve engagement -> specialist deployment plan.")
    parser.add_argument("--engagement", "-e", help="Engagement type or alias (see --list)")
    parser.add_argument("--list", action="store_true", help="List engagement types")
    parser.add_argument("--validate", action="store_true", help="Check every routed agent resolves to a file")
    parser.add_argument("--json", action="store_true", help="Machine-readable output")
    args = parser.parse_args(argv)

    if args.list:
        rows = {k: ENGAGEMENTS[k]["description"] for k in ENGAGEMENTS}
        if args.json:
            print(json.dumps({"engagements": rows, "aliases": ALIASES}, indent=2))
        else:
            print("Engagement types:")
            for k, d in rows.items():
                print(f"  {k:<14} {d}")
            print("\nAliases:")
            for a, k in ALIASES.items():
                print(f"  {a:<16} -> {k}")
        return 0

    if args.validate:
        have = _have_agents()
        missing = []
        for key in ENGAGEMENTS:
            for a in plan_agents(key):
                if a not in have:
                    missing.append({"engagement": key, "agent": a})
        total = len({a for key in ENGAGEMENTS for a in plan_agents(key)})
        if missing:
            print(f"[FAIL] {len(missing)} routed agents have no file in {AGENTS_DIR}:", file=sys.stderr)
            for m in missing:
                print(f"  {m['engagement']:<14} -> {m['agent']}", file=sys.stderr)
            return 1
        print(f"[OK] all routed agents resolve. {len(ENGAGEMENTS)} engagements, {total} distinct specialists.")
        return 0

    if not args.engagement:
        parser.error("give --engagement, or use --list / --validate")

    key = resolve_key(args.engagement)
    if not key:
        parser.error(f'unknown engagement "{args.engagement}". Run --list.')

    plan = plan_for(key)
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(f"Engagement: {key} — {plan['description']}")
        print(f"Auto-load skills: {', '.join(plan['skills'])}")
        print("Deployment plan (groups run in order; agents within a group run in parallel):\n")
        for i, g in enumerate(plan["groups"], 1):
            note = f"  — {g['note']}" if g.get("note") else ""
            print(f"  Group {i} [{g['phase']}] ({len(g['parallel'])} parallel){note}")
            for a in g["parallel"]:
                print(f"      • {a}")
        print(f"\nTotal specialists: {len(plan_agents(key))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
