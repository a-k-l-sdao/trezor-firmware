# This file is part of the Trezor project.
#
# Copyright (C) SatoshiLabs and contributors
#
# This library is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3
# as published by the Free Software Foundation.
#
# This library is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the License along with this library.
# If not, see <https://www.gnu.org/licenses/lgpl-3.0.html>.

import json
import os
import re
from pathlib import Path

import pytest

from trezorlib import asi, device, messages, protobuf
from trezorlib.debuglink import DebugSession as Session
from trezorlib.exceptions import Cancelled, TrezorFailure
from trezorlib.tools import parse_path

from ...common import COMMON_FIXTURES_DIR
from ...input_flows import InputFlowConfirmAllWarnings

pytestmark = [pytest.mark.altcoin, pytest.mark.asi, pytest.mark.models("core")]

VECTORS = json.loads((COMMON_FIXTURES_DIR / "asi" / "vectors.json").read_text())
SENDER_PATH = parse_path("m/44h/9999h/0h/0/0")
RECIPIENT = next(
    v["uncompressed_address"]
    for v in VECTORS["addresses"]
    if v["name"] == "mnemonic-all-account-1-index-0"
)
_AMOUNT_RE = re.compile(r'"transfer", "[^"]+", (\d+)n?,')


def _amount(vector: dict) -> int:
    return int(_AMOUNT_RE.search(vector["term"]).group(1))


def _sign(session: Session, **overrides) -> messages.AsiSignedDeploy:
    fields = dict(
        address_n=SENDER_PATH,
        to=RECIPIENT,
        amount=1,
        phlo_price=10**11,
        phlo_limit=20_000_000,
        shard_id="root",
        timestamp=1_767_225_600_000,
        valid_after_block_number=0,
        expiration_timestamp=None,
    )
    fields.update(overrides)
    with session.test_ctx as client:
        client.set_input_flow(InputFlowConfirmAllWarnings(client).get())
        return asi.sign_transfer(session, **fields)


SIGNABLE = [
    v
    for v in VECTORS["deploys"]
    if v["deploy_amount_validation"]["accepted"] and _amount(v) > 0
]


@pytest.mark.parametrize("vector", SIGNABLE, ids=lambda v: v["name"])
def test_sign_transfer_matches_node(session: Session, vector: dict):
    if vector["shard_id"] != "root":
        # Shards outside the allowlist are signable only after a warning.
        device.apply_settings(
            session, safety_checks=messages.SafetyCheckLevel.PromptTemporarily
        )
    signed = _sign(
        session,
        amount=_amount(vector),
        phlo_price=int(vector["phlo_price"]),
        phlo_limit=int(vector["phlo_limit"]),
        shard_id=vector["shard_id"],
        timestamp=int(vector["timestamp"]),
        valid_after_block_number=int(vector["valid_after_block_number"]),
        expiration_timestamp=vector["expiration_timestamp"],
    )
    assert signed.template_id == VECTORS["transfer_template"]["id"]
    assert signed.term == vector["term"]
    assert signed.signature.hex() == vector["signature_der_hex"]
    # The exact DeployRequest body the node's own code produced and verified.
    request = asi.deploy_request(signed)
    assert request == vector["http_request"]
    _record_for_conformance(vector["name"], request)


def _record_for_conformance(name: str, request: dict) -> None:
    """With ASI_CONFORMANCE_OUT set, append the emulator-signed body as JSON
    lines so `asi-conformance verify` can check it with the node's code."""
    out = os.environ.get("ASI_CONFORMANCE_OUT")
    if out:
        with Path(out).open("a") as f:
            f.write(json.dumps({"name": name, "request": request}) + "\n")


def _raw_request(session: Session, **overrides) -> None:
    msg = messages.AsiSignTransfer(
        address_n=SENDER_PATH,
        shard_id="root",
        to=RECIPIENT,
        amount=b"\x01",
        phlo_price=asi.uint_to_bytes(10**11),
        phlo_limit=20_000_000,
        timestamp=1_767_225_600_000,
        valid_after_block_number=0,
    )
    for key, value in overrides.items():
        setattr(msg, key, value)
    session.call(msg, expect=messages.AsiSignedDeploy)


