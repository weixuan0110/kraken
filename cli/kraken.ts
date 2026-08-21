#!/usr/bin/env bun
/**
 * kraken — the Kraken launcher binary.
 *
 * A single self-contained CLI (compiled with `bun build --compile`) that
 * classifies a target, resolves the deterministic PiRanha-style deployment
 * plan, wires up Kraken's mode + scope environment, and launches the swarm
 * inside the omp harness — with `.omp/` auto-discovered from the repo.
 *
 * Deterministic surface (classify, plan, agents, engagements, doctor) runs
 * standalone. The mode commands (recon / bugbounty / pentest / swarm / report)
 * set KRAKEN_MODE + scope so the hard method gate (tools/safe_http.py) and the
 * omp tool_call hook (.omp/hooks/pre/kraken.ts) are in force for the session,
 * then hand off to omp.
 *
 * Unlike PiRanha's launcher, Kraken NEVER emits a blanket "pre-authorized,
 * don't pause to ask" kickoff. Authorization is confirmed in-session per
 * .omp/RULES.md; recon-only is read-only, enforced in code, not by trust.
 */

import { existsSync, mkdirSync } from "fs";
import { homedir } from "os";
import { join, dirname, resolve } from "path";

const VERSION = "1.0.0";

const HARNESSES = ["omp", "pi", "claude"] as const;
type HarnessKind = (typeof HARNESSES)[number];

// Kraken operating modes -> the slash command omp should run.
const MODE_COMMAND: Record<string, string> = {
  "recon-only": "/recon-only",
  bugbounty: "/bugbounty",
  pentest: "/pentest",
  swarm: "/swarm",
};

const C = {
  reset: "\x1b[0m", bold: "\x1b[1m", dim: "\x1b[2m",
  cyan: "\x1b[36m", green: "\x1b[32m", red: "\x1b[31m", yellow: "\x1b[33m",
};
function color(c: keyof typeof C, s: string): string {
  return process.stdout.isTTY ? `${C[c]}${s}${C.reset}` : s;
}
function die(msg: string): never {
  console.error(color("red", msg));
  process.exit(1);
}

// ---------------------------------------------------------------------------
// Flag parser (subcommand-aware)
// ---------------------------------------------------------------------------

const BOOLEAN_FLAGS: Record<string, true> = {
  deep: true, "dry-run": true, print: true, json: true,
  help: true, resume: true, passive: true,
};

interface ParsedArgs {
  positionals: string[];
  flags: Record<string, string | boolean>;
}

function parseFlags(args: string[]): ParsedArgs {
  const positionals: string[] = [];
  const flags: Record<string, string | boolean> = {};
  for (let i = 0; i < args.length; i++) {
    const a = args[i]!;
    if (a.startsWith("--")) {
      const body = a.slice(2);
      const eq = body.indexOf("=");
      if (eq >= 0) { flags[body.slice(0, eq)] = body.slice(eq + 1); continue; }
      const next = args[i + 1];
      if (body in BOOLEAN_FLAGS || next === undefined || next.startsWith("--")) {
        flags[body] = true;
      } else { flags[body] = next; i++; }
    } else {
      positionals.push(a);
    }
  }
  return { positionals, flags };
}

const str = (f: Record<string, string | boolean>, k: string) =>
  typeof f[k] === "string" ? (f[k] as string) : undefined;
const bool = (f: Record<string, string | boolean>, k: string) => f[k] === true;

// ---------------------------------------------------------------------------
// Kraken home (repo root) resolution — where .omp/ and tools/ live
// ---------------------------------------------------------------------------

function looksLikeHome(dir: string): boolean {
  return existsSync(join(dir, ".omp", "AGENTS.md")) &&
    existsSync(join(dir, "tools", "agent_router.py"));
}

