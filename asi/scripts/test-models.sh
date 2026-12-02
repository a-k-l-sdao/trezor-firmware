#!/usr/bin/env bash
# Builds a debuglink (test-live) emulator for each Core model and runs the ASI
# firmware unit tests and device tests on it. Runs inside upstream's nix-shell
# via nix-docker.sh. Usage: asi/scripts/test-models.sh [MODEL...]
# Default models: the retail Core models in core/embed/xtask/src/model.rs
# (discovery boards D00x and the T3T2 devkit are excluded, see ADR-0001).
set -uo pipefail

REPO_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
MODELS=("$@")
[ ${#MODELS[@]} -eq 0 ] && MODELS=(T2T1 T2B1 T3B1 T3T1 T3W1)
PORT=${ASI_EMU_PORT:-31016}
EXTRA=${ASI_PYTEST_ARGS:-}

status=0
for model in "${MODELS[@]}"; do
    echo "=== $model"
    "$REPO_ROOT/asi/scripts/nix-docker.sh" "
        set +e  # statuses are collected explicitly below
        uv run xtask build firmware --emulator -m $model -p test-live >/tmp/build-$model.log 2>&1 \
            || { tail -30 /tmp/build-$model.log; exit 1; }
        mkdir -p /tmp/asi-unit-$model
        if [ $model = T3W1 ]; then
            model_server tcp -c tests/tropic_model/firmware_config/current.yml >/tmp/tropic.log 2>&1 &
            TROPIC=\$!
            sleep 2
        fi
        TREZOR_PROFILE_DIR=/tmp/asi-unit-$model make -C core test TESTOPTS=test_apps.asi.helpers.py \
            2>&1 | { grep -E 'Ran |PASSED|FAILED|errored|failed' || true; } ; unit=\${PIPESTATUS[0]}
        [ -n \"\${TROPIC:-}\" ] && kill \$TROPIC
        ./core/emu.py -h -t -P $PORT -q -c pytest tests/device_tests/asi -q --no-header -rfE $EXTRA \
            2>&1 | { grep -E 'passed|failed|FAILED|ERROR' || true; } ; dev=\${PIPESTATUS[0]}
        echo \"$model unit_exit=\$unit device_exit=\$dev\"
        [ \$unit -eq 0 ] && [ \$dev -eq 0 ]
    " 2>&1 | grep -v "evaluation warning\|is dirty" || status=1
done
exit $status
