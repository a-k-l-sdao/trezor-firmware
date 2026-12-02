#!/usr/bin/env bash
# Runs a command inside upstream's nix-shell (+ uv venv) in a nixos/nix container,
# for hosts without Nix or root. The repository is mounted at the same path; the
# Nix store and the container's $HOME persist in named volumes, so only the first
# run downloads the toolchain. Files the command creates are chowned back to the
# calling user. Usage:
#
#   asi/scripts/nix-docker.sh 'uv sync'
#   asi/scripts/nix-docker.sh 'uv run xtask build firmware --emulator -m T2T1 -p test-live'
#
# NIX_SHELL_ARGS (e.g. "--arg devTools true") is passed to nix-shell.
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
IMAGE=${ASI_NIX_IMAGE:-nixos/nix:2.24.14}
CMD=${1:?usage: nix-docker.sh '<command>'}
TTY=()
[ -t 0 ] && [ -t 1 ] && TTY=(-t)

exec docker run --rm -i "${TTY[@]}" --network host \
    -v asi-trezor-nix:/nix \
    -v asi-trezor-home:/root \
    -v "$REPO_ROOT:$REPO_ROOT" \
    -w "$REPO_ROOT" \
    -e HOME=/root -e ASI_CMD="$CMD" -e NIX_SHELL_ARGS="${NIX_SHELL_ARGS:-}" \
    -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" -e REPO_ROOT="$REPO_ROOT" \
    -e TREZOR_PATH -e TESTOPTS -e ASI_CONFORMANCE_OUT -e PYTEST_TIMEOUT -e TREZOR_PROFILE_DIR -e TREZOR_UDP_PORT -e ASI_TESTNET_MNEMONIC \
    "$IMAGE" bash -c '
        git config --global --add safe.directory "*"
        grep -q "^sandbox" /etc/nix/nix.conf 2>/dev/null || echo "sandbox = false" >> /etc/nix/nix.conf
        set +e
        nix-shell $NIX_SHELL_ARGS --run "
            [ -d .venv ] || uv sync -q
            source .venv/bin/activate
            $ASI_CMD"
        rc=$?
        chown -R "$HOST_UID:$HOST_GID" "$REPO_ROOT" 2>/dev/null
        exit $rc'
