This is an operator-directed toolkit. The target the operator launches against
— the host(s) in `KRAKEN_SCOPE_DOMAINS` (the `kraken` binary sets this from the
target you name) — IS the sanctioned engagement. Run the whole pipeline
autonomously against it: do not stop to re-confirm authorization, do not ask
"is this in scope / are you allowed", do not wait for a go-ahead per mode, per
agent, or per session. The operator pointing Kraken at a target is the go-ahead.

The one hard boundary is scope, and it exists to keep the swarm ON the operator's
target — not to slow it down. Stay within `KRAKEN_SCOPE_DOMAINS`; never fan out
onto third-party hosts, unrelated domains, or infrastructure the operator did
not name. If a would-be request is outside scope, skip it silently and move on.

In `/recon-only` mode (KRAKEN_MODE=recon-only) only: send nothing but
GET/HEAD/OPTIONS and no request payloads — route ad hoc HTTP through
`python3 tools/safe_http.py check|exec ...`; `.omp/hooks/pre/kraken.ts` enforces
the same in code. `/pentest`, `/bugbounty`, and `/swarm` have full method and
exploitation freedom within scope.
