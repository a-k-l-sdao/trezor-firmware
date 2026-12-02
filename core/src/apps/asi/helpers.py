from micropython import const
from typing import TYPE_CHECKING

from trezor.wire import DataError

if TYPE_CHECKING:
    from buffer_types import AnyBytes

    from apps.common.paths import Bip32Path

_HARDENED = const(0x8000_0000)
_PURPOSE_BIP44 = const(44)

INT64_MAX = const(0x7FFF_FFFF_FFFF_FFFF)
UINT256_MAX = (1 << 256) - 1
_UINT256_BYTES = const(32)

DECIMALS = const(18)
SYMBOL = "ASI"
SIG_ALGORITHM = "secp256k1"

_ADDRESS_PREFIX = b"\x00\x00\x00\x00"  # COIN_ID 000000 || VERSION 00
_ADDRESS_PAYLOAD_LEN = const(36)
_ADDRESS_CHECKSUM_LEN = const(4)
_ADDRESS_MAX_CHARS = const(64)

_SHARD_ID_MAX_LEN = const(64)

# Shard IDs compiled into the firmware with their display names. The public
# testnet uses shard "root" (asi/docs/protocol.md §8.1).
# Shards signable under strict safety checks. The device cannot tell networks
# apart: "root" is the node's default shard name (defaults.conf `shard-name`),
# used by the ASI testnet but also by any default-configured network. The UI
# therefore shows the raw shard ID and never claims a network name.
KNOWN_SHARDS = ("root",)

TEMPLATE_ID = "ASI_TRANSFER_TEMPLATE_V1"

# Must be byte-identical to `transfer_template.text` in
# common/tests/fixtures/asi/vectors.json. {FROM}, {TO} and {AMOUNT} are the
# only substitutions; a change to this text needs a new TEMPLATE_ID.
_TRANSFER_TEMPLATE_V1 = (
    "new\n"
    "  deployerId(`rho:system:deployerId`),\n"
    "  rl(`rho:registry:lookup`),\n"
    "  systemVaultCh,\n"
    "  vaultCh,\n"
    "  toVaultCh,\n"
    "  systemVaultKeyCh,\n"
    "  resultCh\n"
    "in {\n"
    "  rl!(`rho:vault:system`, *systemVaultCh) |\n"
    "  for (@(_, SystemVault) <- systemVaultCh) {\n"
    '    @SystemVault!("findOrCreate", "{FROM}", *vaultCh) |\n'
    '    @SystemVault!("findOrCreate", "{TO}", *toVaultCh) |\n'
    '    @SystemVault!("deployerAuthKey", *deployerId, *systemVaultKeyCh) |\n'
    "    for (@(true, vault) <- vaultCh; key <- systemVaultKeyCh; @(true, _) <- toVaultCh) {\n"
    '      @vault!("transfer", "{TO}", {AMOUNT}, *key, *resultCh)\n'
    "    }\n"
    "  }\n"
    "}"
)


def check_coin_type(address_n: Bip32Path) -> None:
    """Reject every path outside m/44'/<ASI coin type>', regardless of safety
    checks, so ASI never signs with another chain's keys (ADR-0001)."""
    from . import SLIP44_ID

    if (
        len(address_n) < 2
        or address_n[0] != _PURPOSE_BIP44 | _HARDENED
        or address_n[1] != SLIP44_ID | _HARDENED
    ):
        raise DataError("Forbidden key path")


def address_from_public_key(public_key: AnyBytes) -> str:
    """Vault address of a 65-byte uncompressed secp256k1 key, as
    f1r3node-rust rholang/src/rust/interpreter/util/address_tools.rs."""
    if len(public_key) != 65 or public_key[0] != 0x04:
        raise DataError("Invalid public key")
    return address_from_key_bytes(public_key)


def address_from_key_bytes(public_key: AnyBytes) -> str:
    """The node's derivation over any 65 bytes (it checks only the length)."""
    from trezor.crypto import base58
    from trezor.crypto.hashlib import sha3_256

    eth_address = sha3_256(public_key[1:], keccak=True).digest()[12:]
    key_hash = sha3_256(eth_address, keccak=True).digest()
    payload = _ADDRESS_PREFIX + key_hash
    return base58.encode(payload + _checksum(payload))


def _checksum(payload: AnyBytes) -> bytes:
    from trezor.crypto.hashlib import blake2b

    return blake2b(payload, outlen=32).digest()[:_ADDRESS_CHECKSUM_LEN]


