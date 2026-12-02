# Threat model — ASI Chain app (Phase B: transfers)

Status: **unaudited prototype.** Nothing here is production ready. This document lists threats,
the mitigations in the code, and the tests that cover them. Anything without a covering test
is marked **residual risk**.

Scope: `core/src/apps/asi/` (firmware), `python/src/trezorlib/asi.py` (host library), against
`f1r3node-rust@ffa56387` (see [`protocol.md`](protocol.md)). Phase C (arbitrary Rholang) is out
of scope; it gets its own entry when it is built.

Attacker model: the host (computer, wallet software, USB link) is fully compromised and can
send any message, in any order, with any field values. The device, its display and buttons are
trusted. The user reads every screen the device shows, but only what it shows.

Test references:
- `unit:` = `core/tests/test_apps.asi.helpers.py`
- `device:` = `tests/device_tests/asi/`
- `node:` = `asi/conformance` (harness, `verify`, `node-runtime/`)

## 1. Host tampering with fields

**Threat.** The host changes the recipient, amount, fee, shard, or the Rholang code.

**Mitigation.**
- The host sends only structured fields (`AsiSignTransfer`). The firmware builds the Rholang term
  from `ASI_TRANSFER_TEMPLATE_V1`, compiled into `apps/asi/helpers.py`. There is no message
  field for a term.
- The firmware serializes `DeployDataProto` and computes the Blake2b-256 digest itself, then
  signs only that digest.
- Every field that moves value is shown: recipient, amount, maximum fee and network.
- The device returns exactly the fields it signed (`AsiSignedDeploy`). Any change by the host
  after signing breaks the signature.

**Tests.**
- `device: test_sign_transfer_matches_node`: term, signature and the full HTTP body are
  byte-identical to node-generated vectors.
- `node: verify` rejects tampered copies of every emulator-signed body (`<vector>/tampered-shard`,
  `/tampered-amount`, `/tampered-phlo-limit`, built by `asi/scripts/verify-input.py`).
- `asi/scripts/emulator-conformance.sh`: the node accepts the emulator's bodies.

## 2. Address substitution

**Threat.** The host shows the user one recipient and asks the device to pay another. Or it
claims a foreign address is the user's own.

**Mitigation.**
- The recipient is shown in full on the device (`confirm_output`, paginated, optional
  `chunkify`).
- The address is validated: Base58 alphabet, 40 decoded bytes, `00000000` prefix, Blake2b-256
  checksum, and canonical re-encoding.
- The sender address is derived on the device and shown on a mandatory screen.
- `AsiGetAddress` with `show_display` lets the user verify their own address on the device.
  The address MAC (SLIP-24 namespace) lets the host recognise device-shown addresses.

**Tests.**
- `unit: test_validate_address_rejects`.
- `device: test_sign_transfer_rejected_before_ui`: checksum, alphabet and length cases.
- `device: test_get_address`.

**Residual risk.** A visually similar recipient: Base58 vault addresses all start with `1111`,
so the user must compare the full string.

## 3. Path abuse and cross-coin key reuse

**Threat.** The host asks the ASI app to sign with another chain's key (for example coin type
60), or with a hidden non-standard path.

**Mitigation.**
- `helpers.check_coin_type` rejects every path not under `m/44'/9998'`, whatever the safety
  checks setting. This is stricter than upstream's generic handling, and intended (ADR-0001).
- Inside `m/44'/9998'`, the keychain schema `m/44'/coin_type'/account'/0/0` (account 0–100)
  applies:
  - Strict safety checks reject anything else with "Forbidden key path".
  - Prompt mode shows upstream's non-standard-path warning (`confirm_path_warning`).

**Tests.**
- `device: test_forbidden_path`: coin types 60 and 195, purpose 49, index 1, account 101 and
  short paths.
- `device: test_other_coin_type_rejected_even_with_prompt`.
- `device: test_nonstandard_path_with_prompt_shows_warning`.
- `unit: test_coin_type`.

