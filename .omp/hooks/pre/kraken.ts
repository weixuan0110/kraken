// Kraken's native omp hook.
//
// This is the second, automatic layer behind rules/modes.md's recon-only
// guarantee: tools/safe_http.py is what the agent is *told* to route
// through, this hook is what fires regardless of whether it remembers to.
// It intercepts every `bash` tool call and rejects anything that looks like
// a state-changing HTTP request while KRAKEN_MODE=recon-only, before the
// command ever runs.
//
// Modeled directly on omp's own docs/skills/examples/safety-hook — same
// tool_call/block contract, same ExtensionAPI import. Files under
// `.omp/hooks/pre/*.ts` are auto-discovered per docs/hooks.md; if your omp
// version doesn't pick it up automatically, load it explicitly with
// `omp --extension .omp/hooks/pre/kraken.ts` or copy it into
// `~/.omp/agent/extensions/kraken/`.
//
// `pi.exec`/`pi.sendMessage` calls below are best-effort and wrapped
// defensively — their exact signature wasn't verifiable without a live
// omp install; adjust if your version's HookAPI differs.

import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";

const UNSAFE_METHOD = /(-X|--request)\s+["']?(POST|PUT|PATCH|DELETE)\b/i;
const PAYLOAD_FLAG =
  /(^|\s)(-d\b|--data\b|--data-raw\b|--data-binary\b|--data-urlencode\b|--data-ascii\b|-F\b|--form\b|--form-string\b|-T\b|--upload-file\b|--json\b)/i;
const FORBIDDEN_TOOLS_IN_RECON = /\b(sqlmap|ffuf\s+.*-X\s*POST|hydra|medusa)\b/i;

function looksLikeHttpCall(command: string): boolean {
  return /\b(curl|httpx|wget)\b/i.test(command);
}

export default function hook(pi: ExtensionAPI): void {
  pi.on("session_start", async () => {
    const mode = process.env.KRAKEN_MODE || "(none set — run /mode first)";
    try {
      pi.sendMessage(
        `Kraken session started. Mode: ${mode}. Authorization must be confirmed before the first request in every mode. See rules/modes.md.`,
      );
    } catch {
      // best-effort banner; never block session start on it
    }
  });

  pi.on("tool_call", async (event) => {
    const mode = process.env.KRAKEN_MODE || "";
    const toolName = String(event.toolName ?? "");

    // HexStrike is an active-exploitation MCP toolkit (nmap/sqlmap/metasploit/
    // ffuf/hydra/...). Its tool calls come through as MCP tools, not `bash`,
    // so block them by tool name in recon-only mode regardless of how the
    // server namespaces them.
    if (mode === "recon-only" && /hexstrike/i.test(toolName)) {
      return {
        block: true,
        reason:
          "Kraken recon-only: HexStrike is an active-testing toolkit and is disabled in this mode. Switch to /pentest or /bugbounty (with authorization confirmed) to use it.",
      };
    }

    if (event.toolName !== "bash") {
      return;
    }
    const command = String((event.input as { command?: unknown }).command ?? "");

    if (mode === "recon-only") {
      if (FORBIDDEN_TOOLS_IN_RECON.test(command)) {
        return {
          block: true,
          reason:
            "Kraken recon-only: this tool is on the forbidden list (sqlmap/ffuf-POST/credential-attack tools). See rules/modes.md.",
        };
      }
      if (looksLikeHttpCall(command) && (UNSAFE_METHOD.test(command) || PAYLOAD_FLAG.test(command))) {
        return {
          block: true,
          reason:
            "Kraken recon-only: only GET/HEAD/OPTIONS with no payload is allowed. Route through `python3 tools/safe_http.py check|exec ...` instead of raw curl/httpx.",
        };
      }
    }

    return;
  });

  pi.on("session_shutdown", async () => {
    try {
      await pi.exec("python3 -m tools.memory_gc --rotate", { timeoutMs: 30_000 });
    } catch {
      // best-effort — never block shutdown on memory GC
    }
  });
}