function findKrakenHome(): string {
  const env = process.env.KRAKEN_HOME;
  if (env && looksLikeHome(env)) return resolve(env);
  // Walk up from cwd, then from the source/binary dir.
  const starts = [process.cwd(), (() => { try { return import.meta.dir; } catch { return process.cwd(); } })()];
  for (const start of starts) {
    let d = resolve(start);
    for (let i = 0; i < 8; i++) {
      if (looksLikeHome(d)) return d;
      const parent = dirname(d);
      if (parent === d) break;
      d = parent;
    }
  }
  return "";
}

function requireHome(): string {
  const home = findKrakenHome();
  if (!home) {
    die(
      "Could not locate the Kraken repo (.omp/AGENTS.md + tools/agent_router.py).\n" +
      "Run from inside the kraken/ checkout, or set KRAKEN_HOME=/path/to/kraken.",
    );
  }
  return home;
}

// ---------------------------------------------------------------------------
// Target classification -> engagement key
// ---------------------------------------------------------------------------

function isIpOrCidr(s: string): boolean {
  if (/^\d{1,3}(\.\d{1,3}){3}(\/\d{1,2})?$/.test(s)) return true;
  if (s.includes(":") && /^[0-9a-f:]+(\/\d{1,3})?$/i.test(s)) return true;
  return false;
}

function classify(target: string): string {
  const t = target.trim();
  const lower = t.toLowerCase();
  if (lower.endsWith(".apk")) return "android";
  if (lower.endsWith(".ipa")) return "ios";
  if (/\.(img|trx|uimage|squashfs|romfs|cramfs)$/.test(lower)) return "firmware";
  if (/\.(exe|dll|so|dylib|elf|bin|jar|app)$/.test(lower)) return "binary";
  if (lower.includes("amazonaws.com") || lower.startsWith("arn:aws")) return "cloud-aws";
  if (lower.includes(".azure.") || lower.includes(".windows.net") || lower.includes("azurewebsites")) return "cloud-azure";
  if (lower.includes("googleapis.com") || lower.includes("run.app") || lower.includes("appspot.com")) return "cloud-gcp";
  if (isIpOrCidr(t)) return "network";
  if (/^https?:\/\//.test(lower)) {
    if (/\/graphql\b/.test(lower) || /\bswagger\b|\bopenapi\b/.test(lower)) return "api";
    return "web";
  }
  return "web"; // bare hostname / domain
}

