#!/usr/bin/env python3
"""Builds the input for `asi-conformance verify` from emulator-signed bodies.

Reads the JSON lines written by the device tests (ASI_CONFORMANCE_OUT) and
writes a JSON array with every body (expect_valid: true) plus, per body,
tampered copies the node must reject (expect_valid: false):
tampered-shard, tampered-amount and tampered-phlo-limit.

Usage: verify-input.py <requests.jsonl> <out.json>
"""

import copy
import json
import re
import sys

# Every tampered copy must fail signature verification specifically.
SIG_ERROR = "Invalid signature"
AMOUNT_RE = re.compile(r'("transfer", "[^"]+", )([0-9]+)(n?, \*key)')


def tampered(name: str, request: dict) -> list[dict]:
    out = []
    shard = copy.deepcopy(request)
    shard["data"]["shardId"] = shard["data"]["shardId"] + "x"
    out.append({"name": f"{name}/tampered-shard", "expect_valid": False, "expect_error": SIG_ERROR, "request": shard})

    amount = copy.deepcopy(request)
    term, count = AMOUNT_RE.subn(
        lambda m: f"{m.group(1)}{int(m.group(2)) + 1}{m.group(3)}", amount["data"]["term"]
    )
    if count != 1:
        raise SystemExit(f"{name}: transfer amount not found in term")
    amount["data"]["term"] = term
    out.append({"name": f"{name}/tampered-amount", "expect_valid": False, "expect_error": SIG_ERROR, "request": amount})

    limit = copy.deepcopy(request)
    # Lower the limit (raise it only from 0) so the amount check still passes
    # and the node rejects on the signature, not on validate_amounts.
    old = limit["data"]["phloLimit"]
    limit["data"]["phloLimit"] = old - 1 if old > 0 else 1
    out.append(
        {
            "name": f"{name}/tampered-phlo-limit",
            "expect_valid": False,
            "expect_error": SIG_ERROR,
            "request": limit,
        }
    )
    return out


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    entries = []
    with open(src) as f:
        for line in f:
            if not line.strip():
                continue
            record = json.loads(line)
            entries.append(
                {"name": record["name"], "expect_valid": True, "request": record["request"]}
            )
            entries.extend(tampered(record["name"], record["request"]))
    if not entries:
        raise SystemExit(f"{src}: no signed bodies")
    with open(dst, "w") as f:
        json.dump(entries, f, indent=1)
    print(f"{src}: {len(entries)} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
