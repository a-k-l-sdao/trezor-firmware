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

import pytest

from trezorlib import asi, device, messages
from trezorlib.debuglink import DebugSession as Session
from trezorlib.exceptions import Cancelled, TrezorFailure
from trezorlib.tools import parse_path

from ...common import COMMON_FIXTURES_DIR
from ...input_flows import InputFlowConfirmAllWarnings

pytestmark = [pytest.mark.altcoin, pytest.mark.asi, pytest.mark.models("core")]

VECTORS = json.loads((COMMON_FIXTURES_DIR / "asi" / "vectors.json").read_text())
STANDARD = [
    v
    for v in VECTORS["addresses"]
    if v["derivation_path"] and v["derivation_path"].endswith("/0/0")
]


@pytest.mark.parametrize("vector", STANDARD, ids=lambda v: v["name"])
def test_get_address(session: Session, vector: dict):
    address_n = parse_path(vector["derivation_path"])
    address = asi.get_address(session, address_n, show_display=True)
    assert address == vector["uncompressed_address"]


@pytest.mark.parametrize("vector", STANDARD, ids=lambda v: v["name"])
def test_get_public_key(session: Session, vector: dict):
    address_n = parse_path(vector["derivation_path"])
    public_key = asi.get_public_key(session, address_n, show_display=False)
    assert public_key.hex() == vector["public_key_uncompressed_hex"]


def test_get_public_key_show(session: Session):
    vector = STANDARD[0]
    address_n = parse_path(vector["derivation_path"])
    public_key = asi.get_public_key(session, address_n, show_display=True)
    assert public_key.hex() == vector["public_key_uncompressed_hex"]


@pytest.mark.parametrize(
    "path",
    [
        "m/44h/60h/0h/0/0",  # Ethereum coin type is never ASI
        "m/44h/195h/0h/0/0",
        "m/49h/9998h/0h/0/0",
        "m/44h/9999h/0h/0/0",  # Bitcoin God's coin type (former placeholder, by mistake)
        "m/44h/9998h/0h/0/1",  # non-standard index under the ASI coin type
        "m/44h/9998h/101h/0/0",  # account above the schema limit
        "m/44h/9998h",
    ],
)
def test_forbidden_path(session: Session, path: str):
    with pytest.raises(TrezorFailure, match="Forbidden key path"):
        asi.get_address(session, parse_path(path), show_display=True)


def test_other_coin_type_rejected_even_with_prompt(session: Session):
    device.apply_settings(
        session, safety_checks=messages.SafetyCheckLevel.PromptTemporarily
    )
    with pytest.raises(TrezorFailure, match="Forbidden key path"):
        asi.get_address(session, parse_path("m/44h/60h/0h/0/0"), show_display=True)


def test_nonstandard_path_with_prompt_shows_warning(session: Session):
    device.apply_settings(
        session, safety_checks=messages.SafetyCheckLevel.PromptTemporarily
    )
    vector = next(
        v for v in VECTORS["addresses"] if v["derivation_path"] == "m/44'/9998'/0'/0/1"
    )
    with session.test_ctx as client:
        # On delizia/eckhart the warning's default action is cancel.
        client.set_input_flow(InputFlowConfirmAllWarnings(client).get())
        client.set_expected_responses(
            [
                messages.ButtonRequest(
                    code=messages.ButtonRequestType.UnknownDerivationPath
                ),
                messages.AsiAddress,
            ]
        )
        address = asi.get_address(
            session, parse_path(vector["derivation_path"]), show_display=False
        )
    assert address == vector["uncompressed_address"]


def test_get_address_cancel(session: Session):
    def input_flow():
        yield
        session.cancel()

    with pytest.raises(Cancelled), session.test_ctx as client:
        client.set_input_flow(input_flow)
        asi.get_address(session, parse_path(asi.DEFAULT_BIP32_PATH), show_display=True)
