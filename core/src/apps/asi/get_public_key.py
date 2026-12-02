from typing import TYPE_CHECKING

from apps.common.keychain import with_slip44_keychain

from . import CURVE, PATTERN, SLIP44_ID

if TYPE_CHECKING:
    from trezor.messages import AsiGetPublicKey, AsiPublicKey

    from apps.common.keychain import Keychain


@with_slip44_keychain(PATTERN, slip44_id=SLIP44_ID, curve=CURVE)
async def get_public_key(msg: AsiGetPublicKey, keychain: Keychain) -> AsiPublicKey:
    from trezor.crypto.curve import secp256k1
    from trezor.messages import AsiPublicKey
    from trezor.ui.layouts import show_pubkey

    from apps.common import paths

    from .helpers import check_coin_type

    address_n = msg.address_n
    check_coin_type(address_n)
    await paths.validate_path(keychain, address_n)

    node = keychain.derive(address_n)
    # The node only accepts 65-byte uncompressed deployer keys.
    public_key = secp256k1.publickey(node.private_key(), False)

    if msg.show_display:
        await show_pubkey(
            public_key.hex(),
            account=paths.get_account_name("ASI", address_n, PATTERN, SLIP44_ID),
            path=paths.address_n_to_str(address_n),
        )

    return AsiPublicKey(public_key=public_key)