**Residual risk.**
- `9998` is an unregistered placeholder ([issue #2](https://github.com/a-k-l-sdao/trezor-firmware/issues/2)).
- Other Trezor apps can still derive `m/44'/9998'/…` keys under prompt mode (see §4).

## 4. Cross-protocol signing

**Threat.** A signature produced in another signing domain, by this or another Trezor app, is
accepted as an ASI deploy, or the reverse.

**Analysis.**
- ASI deploys with `sigAlgorithm = "secp256k1"` sign `Blake2b-256(DeployDataProto)`. No other
  Trezor app signs a raw Blake2b-256 digest of attacker-chosen bytes with a secp256k1 key under
  `m/44'/9998'`.
- The node also accepts `sigAlgorithm = "secp256k1:eth"` (alias `secp256k1-eth`). That
  algorithm verifies `Keccak256("\x19Ethereum Signed Message:\n" || len || DeployDataProto)`
  (`crypto/src/rust/signatures/signatures_alg.rs:88-89`, `signed.rs:101-108,122-126`). This is
  the **Ethereum personal-message domain**, the same hash Trezor's Ethereum app signs for
  `EthereumSignMessage`.

**Mitigation.**
- The ASI app only ever emits `"secp256k1"`. The ASI key lives under coin type 9998, which the
  Ethereum app refuses in strict mode, so a default-configured device cannot be tricked into an
  `secp256k1:eth` signature with an ASI key. Without a network definition for slip44 9998, the
  Ethereum keychain falls back to coin types `(60, 1)`
  (`core/src/apps/ethereum/keychain.py:107-122`). That changes if a Trezor-signed Ethereum
  network definition ever carries slip44 9998, which is one more reason the placeholder must be
  replaced.
- Changing `sigAlgorithm` on an ASI signature does not help an attacker: the node then
  recomputes a different hash and verification fails.

**Residual risk (important).**
- With safety checks set to prompt, the Ethereum app will sign a personal message at
  `m/44'/9998'/0'/0/0` after a non-standard-path warning. A host could present a serialized
  `DeployDataProto` (a transfer out of the ASI vault) as an "Ethereum message". The node would
  accept it as an ASI deploy under `secp256k1:eth`.
- The ASI app cannot prevent this. The mitigations are strict mode (the default) and user
  attention to the path warning.
- Not covered by a test.

## 5. Cross-shard and cross-network replay

**Threat.** A deploy signed for one network is submitted to another.

**Mitigation.**
- `shardId` is in the signed preimage, so the node rejects a shard mismatch.
- The firmware has a shard allowlist (`KNOWN_SHARDS = ("root",)`). Unknown shards fail in strict
  mode; prompt mode shows a warning whose body contains the raw shard ID.
- The device shows the shard as "ASI shard <id>" and never names a network, because
  `root` is the node's default shard name (`node/src/main/resources/defaults.conf:315`).
- Shard strings must be printable ASCII, 1–64 characters.

**Tests.**
- `device: test_sign_transfer_rejected_before_ui` (`mainnet`, empty, too long, embedded space).
- `device: test_unknown_shard_with_prompt_shows_raw_shard`.
- `node: verify <vector>/tampered-shard` (`asi/scripts/verify-input.py`).

**Residual risk (important).**
- The public testnet's shard ID is the generic `root`.
- Nothing in the signed preimage names the network (`networkId` is not signed). Any other
  network that also uses shard `root` (a devnet, or a future mainnet) would accept a testnet
  deploy signed by the same key, if that key has funds there.
- A malicious host can also pick `validAfterBlockNumber` for another `root` network's height,
  since that field is signed but not shown. An honest testnet signature is replayable on
  another `root` network while both chains' heights are within the deploy lifespan window.
- Mitigation options need a decision outside this prototype (§4 requires one dedicated coin type per chain): a
  separate coin type or account per network, or a network-specific shard name on mainnet.
  Until then the coin-9998 key must hold funds on one `root` network only.

## 6. Integer truncation and overflow

**Threat.** A value wraps or is truncated between host, device and node, so the user confirms
one amount and the node executes another.

**Mitigation.**
- Amount and phlo price are minimal big-endian byte strings of at most 32 bytes. Leading zero
  bytes are rejected. Amount must be in 1..2^256-1.
- `phloLimit`, `timestamp`, `validAfterBlockNumber` and `expirationTimestamp` are `uint64` on
  the wire. The device checks them against `int64` max (2^63-1).
- Maximum fee = price × limit uses MicroPython arbitrary-precision ints and must be ≤ 2^256-1,
  the same rule as the node's `validate_amounts`.
- Amounts above `i64::MAX` use the Rholang BigInt literal (`n`), checked to parse and execute
  on the node.
- The host library uses Python `int` only. `parse_asi_amount` parses the integer and fraction
  digits as strings (no `Decimal`, no floats) and rejects signs, exponents and more than 18
  decimals.

**Tests.**
- `unit: test_decode_uint`, `test_check_int64`, `test_transfer_term_literals`,
  `test_serialize_rejects_out_of_range`.
- `device: test_sign_transfer_rejected_before_ui` (range cases).
- Vectors `amount-2^53±1`, `i64::MAX±1`, `2^256-1`, `phlo-total-overflow`.
- `node-runtime`: `i64::MAX+1` executes.

## 7. Non-canonical serialization

**Threat.** The host and node disagree on the bytes being signed, or the host chooses a
serialization the user did not see.

**Mitigation.**
- The firmware writes the proto3 encoding the node's `prost` code produces:
  - ascending tags;
  - zero scalars and empty strings omitted;
  - `phloPrice` always 32 bytes;
  - `deployer`, `sig` and `sigAlgorithm` absent.
- The node does not take signed bytes from the host. It re-derives the preimage from the
  structured `DeployData` JSON, so serialization differences cause a rejection, not a different
  transfer.

**Tests.**
- `unit: test_deploys`: the serialized bytes and digest equal the node's for 17 vectors (generated from `vectors.json` by `asi/scripts/gen-unit-vectors.py`).
- `device: test_sign_transfer_matches_node`: 17 vectors.

## 8. Signature malleability

**Threat.** A second valid signature for the same deploy creates a different deploy ID (replay
or duplicate deploys).

**Mitigation.**
- trezor-crypto normalizes `s` to the lower half (`crypto/ecdsa.c`, `ecdsa_sign_digest`).
- DER is minimally encoded (`trezor.crypto.der.encode_signature`).
- The node rejects high-S and padded DER (`secp256k1.rs` regression tests), and duplicate
  signatures with `409 duplicate_deploy`.
- RFC 6979 nonces are deterministic, and match the node's `k256` byte for byte.

**Tests.**
- `unit: test_deploys` (exact DER equality with the node's signatures).
- Harness self-test against the node's recorded vector.

## 9. Malformed and oversized protobuf messages

**Threat.** Crafted messages crash the app or bypass validation.

**Mitigation.**
- Upstream's protobuf decoder enforces types and required fields.
- The ASI app caps sizes: address ≤ 64 characters, shard ID ≤ 64, amount and price ≤ 32 bytes,
  and the path must match the schema.
- The term is built on the device and is under 1 KB.

**Tests.**
- `device: test_malformed_message` (wrong wire type), `test_missing_required_field`.
- `device: test_sign_transfer_rejected_before_ui` (oversized cases).

## 10. Memory limits on the device

**Threat.** A request exhausts RAM on the smallest-memory model.

**Mitigation.**
- No streaming and no host-controlled buffers in Phase B. The largest object is the term
  (about 750 bytes) plus its serialization.
- Bigint arithmetic is bounded at 256 bits.

**Tests.** The unit and device suites run on every Core emulator (`asi/scripts/test-models.sh`).

**Residual risk.** Emulator heap is not identical to hardware (see
[`physical-testing.md`](physical-testing.md)).

## 11. Misleading confirmation screens

**Threat.** The screens hide or misstate what is signed.

**Mitigation.**
- Screens show:
  - "ASI shard <id>" (plus a warning first if the shard is not allowlisted) and sender address,
    on a mandatory screen;
  - recipient address and amount in ASI with exact 18 decimals (`format_amount`, trailing zeros
    trimmed, never rounded);
  - maximum fee and a total of amount + maximum fee;
  - the derivation path (in the summary details).
- All validation runs before the first screen, so a rejected request never shows a screen.

**Tests.**
- `device: test_sign_transfer_rejected_before_ui` (expects `Failure` with no `ButtonRequest`).
- `unit: test_format_amount`.

**Fields signed but not shown, and why:**
- `timestamp`, `validAfterBlockNumber` and `expirationTimestamp` only limit when the deploy is
  valid. They cannot redirect funds or raise the cost.
  - An attacker can make the deploy expire early (the transfer just doesn't happen).
  - Choosing a block number outside the admission window makes the node reject it.
  - The deploy ID is the signature, and the node refuses duplicates, so a signed deploy can be
    included at most once.
  - The expiration must be later than the timestamp (checked).

**Residual risks.**
- A vault transfer that fails at runtime (insufficient funds, amount 0 blocked earlier) still
  consumes phlo and the deploy is *not* marked failed (measured in `node-runtime`). Hosts must
  check the transfer result, not just inclusion.
- The "total" shown is an upper bound: amount + maximum fee. The actual fee is usually much
  lower.

## 12. Template drift against the node

**Threat.** The node's vault contract changes, so the compiled-in template stops working, or
does something different.

**Mitigation.**
- The template is versioned (`ASI_TRANSFER_TEMPLATE_V1`). A change ships as a new version.
- The template calls only stable public contract methods (`findOrCreate`, `deployerAuthKey`,
  `transfer`), and registers the target explicitly instead of relying on newer
  `_transferTemplate` behaviour.
- `asi/scripts/node-template-check.sh` runs the template on the pinned node: 1 unit to a new
  vault, a repeat transfer, `i64::MAX+1`, and 0.

**Residual risk.** The testnet runs `f1r3node-rust@7d3455afe56d`, not the `dev` pin. The template
check passes on that commit too (`protocol.md` §6.1; [issue #1](https://github.com/a-k-l-sdao/trezor-firmware/issues/1),
closed), and an emulator-signed transfer finalized on the live testnet on 2026-12-02 (`testnet-log.md`).

## Summary of residual risks

| # | Risk | Severity |
| --- | --- | --- |
| 4 | `secp256k1:eth` lets an Ethereum-app personal message at an ASI path become an ASI deploy (prompt mode only) | important |
| 5 | Shard `root` is generic; the signed preimage has no network ID | important |
| 3 | Coin type 9998 is an unregistered placeholder | important (before production) |
| 12 | Template proven on the live testnet once (one amount, one recipient state) | low |
| 11 | Runtime transfer failures still charge phlo and do not fail the deploy | low (host UX) |
| 10 | Emulator vs hardware memory | low |