@pytest.mark.parametrize(
    "overrides, error",
    [
        (dict(amount=b""), "Amount must be positive"),
        (dict(amount=b"\x00\x01"), "Amount not minimally encoded"),
        (dict(amount=b"\x01" * 33), "Amount out of range"),
        (dict(phlo_price=b"\x00"), "Phlo price not minimally encoded"),
        (dict(phlo_price=b"\x01" * 33), "Phlo price out of range"),
        (dict(phlo_limit=1 << 63), "Phlo limit out of range"),
        (dict(timestamp=1 << 63), "Timestamp out of range"),
        (dict(valid_after_block_number=1 << 63), "Block number out of range"),
        (dict(expiration_timestamp=1 << 63), "Expiration out of range"),
        (dict(expiration_timestamp=1_767_225_600_000), "Expiration must be after"),
        (dict(phlo_price=b"\xff" * 32, phlo_limit=2), "Maximum fee out of range"),
        (
            dict(to=RECIPIENT[:-1] + ("2" if RECIPIENT[-1] != "2" else "3")),
            "Invalid address",
        ),
        (dict(to="0" + RECIPIENT[1:]), "Invalid address"),
        (dict(to="1" * 200), "Invalid address"),
        (dict(shard_id="mainnet"), "Unknown shard ID"),
        (dict(shard_id=""), "Invalid shard ID"),
        (dict(shard_id="x" * 65), "Invalid shard ID"),
        (dict(shard_id="ro ot"), "Invalid shard ID"),
        (dict(address_n=parse_path("m/44h/60h/0h/0/0")), "Forbidden key path"),
        (dict(address_n=parse_path("m/44h/9999h/0h/1/0")), "Forbidden key path"),
    ],
)
def test_sign_transfer_rejected_before_ui(session: Session, overrides, error):
    # No input flow: any confirmation screen before the failure would hang.
    with pytest.raises(TrezorFailure, match=error), session.test_ctx as client:
        client.set_expected_responses([messages.Failure])
        _raw_request(session, **overrides)


def test_unknown_shard_with_prompt_shows_raw_shard(session: Session):
    device.apply_settings(
        session, safety_checks=messages.SafetyCheckLevel.PromptTemporarily
    )
    seen = []
    with session.test_ctx as client:
        client.set_input_flow(
            InputFlowConfirmAllWarnings(
                client, on_page=lambda layout: seen.append(layout.text_content())
            ).get()
        )
        signed = asi.sign_transfer(
            session,
            SENDER_PATH,
            to=RECIPIENT,
            amount=1,
            phlo_price=10**11,
            phlo_limit=20_000_000,
            shard_id="custom-shard",
            timestamp=1_767_225_600_000,
            valid_after_block_number=0,
        )
    assert signed.shard_id == "custom-shard"
    # The warning page itself (not only the network row) shows the raw shard ID.
    assert any("custom-shard" in t and "ASI shard" not in t for t in seen)
    assert any("ASI shard custom-shard" in t for t in seen)


def test_sign_transfer_cancel(session: Session):
    def input_flow():
        yield
        session.cancel()

    with pytest.raises(Cancelled), session.test_ctx as client:
        client.set_input_flow(input_flow)
        asi.sign_transfer(
            session,
            SENDER_PATH,
            to=RECIPIENT,
            amount=1,
            phlo_price=10**11,
            phlo_limit=20_000_000,
            timestamp=1_767_225_600_000,
            valid_after_block_number=0,
        )


class _MalformedSignTransfer(protobuf.MessageType):
    """AsiSignTransfer's wire ID with a varint where the device expects the
    length-delimited shard_id string."""

    MESSAGE_WIRE_TYPE = messages.AsiSignTransfer.MESSAGE_WIRE_TYPE
    FIELDS = {
        2: protobuf.Field("shard_id", "uint32", repeated=False, required=True),
    }


def test_malformed_message(session: Session):
    with pytest.raises(TrezorFailure) as e:
        session.call(
            _MalformedSignTransfer(shard_id=7), expect=messages.AsiSignedDeploy
        )
    assert e.value.code == messages.FailureType.DataError


def test_missing_required_field(session: Session):
    class _Missing(protobuf.MessageType):
        MESSAGE_WIRE_TYPE = messages.AsiSignTransfer.MESSAGE_WIRE_TYPE
        FIELDS = {
            2: protobuf.Field("shard_id", "string", repeated=False, required=True),
        }

    with pytest.raises(TrezorFailure) as e:
        session.call(_Missing(shard_id="root"), expect=messages.AsiSignedDeploy)
    assert e.value.code == messages.FailureType.DataError
