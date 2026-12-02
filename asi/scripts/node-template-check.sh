#!/usr/bin/env bash
# Runs the firmware transfer template on the pinned f1r3node-rust revision,
# through the node's own genesis, block creation and runtime manager.
#
# Usage: asi/scripts/node-template-check.sh [path-to-f1r3node-rust-clone]
#
# The node source is never copied into this repository: the script creates a
# detached git worktree of the pinned commit in a temporary directory, drops
# asi/conformance/node-runtime/asi_transfer_template_test.rs into its casper
# test tree, and runs that one test.
set -euo pipefail

# Override with ASI_NODE_REV, e.g. the commit the public testnet reports in
# /api/status (see asi/docs/protocol.md).
NODE_REV=${ASI_NODE_REV:-ffa56387df1980434d0cd1f7576ca8e366de1881}
REPO_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
NODE_CLONE=${1:-${F1R3NODE_CLONE:-"$REPO_ROOT/../f1r3node-rust"}}
WORK=${ASI_NODE_WORKTREE:-"${TMPDIR:-/tmp}/asi-node-template-check"}

if [ ! -d "$NODE_CLONE/.git" ]; then
    echo "f1r3node-rust clone not found at $NODE_CLONE" >&2
    exit 2
fi

git -C "$NODE_CLONE" cat-file -e "$NODE_REV^{commit}" 2>/dev/null \
    || git -C "$NODE_CLONE" fetch origin "$NODE_REV"

if [ -e "$WORK/.git" ]; then
    git -C "$WORK" reset -q --hard "$NODE_REV"
    git -C "$WORK" clean -qfd casper/tests
else
    git -C "$NODE_CLONE" worktree add -q --detach "$WORK" "$NODE_REV"
fi

cp "$REPO_ROOT/asi/conformance/node-runtime/asi_transfer_template_test.rs" \
    "$WORK/casper/tests/util/rholang/asi_transfer_template_test.rs"
echo "pub mod asi_transfer_template_test;" >> "$WORK/casper/tests/util/rholang/mod.rs"

cd "$WORK"
# ASI_NODE_TARGET keeps the cargo target outside the worktree (CI caches it).
CARGO_TARGET_DIR=${ASI_NODE_TARGET:-"$WORK/target"} \
    ASI_VECTORS="$REPO_ROOT/common/tests/fixtures/asi/vectors.json" \
    cargo test -p casper --test mod -- --nocapture --exact \
    util::rholang::asi_transfer_template_test::asi_transfer_template_executes_on_the_pinned_node