def validate_address(address: str) -> None:
    """Accept only a canonical Base58 vault address with the ASI prefix and a
    valid Blake2b checksum."""
    from trezor.crypto import base58

    if not 0 < len(address) <= _ADDRESS_MAX_CHARS:
        raise DataError("Invalid address")
    try:
        raw = base58.decode(address)
    except ValueError:
        raise DataError("Invalid address")
    if len(raw) != _ADDRESS_PAYLOAD_LEN + _ADDRESS_CHECKSUM_LEN:
        raise DataError("Invalid address")
    payload = raw[:_ADDRESS_PAYLOAD_LEN]
    if payload[: len(_ADDRESS_PREFIX)] != _ADDRESS_PREFIX:
        raise DataError("Invalid address")
    if raw[_ADDRESS_PAYLOAD_LEN:] != _checksum(payload):
        raise DataError("Invalid address checksum")
    if base58.encode(raw) != address:
        raise DataError("Invalid address")


def decode_uint(value: AnyBytes, field: str) -> int:
    """Minimal big-endian unsigned integer of at most 32 bytes. Empty is 0."""
    if len(value) > _UINT256_BYTES:
        raise DataError(f"{field} out of range")
    if len(value) > 0 and value[0] == 0:
        raise DataError(f"{field} not minimally encoded")
    return int.from_bytes(value, "big")


def encode_uint(value: int) -> bytes:
    """Inverse of decode_uint."""
    length = 0
    remaining = value
    while remaining:
        remaining >>= 8
        length += 1
    return value.to_bytes(length, "big") if length else b""


def check_int64(value: int, field: str) -> int:
    if not 0 <= value <= INT64_MAX:
        raise DataError(f"{field} out of range")
    return value


def validate_shard_id(shard_id: str) -> None:
    if not 0 < len(shard_id) <= _SHARD_ID_MAX_LEN:
        raise DataError("Invalid shard ID")
    for c in shard_id:
        if not 0x21 <= ord(c) <= 0x7E:
            raise DataError("Invalid shard ID")


def transfer_term(from_address: str, to_address: str, amount: int) -> str:
    """Builds the transfer term from validated fields only."""
    if not 0 < amount <= UINT256_MAX:
        raise DataError("Amount out of range")
    literal = str(amount)
    if amount > INT64_MAX:
        literal += "n"  # Rholang BigInt literal
    return (
        _TRANSFER_TEMPLATE_V1.replace("{FROM}", from_address)
        .replace("{TO}", to_address)
        .replace("{AMOUNT}", literal)
    )


def _write_varint(w: bytearray, value: int) -> None:
    while value > 0x7F:
        w.append((value & 0x7F) | 0x80)
        value >>= 7
    w.append(value)


def _write_len_delimited(w: bytearray, tag: int, data: AnyBytes) -> None:
    _write_varint(w, (tag << 3) | 2)
    _write_varint(w, len(data))
    w.extend(data)


def _write_uint_field(w: bytearray, tag: int, value: int) -> None:
    if value:  # proto3 omits zero scalars
        _write_varint(w, tag << 3)
        _write_varint(w, value)


def serialize_deploy_data(
    term: str,
    timestamp: int,
    phlo_price: int,
    phlo_limit: int,
    valid_after_block_number: int,
    shard_id: str,
    expiration_timestamp: int | None,
) -> bytes:
    """Canonical DeployDataProto preimage, as the node's DeployData::_to_proto
    encodes it with prost: ascending tags, zero scalars and empty strings
    omitted, deployer/sig/sigAlgorithm absent, phloPrice always 32 bytes."""
    w = bytearray()
    if term:
        _write_len_delimited(w, 2, term.encode())
    _write_uint_field(w, 3, check_int64(timestamp, "Timestamp"))
    _write_uint_field(w, 8, check_int64(phlo_limit, "Phlo limit"))
    _write_uint_field(w, 10, check_int64(valid_after_block_number, "Block number"))
    if shard_id:
        _write_len_delimited(w, 11, shard_id.encode())
    if expiration_timestamp:
        _write_uint_field(w, 13, check_int64(expiration_timestamp, "Expiration"))
    if not 0 <= phlo_price <= UINT256_MAX:
        raise DataError("Phlo price out of range")
    _write_len_delimited(w, 15, phlo_price.to_bytes(_UINT256_BYTES, "big"))
    return bytes(w)


def deploy_digest(serialized: AnyBytes) -> bytes:
    from trezor.crypto.hashlib import blake2b

    return blake2b(serialized, outlen=32).digest()


def format_asi_amount(amount: int) -> str:
    from trezor.strings import format_amount, format_amount_unit

    return format_amount_unit(format_amount(amount, DECIMALS), SYMBOL)
