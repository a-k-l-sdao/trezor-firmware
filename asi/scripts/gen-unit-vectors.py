#!/usr/bin/env python3
"""Regenerates the DEPLOYS table in core/tests/test_apps.asi.helpers.py from
common/tests/fixtures/asi/vectors.json (the firmware unit tests run under
MicroPython and cannot read the JSON file themselves).

Usage: asi/scripts/gen-unit-vectors.py [--check]
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "common/tests/fixtures/asi/vectors.json"
UNIT_TEST = ROOT / "core/tests/test_apps.asi.helpers.py"
AMOUNT_RE = re.compile(r'"transfer", "[1-9A-HJ-NP-Za-km-z]+", ([0-9]+)n?, \*key')
BLOCK_RE = re.compile(r"(    DEPLOYS = \[\n).*?(\n    \]\n)", re.S)


def signable(vector: dict) -> bool:
    amount = int(AMOUNT_RE.search(vector["term"]).group(1))
    return vector["deploy_amount_validation"]["accepted"] and amount > 0


def render(vector: dict) -> str:
    amount = int(AMOUNT_RE.search(vector["term"]).group(1))
    fields = [
        json.dumps(vector["name"]),
        str(amount),
        str(vector["timestamp"]),
        vector["phlo_price"],
        str(vector["phlo_limit"]),
        str(vector["valid_after_block_number"]),
        json.dumps(vector["shard_id"]),
        str(vector["expiration_timestamp"]),
        json.dumps(vector["serialized_hex"]),
        json.dumps(vector["digest_hex"]),
        json.dumps(vector["signature_der_hex"]),
    ]
    return "        (\n" + "".join(f"            {f},\n" for f in fields) + "        ),"


def main() -> int:
    vectors = json.loads(VECTORS.read_text())["deploys"]
    body = "\n".join(render(v) for v in vectors if signable(v))
    source = UNIT_TEST.read_text()
    updated, count = BLOCK_RE.subn(lambda m: m.group(1) + body + m.group(2), source)
    if count != 1:
        print("DEPLOYS block not found", file=sys.stderr)
        return 2
    if "--check" in sys.argv:
        if updated != source:
            print(f"{UNIT_TEST} is out of date; run {sys.argv[0]}", file=sys.stderr)
            return 1
        return 0
    UNIT_TEST.write_text(updated)
    return 0


if __name__ == "__main__":
    sys.exit(main())
