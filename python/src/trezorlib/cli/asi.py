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
from typing import TYPE_CHECKING, Optional

import click

from .. import asi, tools
from . import with_session

if TYPE_CHECKING:
    from ..transport.session import Session

PATH_HELP = "BIP-32 path to key, e.g. m/44h/9998h/0h/0/0 (placeholder coin type)"


@click.group(name="asi")
def cli() -> None:
    """ASI Chain commands."""


@cli.command()
@click.option("-n", "--address", default=asi.DEFAULT_BIP32_PATH, help=PATH_HELP)
@click.option("-d", "--show-display", is_flag=True)
@click.option("-C", "--chunkify", is_flag=True)
@with_session
def get_address(
    session: "Session", address: str, show_display: bool, chunkify: bool
) -> str:
    """Get ASI vault address."""
    address_n = tools.parse_path(address)
    return asi.get_address(session, address_n, show_display, chunkify)


@cli.command()
@click.option("-n", "--address", default=asi.DEFAULT_BIP32_PATH, help=PATH_HELP)
@click.option("-d", "--show-display", is_flag=True)
@with_session
def get_public_key(session: "Session", address: str, show_display: bool) -> str:
    """Get the uncompressed deployer public key (hex)."""
    address_n = tools.parse_path(address)
    return asi.get_public_key(session, address_n, show_display).hex()


@cli.command()
@click.option("-n", "--address", default=asi.DEFAULT_BIP32_PATH, help=PATH_HELP)
@click.option("-t", "--to", "to", required=True, help="Recipient vault address")
@click.option("-a", "--amount", required=True, help="Amount in ASI, e.g. 0.5")
@click.option("--base-units", is_flag=True, help="Interpret --amount as base units")
@click.option("--phlo-price", type=int, required=True, help="Phlo price (base units)")
@click.option("--phlo-limit", type=int, required=True)
@click.option("--shard-id", default=asi.TESTNET_SHARD_ID)
@click.option("--timestamp", type=int, help="Milliseconds; default: now")
@click.option(
    "--valid-after",
    type=int,
    required=True,
    help="validAfterBlockNumber; use the node's current block height (GET /api/status)",
)
@click.option("--expiration", type=int, help="Expiration timestamp in milliseconds")
@click.option("-C", "--chunkify", is_flag=True)
@with_session
def sign_transfer(
    session: "Session",
    address: str,
    to: str,
    amount: str,
    base_units: bool,
    phlo_price: int,
    phlo_limit: int,
    shard_id: str,
    timestamp: Optional[int],
    valid_after: int,
    expiration: Optional[int],
    chunkify: bool,
) -> str:
    """Sign an ASI transfer. Prints the node's POST /api/deploy body as JSON."""
    value = int(amount, 10) if base_units else asi.parse_asi_amount(amount)
    signed = asi.sign_transfer(
        session,
        tools.parse_path(address),
        to=to,
        amount=value,
        phlo_price=phlo_price,
        phlo_limit=phlo_limit,
        shard_id=shard_id,
        timestamp=timestamp,
        valid_after_block_number=valid_after,
        expiration_timestamp=expiration,
        chunkify=chunkify,
    )
    return json.dumps(asi.deploy_request(signed), indent=2)
