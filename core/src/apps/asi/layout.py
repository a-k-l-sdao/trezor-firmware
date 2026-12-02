from trezor import TR
from trezor.enums import ButtonRequestType


async def confirm_unknown_shard(shard_id: str) -> None:
    from trezor.ui.layouts import show_warning

    # Reached only with safety checks set to prompt. The raw shard ID is shown
    # so the user can compare it with the network they intend to use.
    await show_warning(
        "asi_unknown_shard",
        f"{TR.words__unknown} {TR.words__network}",
        subheader=shard_id,
        br_code=ButtonRequestType.Warning,
    )


async def confirm_transfer(
    network: str,
    sender: str,
    recipient: str,
    amount: int,
    max_fee: int,
    path: str,
    chunkify: bool,
) -> None:
    from trezor.ui.layouts import confirm_output, confirm_properties, confirm_total

    from .helpers import format_asi_amount

    await confirm_properties(
        "asi_network_sender",
        TR.words__network,
        (
            (TR.words__network, network, False),
            (TR.send__send_from, sender, True),
        ),
        br_code=ButtonRequestType.SignTx,
    )
    await confirm_output(recipient, format_asi_amount(amount), chunkify=chunkify)
    await confirm_total(
        format_asi_amount(amount + max_fee),
        format_asi_amount(max_fee),
        fee_label=TR.send__maximum_fee,
        account_items=((TR.address_details__derivation_path, path, True),),
    )
