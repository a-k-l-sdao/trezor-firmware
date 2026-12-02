from typing import TYPE_CHECKING

from apps.common.keychain import with_slip44_keychain

from . import CURVE, PATTERN, SLIP44_ID

if TYPE_CHECKING:
    from trezor.messages import AsiSignedDeploy, AsiSignTransfer

    from apps.common.keychain import Keychain


@with_slip44_keychain(PATTERN, slip44_id=SLIP44_ID, curve=CURVE)
async def sign_transfer(msg: AsiSignTransfer, keychain: Keychain) -> AsiSignedDeploy:
    from trezor import TR
    from trezor.crypto import der
    from trezor.crypto.curve import secp256k1
    from trezor.messages import AsiSignedDeploy
    from trezor.ui.layouts import show_continue_in_app
    from trezor.wire import DataError

    from apps.common import paths, safety_checks

    from . import helpers, layout

    address_n = msg.address_n
    helpers.check_coin_type(address_n)

    # Validate every field before any UI is shown.
    helpers.validate_shard_id(msg.shard_id)
    network_name = helpers.NETWORKS.get(msg.shard_id)
    if network_name is None and safety_checks.is_strict():
        raise DataError("Unknown shard ID")

    helpers.validate_address(msg.to)
    amount = helpers.decode_uint(msg.amount, "Amount")
    if amount == 0:
        raise DataError("Amount must be positive")
    phlo_price = helpers.decode_uint(msg.phlo_price, "Phlo price")
    phlo_limit = helpers.check_int64(msg.phlo_limit, "Phlo limit")
    timestamp = helpers.check_int64(msg.timestamp, "Timestamp")
    valid_after = helpers.check_int64(msg.valid_after_block_number, "Block number")
    expiration = msg.expiration_timestamp
    if expiration is not None:
        helpers.check_int64(expiration, "Expiration")
        if expiration <= timestamp:
            raise DataError("Expiration must be after timestamp")
    max_fee = phlo_price * phlo_limit
    if max_fee > helpers.UINT256_MAX:
        raise DataError("Maximum fee out of range")

    await paths.validate_path(keychain, address_n)

    node = keychain.derive(address_n)
    public_key = secp256k1.publickey(node.private_key(), False)
    sender = helpers.address_from_public_key(public_key)

    term = helpers.transfer_term(sender, msg.to, amount)
    serialized = helpers.serialize_deploy_data(
        term, timestamp, phlo_price, phlo_limit, valid_after, msg.shard_id, expiration
    )
    digest = helpers.deploy_digest(serialized)

    if network_name is None:
        await layout.confirm_unknown_shard(msg.shard_id)
    await layout.confirm_transfer(
        network_name or msg.shard_id,
        sender,
        msg.to,
        amount,
        max_fee,
        paths.address_n_to_str(address_n),
        bool(msg.chunkify),
    )

    # RFC 6979 nonce; trezor-crypto normalizes s to the lower half of the order.
    signature = der.encode_signature(secp256k1.sign(node.private_key(), digest, False))

    show_continue_in_app(TR.send__transaction_signed)
    return AsiSignedDeploy(
        signature=signature,
        deployer=public_key,
        sig_algorithm=helpers.SIG_ALGORITHM,
        term=term,
        timestamp=timestamp,
        phlo_price=helpers.encode_uint(phlo_price),
        phlo_limit=phlo_limit,
        valid_after_block_number=valid_after,
        shard_id=msg.shard_id,
        expiration_timestamp=expiration,
        template_id=helpers.TEMPLATE_ID,
    )