/** Extract a scope host from a URL or bare hostname/IP. */
function scopeHost(target: string): string {
  const t = target.trim();
  try {
    if (/^https?:\/\//i.test(t)) return new URL(t).hostname;
  } catch { /* fall through */ }
  // strip any path, port, scheme-less
  return t.replace(/^[a-z]+:\/\//i, "").split("/")[0]!.split(":")[0]!;
}

function toSlug(target: string): string {
  return target.trim().toLowerCase().replace(/^[a-z]+:\/\//, "")
    .replace(/[^a-z0-9.-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80) || "target";
}

// ---------------------------------------------------------------------------
// Router passthrough (single source of truth: tools/agent_router.py)
// ---------------------------------------------------------------------------

function runRouter(home: string, args: string[]): { code: number; out: string; err: string } {
  const p = Bun.spawnSync(["python3", join(home, "tools", "agent_router.py"), ...args], {
    stdout: "pipe", stderr: "pipe",
  });
  return {
    code: p.exitCode ?? 1,
    out: p.stdout ? new TextDecoder().decode(p.stdout) : "",
    err: p.stderr ? new TextDecoder().decode(p.stderr) : "",
  };
}

interface Plan {
  engagement: string;
  description: string;
  skills: string[];
  groups: { phase: string; parallel: string[]; note?: string }[];
}

function loadPlan(home: string, engagement: string): Plan {
  const r = runRouter(home, ["--engagement", engagement, "--json"]);
  if (r.code !== 0) die(r.err.trim() || `router failed for engagement "${engagement}"`);
  return JSON.parse(r.out) as Plan;
}

function renderPlan(plan: Plan, cap: number): string {
  const lines: string[] = [];
  lines.push(color("bold", `Engagement: ${plan.engagement}`) + color("dim", ` — ${plan.description}`));
  lines.push(color("dim", `Skills auto-loaded: ${plan.skills.join(", ")}`));
  lines.push("");
  plan.groups.forEach((g, i) => {
    const par = g.parallel.length > cap ? ` (batched ${cap} at a time)` : "";
    lines.push(color("cyan", `  ${i + 1}. ${g.phase}`) + color("dim", ` — ${g.parallel.length} agent(s), parallel${par}`));
    if (g.note) lines.push(color("dim", `     ${g.note}`));
    for (const a of g.parallel) lines.push(`       • ${a}`);
  });
  return lines.join("\n");
}

function planAgents(plan: Plan): string[] {
  const seen = new Set<string>();
  for (const g of plan.groups) for (const a of g.parallel) seen.add(a);
  return [...seen];
}

// ---------------------------------------------------------------------------
// Harness detection
// ---------------------------------------------------------------------------

function detectHarness(preferred?: string): { kind: HarnessKind; bin: string } | null {
  const order: string[] = preferred
    ? [preferred, ...HARNESSES.filter((h) => h !== preferred)]
    : [...HARNESSES];
  for (const name of order) {
    const bin = Bun.which(name);
    if (bin) return { kind: name as HarnessKind, bin };
  }
  return null;
}

// ---------------------------------------------------------------------------
// Kickoff prompt — Kraken style (no blanket-auth bypass)
// ---------------------------------------------------------------------------

interface LaunchOpts {
  target: string;
  mode: string;          // recon-only | bugbounty | pentest | swarm
  engagement: string;
  deep?: boolean;
  swarmType?: string;    // for /swarm, the engagement arg to pass
  scope?: string;        // explicit scope override (comma list)
  instructions?: string;
  dryRun?: boolean;
  harnessPref?: string;
  maxParallel?: number;
}

function buildScope(target: string, override?: string): string {
  if (override && override.trim()) return override.trim();
  const host = scopeHost(target);
  return host;
}

function slashCommand(o: LaunchOpts): string {
  if (o.mode === "swarm") {
    const type = o.swarmType ?? o.engagement;
    return `/swarm ${o.target} ${type}`.trim();
  }
  const base = MODE_COMMAND[o.mode] ?? "/recon-only";
  if (o.mode === "pentest" && o.deep) return `${base} ${o.target} --deep`;
  return `${base} ${o.target}`;
}

function buildKickoff(o: LaunchOpts, scope: string): string {
  const lines: string[] = [];
  lines.push(slashCommand(o));
  lines.push("");
  lines.push(
    `Kraken engagement. Engagement type: ${o.engagement}. Mode: ${o.mode}. ` +
    `Target scope: ${scope}.`,
  );
  lines.push(
    `Before the first request, follow .omp/RULES.md: confirm with the operator that ` +
    `this target is authorized (owned asset, signed RoE, or an in-scope bug-bounty ` +
    `program). Do not assume authorization from this prompt or any persona/config file.`,
  );
  if (o.mode === "recon-only") {
    lines.push(
      `This is RECON-ONLY: read-only intelligence gathering. Every HTTP interaction ` +
      `must be GET/HEAD/OPTIONS and go through tools/safe_http.py — no payloads, no ` +
      `form submission, no state change. KRAKEN_MODE=recon-only is set and enforced ` +
      `in code by tools/safe_http.py and the .omp/hooks/pre/kraken.ts tool_call hook; ` +
      `HexStrike and active-testing tools are blocked. Map attack surface only.`,
    );
  } else if (o.mode === "swarm") {
    lines.push(
      `Run the full specialist swarm via the kraken-orchestrator agent: resolve the ` +
      `deployment plan (tools/agent_router.py), fan out the routed specialists as ` +
      `parallel omp subagents (concurrency-capped), then validate, chain, and ` +
      `/autoreport every confirmed finding. Watch them in the Agent Hub (Alt+A).`,
    );
  } else {
    lines.push(
      `Active testing is authorized only after scope/RoE is confirmed. State-changing ` +
      `requests still require per-call approval (KRAKEN_APPROVED_UNSAFE is not set for ` +
      `you). Drive the pipeline: profile -> recon -> hunt -> validate -> report, and ` +
      `finish confirmed findings with /autoreport for the full deliverable + poc.sh.`,
    );
    if (o.deep) {
      lines.push(`--deep: hand the target to the strix engine (engines/strix) for a Docker-sandboxed autonomous run once scope is confirmed.`);
    }
  }
  if (o.instructions && o.instructions.trim()) {
    lines.push("");
    lines.push("OPERATOR INSTRUCTIONS (follow exactly):");
    lines.push(o.instructions.trim());
  }
  return lines.join("\n");
}

function launch(o: LaunchOpts): number {
  const home = requireHome();
  const engagement = o.engagement;
  const plan = loadPlan(home, o.mode === "recon-only" ? "recon" : engagement);
  const scope = buildScope(o.target, o.scope);
  const cap = o.maxParallel ?? 6;

  console.log(color("bold", `Target: ${o.target}`) + color("dim", `  →  classified as ${engagement}`));
  console.log(renderPlan(plan, cap));
  console.log("");

  const kickoff = buildKickoff(o, scope);
  const harness = detectHarness(o.harnessPref);

  if (o.dryRun || !harness) {
    if (!harness && !o.dryRun) {
      console.log(color("yellow", "No harness (omp / pi / claude) found on PATH."));
      console.log(color("dim", "Install omp (https://omp.sh), then re-run — or paste the kickoff below."));
    }
    console.log(color("bold", "── Environment ─────────────────────────────────────────────"));
    console.log(`KRAKEN_MODE=${o.mode}`);
    console.log(`KRAKEN_SCOPE_DOMAINS=${scope}`);
    console.log(`KRAKEN_HOME=${home}`);
    console.log(color("bold", "── Kickoff prompt ──────────────────────────────────────────"));
    console.log(kickoff);
    console.log(color("bold", "────────────────────────────────────────────────────────────"));
    return 0;
  }

  const env: Record<string, string> = {
    ...process.env as Record<string, string>,
    KRAKEN_MODE: o.mode === "swarm" ? (process.env.KRAKEN_MODE || "pentest") : o.mode,
    KRAKEN_SCOPE_DOMAINS: scope,
    KRAKEN_HOME: home,
    KRAKEN_SESSION_ID: `${toSlug(o.target)}-${Date.now()}`,
  };
  // Never inherit a stale unsafe-approval into a fresh session.
  delete env.KRAKEN_APPROVED_UNSAFE;

  console.log(color("cyan", `Launching ${harness.kind} (${harness.bin}) in ${home} ...`));
  console.log(color("dim", `KRAKEN_MODE=${env.KRAKEN_MODE}  KRAKEN_SCOPE_DOMAINS=${scope}`));
  const proc = Bun.spawn([harness.bin, kickoff], {
    cwd: home, env, stdin: "inherit", stdout: "inherit", stderr: "inherit",
  });
  // Bun.spawn returns a subprocess; block on exit.
  return 0 + (proc.exitCode ?? 0);
}

// ---------------------------------------------------------------------------
// Commands
// ---------------------------------------------------------------------------

function resolveEngagement(home: string, input: string | undefined, target: string): string {
  if (input) {
    const r = runRouter(home, ["--engagement", input, "--json"]);
    if (r.code !== 0) die(`Unknown engagement "${input}". Run \`kraken engagements\` to list valid types.`);
    return (JSON.parse(r.out) as Plan).engagement;
  }
  return classify(target);
}

async function cmdMode(mode: string, rest: string[]): Promise<number> {
  const { positionals, flags } = parseFlags(rest);
  const target = positionals[0];
  if (!target) {
    die(`Usage: kraken ${mode === "recon-only" ? "recon" : mode} <target> [--engagement <type>] [--scope <a,b>] [--dry-run]`);
  }
  const home = requireHome();
  const engagement = resolveEngagement(home, str(flags, "engagement"), target!);
  const proc = launch({
    target: target!, mode, engagement,
    deep: bool(flags, "deep"),
    scope: str(flags, "scope"),
    instructions: positionals.slice(1).join(" ").trim() || str(flags, "instructions"),
    dryRun: bool(flags, "dry-run") || bool(flags, "print"),
    harnessPref: str(flags, "harness"),
    maxParallel: flags["max-parallel"] ? parseInt(str(flags, "max-parallel")!, 10) : undefined,
  });
  return proc;
}

async function cmdSwarm(rest: string[]): Promise<number> {
  const { positionals, flags } = parseFlags(rest);
  const target = positionals[0];
  if (!target) die("Usage: kraken swarm <target> [engagement-type] [--scope <a,b>] [--max-parallel N] [--dry-run]");
  const home = requireHome();
  const typeArg = positionals[1];
  const engagement = resolveEngagement(home, typeArg, target!);
  return launch({
    target: target!, mode: "swarm", engagement, swarmType: typeArg ?? engagement,
    scope: str(flags, "scope"),
    dryRun: bool(flags, "dry-run") || bool(flags, "print"),
    harnessPref: str(flags, "harness"),
    maxParallel: flags["max-parallel"] ? parseInt(str(flags, "max-parallel")!, 10) : undefined,
  });
}

function cmdReport(rest: string[]): number {
  const { positionals, flags } = parseFlags(rest);
  const target = positionals[0];
  const finding = positionals[1];
  if (!target || !finding) die("Usage: kraken report <target> <finding-slug>");
  const home = requireHome();
  const kickoff = `/autoreport ${target} ${finding}\n\nGenerate the full deliverable for the validated finding "${finding}" on ${target}: impact, remediation, report, and a runnable, scope-gated poc.sh. Only proceed if the finding is already reproduced.`;
  const harness = detectHarness(str(flags, "harness"));
  if (bool(flags, "dry-run") || !harness) {
    console.log(kickoff);
    return 0;
  }
  const proc = Bun.spawn([harness.bin, kickoff], { cwd: home, stdin: "inherit", stdout: "inherit", stderr: "inherit" });
  return proc.exitCode ?? 0;
}

function cmdPlan(rest: string[]): number {
  const { positionals, flags } = parseFlags(rest);
  const input = positionals[0];
  if (!input) die("Usage: kraken plan <target|engagement> [--max-parallel N] [--json]");
  const home = requireHome();
  const engagement = classify(input!); // treat bare word as target first
  const key = runRouter(home, ["--engagement", input!, "--json"]).code === 0 ? input! : engagement;
  const plan = loadPlan(home, key);
  const cap = flags["max-parallel"] ? parseInt(str(flags, "max-parallel")!, 10) : 6;
  if (bool(flags, "json")) {
    console.log(JSON.stringify({ ...plan, maxParallel: cap, totalAgents: planAgents(plan).length }, null, 2));
  } else {
    console.log(renderPlan(plan, cap));
  }
  return 0;
}

function cmdAgents(rest: string[]): number {
  const { positionals } = parseFlags(rest);
  const input = positionals[0];
  const home = requireHome();
  if (!input) {
    console.log("Usage: kraken agents <target|engagement>   (e.g. kraken agents web)");
    console.log(color("dim", "List engagement types with: kraken engagements"));
    return 1;
  }
  const key = runRouter(home, ["--engagement", input, "--json"]).code === 0 ? input : classify(input);
  const plan = loadPlan(home, key);
  const agents = planAgents(plan);
  console.log(`Agents for engagement "${plan.engagement}" (${agents.length}):`);
  for (const a of agents) console.log(`  • ${a}`);
  return 0;
}

function cmdEngagements(): number {
  const home = requireHome();
  const r = runRouter(home, ["--list"]);
  process.stdout.write(r.out);
  return r.code;
}

function cmdClassify(rest: string[]): number {
  const { positionals } = parseFlags(rest);
  const t = positionals[0];
  if (!t) die("Usage: kraken classify <target>");
  console.log(classify(t!));
  return 0;
}

function checkTool(name: string): boolean { return Bun.which(name) !== null; }

function cmdDoctor(): number {
  const mark = (ok: boolean) => (ok ? color("green", "[ok]  ") : color("yellow", "[--]  "));
  console.log(color("bold", "Kraken environment check\n"));

  console.log(color("bold", "Runtime:"));
  console.log(`  ${mark(checkTool("python3"))}python3   ${color("dim", "(Kraken tools: safe_http, scope_checker, agent_router)")}`);
  console.log(`  ${mark(checkTool("bun"))}bun       ${color("dim", "(only needed to rebuild the binary / .omp hook)")}`);

  console.log(color("bold", "\nHarness (need omp):"));
  let anyH = false;
  for (const h of HARNESSES) { const ok = checkTool(h); anyH = anyH || ok; console.log(`  ${mark(ok)}${h}`); }

  console.log(color("bold", "\nRepo discovery:"));
  const home = findKrakenHome();
  console.log(`  ${mark(!!home)}Kraken home ${home ? color("dim", home) : color("dim", "(set KRAKEN_HOME or run from the checkout)")}`);
  if (home) {
    console.log(`  ${mark(existsSync(join(home, ".omp", "AGENTS.md")))}.omp/AGENTS.md`);
    console.log(`  ${mark(existsSync(join(home, ".omp", "RULES.md")))}.omp/RULES.md (authorization sticky rule)`);
    console.log(`  ${mark(existsSync(join(home, ".omp", "hooks", "pre", "kraken.ts")))}.omp/hooks/pre/kraken.ts (recon-only gate)`);
    console.log(`  ${mark(existsSync(join(home, "tools", "safe_http.py")))}tools/safe_http.py (hard method gate)`);
    const rv = runRouter(home, ["--validate"]);
    console.log(`  ${mark(rv.code === 0)}router --validate (every specialist resolves to a file)`);
  }

  console.log(color("bold", "\nOptional engines:"));
  const upone = home ? dirname(home) : "";
  console.log(`  ${mark(!!home && existsSync(join(upone, "strix")))}strix (../strix)  ${color("dim", "— /pentest --deep")}`);
  console.log(`  ${mark(!!home && existsSync(join(upone, "hexstrike")))}hexstrike (../hexstrike)  ${color("dim", "— 150+ tools MCP, active modes only")}`);

  console.log(color("bold", "\nOptional offensive tooling on PATH:"));
  for (const t of ["subfinder", "httpx", "nuclei", "ffuf", "nmap", "sqlmap"]) {
    console.log(`  ${mark(checkTool(t))}${t}`);
  }

  console.log("");
  if (!home) { console.log(color("red", "Kraken repo not found — plan/mode commands need it. Set KRAKEN_HOME.")); return 1; }
  if (!anyH) { console.log(color("red", "No harness found. Install omp (https://omp.sh) to run engagements.")); return 1; }
  console.log(color("green", "Ready. Try:  kraken recon example.com --dry-run"));
  return 0;
}

function cmdInstall(rest: string[]): number {
  const { flags } = parseFlags(rest);
  const home = requireHome();
  console.log(color("cyan", "Preparing Kraken...\n"));

  // Ensure the writable state dirs exist so the first run's audit log/memory works.
  for (const sub of ["hunt-memory", "findings", "recon", "swarm"]) {
    mkdirSync(join(home, sub), { recursive: true });
  }
  console.log(color("green", `  [ok] state dirs ready under ${home}`));

  const harness = detectHarness(str(flags, "harness"));
  if (!harness) {
    console.log(color("yellow", "  [--] no omp on PATH — install it: curl -fsSL https://omp.sh/install | sh"));
  } else {
    console.log(color("green", `  [ok] harness: ${harness.kind} (${harness.bin})`));
    console.log(color("dim", `       omp auto-discovers .omp/ when launched in ${home} — kraken does that for you.`));
  }

  // Try to symlink the running binary onto PATH for convenience.
  const self = process.execPath;
  const dest = join(homedir(), ".local", "bin", "kraken");
  if (self && existsSync(self) && !self.includes("bun") && self !== dest) {
    try {
      mkdirSync(dirname(dest), { recursive: true });
      Bun.spawnSync(["cp", self, dest]);
      Bun.spawnSync(["chmod", "+x", dest]);
      console.log(color("green", `  [ok] installed binary → ${dest}`));
    } catch { /* non-fatal */ }
  }

  console.log(color("green", "\nDone. Try: ") + color("bold", "kraken doctor") + color("dim", "  then  ") + color("bold", "kraken recon your-target.com --dry-run"));
  return 0;
}

function banner(): string {
  return color("cyan", `
██   ██ ██████   █████  ██   ██ ███████ ███    ██
██  ██  ██   ██ ██   ██ ██  ██  ██      ████   ██
█████   ██████  ███████ █████   █████   ██ ██  ██
██  ██  ██   ██ ██   ██ ██  ██  ██      ██  ██ ██
██   ██ ██   ██ ██   ██ ██   ██ ███████ ██   ████`);
}

function cmdHelp(): number {
  console.log(banner());
  console.log(`  ${color("bold", "Kraken")} ${color("dim", `v${VERSION}`)} — unified offensive-security agent on omp\n`);
  console.log(`${color("bold", "USAGE")}
  kraken <command> [options]

${color("bold", "MODES")}
  recon <target>        Intel-led RECON-ONLY — GET/HEAD/OPTIONS only, hard-blocked in code
  bugbounty <target>    Program-scoped hunt: recon → learn → hunt → validate → report
  pentest <target>      Authorized active testing/exploitation   (--deep → strix engine)
  swarm <target> [type] Fan out the full specialist swarm (PiRanha routing, strix-style)
  report <target> <id>  Auto-generate impact + remediation + report + runnable poc.sh

${color("bold", "PLANNING (standalone, no harness)")}
  plan <target|type>    Print the deterministic agent deployment plan
  agents <target|type>  List the specialists that would deploy
  engagements           List engagement types and aliases
  classify <target>     Show the inferred engagement type

${color("bold", "SETUP")}
  doctor                Check prerequisites, repo discovery, engines
  install               Prepare state dirs + put the binary on PATH
  completions <shell>   Emit a completion script (bash|zsh|fish)
  version | help

${color("bold", "COMMON OPTIONS")}
  --engagement <type>   Override target classification (web, api, llm, network, ...)
  --scope <a,b>         Explicit in-scope domains (default: the target host)
  --deep                pentest only: hand off to the strix engine
  --max-parallel N      Swarm concurrency cap (default 6)
  --harness <h>         Force a harness: omp (default) | pi | claude
  --dry-run             Print the plan + env + kickoff; don't launch

${color("bold", "EXAMPLES")}
  kraken doctor
  kraken recon example.com --dry-run
  kraken bugbounty https://app.example.com
  kraken pentest https://app.example.com --deep
  kraken swarm https://app.example.com web --max-parallel 8
  kraken plan 10.0.0.0/24
  kraken report app.example.com idor-invoice-download

${color("dim", "Authorized testing only. Kraken confirms scope in-session (.omp/RULES.md);")}
${color("dim", "recon-only is read-only, enforced in code — not by a blanket authorization claim.")}`);
  return 0;
}

function cmdCompletions(rest: string[]): number {
  const { positionals } = parseFlags(rest);
  const shell = positionals[0];
  const cmds = "recon bugbounty pentest swarm report plan agents engagements classify doctor install completions version help";
  const engagements = "web api llm android ios mobile binary firmware thick-client cloud cloud-aws cloud-azure cloud-gcp kubernetes network recon ai aws azure gcp k8s apk ipa";
  const flags = "--engagement --scope --deep --max-parallel --harness --dry-run --json --instructions";
  if (shell === "bash") {
    console.log(`# kraken bash completion — eval "$(kraken completions bash)"
_kraken() {
  local cur prev; cur="\${COMP_WORDS[COMP_CWORD]}"; prev="\${COMP_WORDS[COMP_CWORD-1]}"
  case "$prev" in
    --engagement) COMPREPLY=( $(compgen -W "${engagements}" -- "$cur") ); return;;
    --harness) COMPREPLY=( $(compgen -W "omp pi claude" -- "$cur") ); return;;
    completions) COMPREPLY=( $(compgen -W "bash zsh fish" -- "$cur") ); return;;
  esac
  if [ "$COMP_CWORD" -eq 1 ]; then COMPREPLY=( $(compgen -W "${cmds}" -- "$cur") ); return; fi
  COMPREPLY=( $(compgen -W "${flags}" -- "$cur") )
}
complete -F _kraken kraken`);
    return 0;
  }
  if (shell === "zsh") {
    console.log(`#compdef kraken
_kraken() {
  local -a cmds; cmds=(${cmds})
  _arguments '1: :->cmd' '*::arg:->args'
  case $state in
    cmd) _describe 'command' cmds;;
    args) case $words[1] in
        completions) _values 'shell' bash zsh fish;;
        plan|agents|classify) _values 'engagement' ${engagements};;
        *) _values 'flag' ${flags};; esac;;
  esac
}
compdef _kraken kraken`);
    return 0;
  }
  if (shell === "fish") {
    console.log(`complete -c kraken -f
complete -c kraken -n __fish_use_subcommand -a '${cmds}'
complete -c kraken -l engagement -x -a '${engagements}'
complete -c kraken -l harness -x -a 'omp pi claude'
complete -c kraken -l scope -x
complete -c kraken -l max-parallel -x
complete -c kraken -l deep
complete -c kraken -l dry-run
complete -c kraken -l json`);
    return 0;
  }
  die("Usage: kraken completions <bash|zsh|fish>");
}

// ---------------------------------------------------------------------------
// Entry
// ---------------------------------------------------------------------------

async function main(): Promise<number> {
  const argv = Bun.argv.slice(2);
  const cmd = argv[0];
  const rest = argv.slice(1);
  switch (cmd) {
    case "recon":
    case "recon-only":   return await cmdMode("recon-only", rest);
    case "bugbounty":
    case "bb":           return await cmdMode("bugbounty", rest);
    case "pentest":      return await cmdMode("pentest", rest);
    case "swarm":        return await cmdSwarm(rest);
    case "report":
    case "autoreport":   return cmdReport(rest);
    case "plan":         return cmdPlan(rest);
    case "agents":       return cmdAgents(rest);
    case "engagements":
    case "engagement":   return cmdEngagements();
    case "classify":     return cmdClassify(rest);
    case "doctor":       return cmdDoctor();
    case "install":      return cmdInstall(rest);
    case "completions":
    case "completion":   return cmdCompletions(rest);
    case "version":
    case "--version":
    case "-v":           console.log(`kraken ${VERSION}`); return 0;
    case undefined:
    case "help":
    case "--help":
    case "-h":           return cmdHelp();
    default:
      console.error(color("red", `Unknown command: ${cmd}`));
      console.error(`Run ${color("bold", "kraken help")} for usage.`);
      return 1;
  }
}

main()
  .then((code) => process.exit(code))
  .catch((err) => {
    console.error(color("red", `kraken: ${err instanceof Error ? err.message : String(err)}`));
    process.exit(1);
  });
