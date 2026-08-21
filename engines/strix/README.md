# strix engine (optional, external)

This directory is a pointer, not a copy. Kraken's `/pentest --deep` shells
out to the real `strix` CLI, which lives in the sibling repo at
`../../strix` (or wherever the user has it installed / on `PATH`) — a
separate, self-hosted, Docker-sandboxed autonomous pentest runtime with its
own LLM agent loop, browser tools, and SARIF 2.1.0 report output.

Kraken does not reimplement strix's runtime. It uses it the same way it
would use any other CLI-driven engine, so improvements upstream (new
targets types, faster scans, better sandboxing) show up automatically
without touching anything in this repo.

## Prerequisites

1. Docker running (`docker info`).
2. `strix` on `PATH` (`strix --version`), or run it from the sibling
   checkout: `../strix/scripts/install.sh` / `pipx install strix-agent`.
3. An LLM configured:
   ```bash
   export STRIX_LLM="anthropic/claude-sonnet-5"
   export LLM_API_KEY="$ANTHROPIC_API_KEY"
   ```

## Invocation

Always non-interactive (`-n`) and budget-capped. Pass the same scope Kraken
already confirmed via `KRAKEN_SCOPE_DOMAINS` in the `--instruction` so the
strix agents don't wander outside it:

```bash
strix -n -t "https://target.com" --scan-mode standard --max-budget 20 \
  --instruction "Domains in scope: $KRAKEN_SCOPE_DOMAINS. Excluded: $KRAKEN_SCOPE_EXCLUDE."
```

`--scan-mode quick|standard|deep` trades time for depth. Exit code `2` means
findings; `0` means none found in what was analyzed (not proof of full
coverage — see strix's own docs, `../../strix/skills/penetration-testing-with-strix/SKILL.md`,
for the caveats on budget/turn limits).

## Folding results back in

strix writes to `strix_runs/<run>/`. After a run, pull anything worth
keeping into Kraken's own `findings/<target>/` layout so `/validate` and
`/report` see it the same as a finding Kraken found itself:

```bash
cp strix_runs/<run>/report.* findings/<target>/strix-run/
```
