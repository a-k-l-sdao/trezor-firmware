#!/usr/bin/env bash
# Signs every signable vector on a throwaway emulator (built beforehand with a
# debuglink preset, e.g. `xtask build firmware --emulator -m T2T1 -p test-live`),
# then checks every emulator-produced deploy body with the node's own
# DeployRequest::to_signed via `asi-conformance verify`.
set -euo pipefail

REPO_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PORT=${ASI_EMU_PORT:-31008}
OUT_DIR="$REPO_ROOT/../.asi-conformance-target/emulator"
mkdir -p "$OUT_DIR"
# Written by the emulator run inside the container (only the repo is mounted).
LINES="$REPO_ROOT/asi/.emulator-requests.jsonl"
JSON="$OUT_DIR/emulator-requests.json"
rm -f "$LINES"

ASI_CONFORMANCE_OUT="$LINES" "$REPO_ROOT/asi/scripts/nix-docker.sh" \
    "./core/emu.py -h -t -P $PORT -q -c pytest tests/device_tests/asi/test_sign_transfer.py -k matches_node -q --no-header"

python3 -c 'import json,sys; json.dump([json.loads(l) for l in open(sys.argv[1])], open(sys.argv[2], "w"), indent=1)' "$LINES" "$JSON"
echo "emulator signed $(grep -c . "$LINES") deploys"
cd "$REPO_ROOT/asi/conformance"
cargo run -q -- verify "$JSON"
