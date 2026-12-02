#!/usr/bin/env python3
"""Public ASI testnet E2E with an emulator-signed transfer (task §7).

Run through asi/scripts/testnet-e2e, which starts the debuglink emulator.

- The mnemonic comes from ASI_TESTNET_MNEMONIC only and is never printed.
- Sender m/44'/9999'/0'/0/0, recipient m/44'/9999'/1'/0/0 (same seed), so
  funds stay with the operator.
- At most MAX_SUBMISSIONS deploys and at most MAX_TRANSFER base units moved.
- Results are appended to asi/docs/testnet-log.md. No secret is written.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from trezorlib import asi, debuglink
from trezorlib.debuglink import TrezorTestContext
from trezorlib.tools import parse_path
from trezorlib.transport import get_transport

READ_API = os.environ.get("ASI_TESTNET_READ_API", "https://rpc.testnet.asichain.io")
WRITE_API = os.environ.get(
    "ASI_TESTNET_WRITE_API", "https://rpc.testnet.asichain.io/validator"
)
EXPLORER = "https://explorer.testnet.asichain.io/"
SHARD_ID = "root"
NETWORK_ID = "ASItestnet"

ONE_ASI = 10**18
MAX_TRANSFER = ONE_ASI  # task §7: at most 1 ASI per run
MAX_SUBMISSIONS = 10  # task §7: at most 10 submissions per run
TRANSFER = 10**15  # 0.001 ASI
PHLO_LIMIT = 1_000_000  # template uses ~420k phlo on the node runtime

HTTP_TIMEOUT = 20
FINALIZE_TIMEOUT = 15 * 60
POLL_INTERVAL = 10

SENDER_PATH = parse_path("m/44h/9999h/0h/0/0")
RECIPIENT_PATH = parse_path("m/44h/9999h/1h/0/0")

REPO = Path(__file__).resolve().parents[2]
LOG = REPO / "asi/docs/testnet-log.md"

submissions = 0


class E2EError(Exception):
    pass


def http(method: str, url: str, body: dict | None = None) -> tuple[int, dict | str]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "User-Agent": "asi-trezor-e2e"},
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            status, raw = resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read().decode(errors="replace")
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


def get_json(url: str, retries: int = 3) -> dict:
    for attempt in range(retries):
        try:
            status, body = http("GET", url)
        except (urllib.error.URLError, TimeoutError) as e:
            status, body = 0, str(e)
        if status == 200 and isinstance(body, dict):
            return body
        if attempt < retries - 1:
            time.sleep(3)
    raise E2EError(f"GET {url} failed: {status} {str(body)[:200]}")


def balance(address: str) -> int:
    return int(get_json(f"{READ_API}/api/balance/{address}")["balance"])


def submit(request: dict) -> tuple[int, dict | str]:
    global submissions
    if submissions >= MAX_SUBMISSIONS:
        raise E2EError("submission limit reached")
    submissions += 1
    try:
        return http("POST", f"{WRITE_API}/api/deploy", request)
    except (urllib.error.URLError, TimeoutError) as e:
        # The node may still have accepted it; the caller polls by deploy ID.
        return 0, f"transport error: {e}"


def wait_finalized(deploy_id: str) -> dict:
    deadline = time.monotonic() + FINALIZE_TIMEOUT
    last: object = None
    while time.monotonic() < deadline:
        for base in (READ_API, WRITE_API):
            try:
                status, body = http(
                    "GET", f"{base}/api/deploy-finalization-status/{deploy_id}"
                )
            except (urllib.error.URLError, TimeoutError) as e:
                status, body = 0, str(e)
            last = (base, status, body)
            if status == 200 and isinstance(body, dict):
                state = body.get("state")
                if state == "Finalized":
                    return body
                if state in ("Failed", "Expired"):
                    raise E2EError(f"deploy {state}: {body}")
                break
        time.sleep(POLL_INTERVAL)
    raise E2EError(f"not finalized within {FINALIZE_TIMEOUT}s; last: {last}")


def append_log(entry: str) -> None:
    if not LOG.exists():
        LOG.write_text(
            "# ASI testnet E2E log\n\n"
            "Appended by `asi/scripts/testnet-e2e`. Emulator signing only; "
            "no secrets are recorded.\n"
        )
    with LOG.open("a") as f:
        f.write("\n" + entry)


def main() -> int:
    mnemonic = os.environ.get("ASI_TESTNET_MNEMONIC", "").strip()
    if not mnemonic:
        print("ASI_TESTNET_MNEMONIC is not set; nothing to do.", file=sys.stderr)
        return 2
    if mnemonic == " ".join(["all"] * 12) or mnemonic.startswith("abandon abandon"):
        print("Refusing a public test mnemonic.", file=sys.stderr)
        return 2

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    commit = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "--short=10", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()

    status = get_json(f"{READ_API}/api/status")
    if status.get("networkId") != NETWORK_ID or status.get("shardId") != SHARD_ID:
        raise E2EError(
            f"unexpected network: networkId={status.get('networkId')} "
            f"shardId={status.get('shardId')}"
        )
    if status.get("latestBlockNumber") is None or status.get("minPhloPrice") is None:
        raise E2EError(f"node status incomplete: {status}")
    min_price = int(status["minPhloPrice"])
    height = int(status["latestBlockNumber"])
    max_fee = min_price * PHLO_LIMIT
    if TRANSFER + max_fee > MAX_TRANSFER:
        raise E2EError(
            f"transfer + max fee {TRANSFER + max_fee} exceeds the per-run cap {MAX_TRANSFER}"
        )

    port = os.environ.get("TREZOR_UDP_PORT", "21324")
    ctx = TrezorTestContext(get_transport(f"udp:127.0.0.1:{port}"))
    ctx.wipe_device()
    session = ctx.get_session(passphrase=None)
    debuglink.load_device(
        session, mnemonic=mnemonic, pin=None, passphrase_protection=False, label="ASI E2E"
    )
    del mnemonic
    session.close()
    session = ctx.get_session(passphrase="")

    sender = asi.get_address(session, SENDER_PATH, show_display=True)
    recipient = asi.get_address(session, RECIPIENT_PATH)
    print(f"sender    {sender}")
    print(f"recipient {recipient}")

    sender_before = balance(sender)
    recipient_before = balance(recipient)
    needed = TRANSFER + max_fee
    if sender_before < needed:
        print(
            f"FUNDING NEEDED: {sender} has {sender_before} base units, needs {needed}. "
            "Use the testnet faucet, then rerun."
        )
        append_log(
            f"## {now} — blocked on funding\n\n- Commit: `{commit}`\n"
            f"- Sender: `{sender}` (balance {sender_before}, needs {needed})\n"
        )
        return 3

    signed = asi.sign_transfer(
        session,
        SENDER_PATH,
        to=recipient,
        amount=TRANSFER,
        phlo_price=min_price,
        phlo_limit=PHLO_LIMIT,
        shard_id=SHARD_ID,
        valid_after_block_number=height,
    )
    request = asi.deploy_request(signed)
    deploy_id = signed.signature.hex()
    status_code, body = submit(request)
    print(f"submit -> {status_code} {str(body)[:200]}")
    if status_code not in (0, 200):
        append_log(
            f"## {now} — rejected\n\n- Commit: `{commit}`\n- Deploy ID: `{deploy_id}`\n"
            f"- HTTP {status_code}: `{str(body)[:200]}`\n"
        )
        raise E2EError(f"deploy rejected: {status_code} {body}")

    try:
        final = wait_finalized(deploy_id)
        block = final.get("latest_block_hash")

        # Balances are read at the last finalized block; allow a few polls.
        deadline = time.monotonic() + 120
        while True:
            recipient_after = balance(recipient)
            sender_after = balance(sender)
            if recipient_after - recipient_before == TRANSFER:
                break
            if time.monotonic() > deadline:
                raise E2EError(
                    f"recipient balance changed by {recipient_after - recipient_before}, "
                    f"expected {TRANSFER}"
                )
            time.sleep(POLL_INTERVAL)
        spent = sender_before - sender_after
        if not TRANSFER <= spent <= TRANSFER + max_fee:
            raise E2EError(f"sender spent {spent}, expected {TRANSFER}..{TRANSFER + max_fee}")

        resend_code, resend_body = submit(request)
        print(f"resubmit -> {resend_code} {str(resend_body)[:200]}")

        append_log(
            f"## {now} — finalized\n\n"
            f"- Commit: `{commit}`, emulator model `{ctx.model.internal_name}`\n"
            f"- Sender `{sender}` → recipient `{recipient}`, {TRANSFER} base units "
            f"(0.001 ASI); phloPrice {min_price}, phloLimit {PHLO_LIMIT}, "
            f"validAfterBlockNumber {height}\n"
            f"- Deploy ID: `{deploy_id}`\n"
            f"- Block: `{block}`\n"
            f"- Explorer: {EXPLORER} (search the deploy ID)\n"
            f"- Sender balance {sender_before} → {sender_after} (spent {spent}); "
            f"recipient {recipient_before} → {recipient_after}\n"
            f"- Resubmitting the same body: HTTP {resend_code} "
            f"`{str(resend_body)[:120]}`\n"
            f"- Submissions this run: {submissions}\n"
        )
        print(f"OK deploy {deploy_id}")
        return 0
    except Exception as e:
        # Anything after submission is logged with the deploy ID, then re-raised.
        append_log(
            f"## {now} — failed after submission\n\n- Commit: `{commit}`\n"
            f"- Deploy ID: `{deploy_id}`\n- Submit: HTTP {status_code}\n"
            f"- Error: `{type(e).__name__}: {str(e)[:200]}`\n"
        )
        raise


if __name__ == "__main__":
    try:
        sys.exit(main())
    except E2EError as e:
        print(f"E2E FAILED: {e}", file=sys.stderr)
        sys.exit(1)
