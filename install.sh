#!/bin/sh
set -e

# Kraken installer — builds and installs the `kraken` launcher binary.
# Usage:
#   git clone https://github.com/weixuan0110/kraken.git
#   cd kraken && ./install.sh
#
# Or one-shot:
#   curl -fsSL https://raw.githubusercontent.com/weixuan0110/kraken/main/install.sh | sh
#
# After install:  kraken doctor  →  kraken recon your-target.com --dry-run
#
# Kraken runs on the omp harness (https://omp.sh) and drives Python tools, so
# it wants: bun (to build the binary), omp (the harness), python3 (the tools).

REPO="${KRAKEN_REPO:-weixuan0110/kraken}"
REPO_URL="https://github.com/${REPO}"
INSTALL_DIR="${KRAKEN_INSTALL_DIR:-$HOME/.local/bin}"
MIN_BUN_VERSION="1.1.0"

RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'; YELLOW='\033[0;33m'; BOLD='\033[1m'; NC='\033[0m'

printf "${CYAN}${BOLD}"
cat <<'BANNER'
██   ██ ██████   █████  ██   ██ ███████ ███    ██
██  ██  ██   ██ ██   ██ ██  ██  ██      ████   ██
█████   ██████  ███████ █████   █████   ██ ██  ██
██  ██  ██   ██ ██   ██ ██  ██  ██      ██  ██ ██
██   ██ ██   ██ ██   ██ ██   ██ ███████ ██   ████
BANNER
printf "${NC}${BOLD}  🦑 Kraken — unified offensive-security agent on omp${NC}\n\n"

has() { command -v "$1" >/dev/null 2>&1; }

# --- locate the source tree (this checkout, or clone it) --------------------
SRC=""
if [ -f "./cli/kraken.ts" ] && [ -f "./package.json" ]; then
    SRC="$(pwd)"
else
    if ! has git; then
        echo "${RED}git is required to fetch Kraken (or run this from a checkout).${NC}"; exit 1
    fi
    SRC="$(mktemp -d)/kraken"
    echo "${CYAN}Cloning ${REPO_URL} ...${NC}"
    git clone --depth 1 "${REPO_URL}.git" "$SRC"
fi

# --- ensure bun -------------------------------------------------------------
if ! has bun; then
    echo "${YELLOW}bun not found — installing bun (needed to build the binary)...${NC}"
    curl -fsSL https://bun.sh/install | bash
    # shellcheck disable=SC2016
    export PATH="$HOME/.bun/bin:$PATH"
fi
if ! has bun; then
    echo "${RED}bun install failed. Install it manually: https://bun.sh/docs/installation${NC}"; exit 1
fi

# --- build ------------------------------------------------------------------
echo "${CYAN}Building the kraken binary...${NC}"
( cd "$SRC" && bun build ./cli/kraken.ts --compile --outfile dist/kraken )

# --- install onto PATH ------------------------------------------------------
mkdir -p "$INSTALL_DIR"
cp "$SRC/dist/kraken" "$INSTALL_DIR/kraken"
chmod +x "$INSTALL_DIR/kraken"
echo "${GREEN}Installed → $INSTALL_DIR/kraken${NC}"

case ":$PATH:" in
    *":$INSTALL_DIR:"*) : ;;
    *) echo "${YELLOW}Add $INSTALL_DIR to your PATH:${NC}  export PATH=\"$INSTALL_DIR:\$PATH\"" ;;
esac

# --- harness + tooling notes ------------------------------------------------
echo ""
if ! has omp; then
    echo "${YELLOW}Note: omp (the harness) is not on PATH. Install it to run engagements:${NC}"
    echo "  curl -fsSL https://omp.sh/install | sh"
fi
if ! has python3; then
    echo "${YELLOW}Note: python3 is required for Kraken's tools (safe_http, scope_checker, router).${NC}"
fi

echo ""
echo "${GREEN}${BOLD}Done.${NC}  Next:"
echo "  ${BOLD}kraken doctor${NC}"
echo "  ${BOLD}kraken recon your-target.com --dry-run${NC}"
echo ""
echo "${YELLOW}Authorized testing only.${NC} Kraken confirms scope in-session; recon-only is read-only, enforced in code."
