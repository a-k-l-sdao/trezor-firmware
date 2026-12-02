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

"""ASI Chain (F1R3FLY / Rholang) support.

The device builds the transfer term and the deploy preimage itself. The host
only sends structured fields and receives the exact deploy that was signed.
Amounts are Python ``int`` in base units (18 decimals); never use floats.
"""

import re
import time
from typing import TYPE_CHECKING, Any, Optional

from . import messages

if TYPE_CHECKING:
    from .tools import Address
    from .transport.session import Session

# Placeholder coin type 9998: ASI has no registered SLIP-44 value yet.
DEFAULT_BIP32_PATH = "m/44h/9998h/0h/0/0"
DECIMALS = 18
TESTNET_SHARD_ID = "root"
UINT256_MAX = (1 << 256) - 1
INT64_MAX = (1 << 63) - 1


def uint_to_bytes(value: int) -> bytes:
    """Minimal big-endian encoding used by the device (empty for zero)."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError("expected int")
    if not 0 <= value <= UINT256_MAX:
        raise ValueError("value out of uint256 range")
    return value.to_bytes((value.bit_length() + 7) // 8, "big") if value else b""


def parse_asi_amount(text: str) -> int:
    """Parses "1.5" (ASI) into base units, exactly. Rejects excess precision."""
    text = text.strip()
    if not re.fullmatch(r"[0-9]+(\.[0-9]*)?|\.[0-9]+", text):
        raise ValueError(f"invalid amount (digits and one '.' only): {text}")
    whole, _, frac = text.partition(".")
    if len(frac) > DECIMALS:
        raise ValueError(f"amount has more than {DECIMALS} decimals: {text}")
    return int(whole or "0") * 10**DECIMALS + int(frac.ljust(DECIMALS, "0"))


def get_public_key(
    session: "Session", address_n: "Address", show_display: bool = False
) -> bytes:
    return session.call(
        messages.AsiGetPublicKey(address_n=address_n, show_display=show_display),
        expect=messages.AsiPublicKey,
    ).public_key


def get_address(*args: Any, **kwargs: Any) -> str:
    return get_authenticated_address(*args, **kwargs).address


def get_authenticated_address(
    session: "Session",
    address_n: "Address",
    show_display: bool = False,
    chunkify: bool = False,
) -> messages.AsiAddress:
    return session.call(
        messages.AsiGetAddress(
            address_n=address_n, show_display=show_display, chunkify=chunkify
        ),
        expect=messages.AsiAddress,
    )


def sign_transfer(
    session: "Session",
    address_n: "Address",
    to: str,
    amount: int,
    phlo_price: int,
    phlo_limit: int,
    valid_after_block_number: int,
    shard_id: str = TESTNET_SHARD_ID,
    timestamp: Optional[int] = None,
    expiration_timestamp: Optional[int] = None,
    chunkify: bool = False,
) -> messages.AsiSignedDeploy:
    if timestamp is None:
        timestamp = int(time.time() * 1000)
    return session.call(
        messages.AsiSignTransfer(
            address_n=address_n,
            shard_id=shard_id,
            to=to,
            amount=uint_to_bytes(amount),
            phlo_price=uint_to_bytes(phlo_price),
            phlo_limit=phlo_limit,
            timestamp=timestamp,
            valid_after_block_number=valid_after_block_number,
            expiration_timestamp=expiration_timestamp,
            chunkify=chunkify,
        ),
        expect=messages.AsiSignedDeploy,
    )


def deploy_request(signed: messages.AsiSignedDeploy) -> dict[str, Any]:
    """The body for the node's ``POST /api/deploy`` (``DeployRequest``)."""
    return {
        "data": {
            "term": signed.term,
            "timestamp": signed.timestamp,
            "phloPrice": str(int.from_bytes(signed.phlo_price, "big")),
            "phloLimit": signed.phlo_limit,
            "validAfterBlockNumber": signed.valid_after_block_number,
            "shardId": signed.shard_id,
            "expiration_timestamp": signed.expiration_timestamp,
        },
        "deployer": signed.deployer.hex(),
        "signature": signed.signature.hex(),
        "sigAlgorithm": signed.sig_algorithm,
    }
