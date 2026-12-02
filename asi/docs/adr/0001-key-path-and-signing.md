# ADR-0001: Key derivation, address format, deploy signing and wire messages

- Status: **accepted (provisional)** — the coin type is a placeholder and is not safe for
  production.
- Date: 2026-12-02
- Scope: Trezor Core firmware app for ASI Chain (`f1r3node-rust`), Phase B transfers only.

## Context

ASI Chain is an account-based Rholang chain. The pinned node is
`f1r3node-rust@ffa56387df1980434d0cd1f7576ca8e366de1881` (branch `dev`, `v0.4.46-canary.5970-40-gffa56387d`). The protocol
facts are recorded with citations in [`../protocol.md`](../protocol.md); the executable vectors
are in [`common/tests/fixtures/asi/vectors.json`](../../../common/tests/fixtures/asi/vectors.json).

Three constraints shape this ADR:

1. The public ASI wallet SDK uses SLIP-44 coin type **60** (Ethereum):
   `asi-chain-wallet-sdk@51ba7e0:src/utils/constants/index.ts:5`. The task forbids coin type 60.
2. SLIP-44 at `satoshilabs/slips@02e7b618deb32952acf77aceb0b6ba984c2420b5` has no ASI, REV,
   RChain or F1R3 entry.
3. The node only signs/verifies 65-byte uncompressed secp256k1 public keys, and only those
   produce a vault address (`f1r3node-rust@ffa5638:rholang/src/rust/interpreter/util/address_tools.rs:44-48`).

## Decision

### 1. Coin type and path

- Use a **clearly labelled placeholder coin type, `9998`**, until SLIP-44 assigns one.
  The constant is `SLIP44_ID` in `core/src/apps/asi/__init__.py`, with a comment marking it as
  unregistered. The device shows the plain path `m/44'/9998'/...`; the docs, CLI help and
  changelog mark the coin type as an unregistered placeholder.
- Fixed path: **`m/44'/9998'/account'/0/0`**. The host chooses `account` (bounded); `change`
  and `index` are fixed to `0`. Any other shape is rejected before derivation. Under
  `safety_checks = Prompt`, a non-standard path may be shown with an explicit
  "non-standard path" warning, but the default is strict rejection.
- Coin type 60 and every other chain's registered coin type are rejected. There is no
  compatibility mode that silently reuses another chain's key.
- The path is derived through the upstream keychain (`apps.common.keychain`), so private keys
  never leave the device.

Why not coin type 60: two chains would derive the same private key from the same seed. A
signature produced for one could be replayed in the other's signing domain. The task forbids it
and the risk is not worth the wallet-SDK convenience.

**Correction (2026-12-02).** This ADR first chose `9999`, claiming it was unassigned. That was
wrong: `9999` is registered to "Bitcoin God" (GOD) on the SLIP-44 table, already at the cited
revision `02e7b618`, so it broke the task rule "never any other chain's coin type". The
placeholder is now `9998`. Addresses derived under `9999` (test vectors, the first testnet run)
are no longer reachable from the firmware; the device rejects `m/44'/9999'/...` as a forbidden
path (`tests/device_tests/asi/test_get_address.py`).

Why `9998`: it is unassigned on the SLIP-44 table at `02e7b618` and not claimed by any open
`satoshilabs/slips` pull request (both checked 2026-12-02), is easy to recognise as
a placeholder in logs and reviews, and is far from low-numbered registered types. It must be
replaced with the registered value before production. Registered accounts derived under `9998`
will **not** be reachable after the switch; the fork issue tracks the decision and the migration
note is part of this ADR's consequences.

### 2. Keys and addresses

- Only **uncompressed 65-byte** public keys (`0x04 || X || Y`) are used on the wire and for
  address derivation. The firmware does not expose compressed keys for ASI and does not accept
  them from the host.
- The harness still emits compressed variants and their (absent) addresses, because the task
  asks for compressed/uncompressed coverage and because the negative result is itself a
  conformance fact: a 33-byte key yields no vault address in the pinned node.
- Address derivation, as implemented by the node and reproduced by the harness:
  `prefix 0x00000000 || Keccak256(last20(Keccak256(pk[1..65])))`, checksum first 4 bytes of
  `Blake2b-256`, Base58. Addresses start with `1111`.
- The firmware validates a recipient address by recomputing the checksum and prefix; it never
  trusts the host's claim that an address is valid.

### 3. Deploy digest and signature

- The firmware builds `DeployDataProto` itself from structured fields, in ascending tag order
  (`2, 3, 8, 10, 11, 13, 14*, 15`), omitting zero scalars and empty strings/bytes, and always
  writing `phloPrice` as 32 big-endian bytes.
- `digest = Blake2b-256(protobuf_encode(DeployData))`; `deployer`, `sig` and `sigAlgorithm` are
  not in the preimage. The firmware signs the digest with secp256k1, deterministic RFC 6979,
  and emits **DER, low-S, no recovery id**.
- All crypto comes from upstream primitives (`trezor.crypto.curve.secp256k1`,
  `trezor.crypto.hashlib.blake2b`, Keccak and Base58 helpers). No new crypto library is added.
- The firmware returns the DER signature plus the exact deploy fields it signed, so the host
  submits the same bytes the device committed to.

### 4. Transfer term construction and versioning

- The firmware compiles one transfer template and builds the term from structured fields. It
  never accepts a Rholang term for a transfer.
- Template version: `ASI_TRANSFER_TEMPLATE_V1`, matching the call sequence in
  `asi-chain-wallet-sdk@51ba7e0:src/domains/Deploy/factory/rust.ts:32-89`
  (`rho:vault:system`, `findOrCreate` for source and target, `deployerAuthKey`, `transfer`).
- Amounts `> i64::MAX` are written with the Rholang `n` suffix; amounts `1..=i64::MAX` are
  written plainly. Amount `0` is rejected before UI and signing.
- If the node's vault contract changes, a new template version ships in firmware. There is no
  host-supplied template and no "unknown template" fallback in Phase B.

### 5. Phase B wire messages (IDs reserved here)

IDs are unused in `common/protob/messages.proto` at the pinned upstream commit
(`28c73cb1c2655d392930bed2f8e6f95b6d511f2e`); the highest used ID is 9209.

| ID | Message | Direction |
| --- | --- | --- |
| 9300 | `AsiGetAddress` | host → device |
| 9301 | `AsiAddress` | device → host |
| 9302 | `AsiGetPublicKey` | host → device |
| 9303 | `AsiPublicKey` | device → host |
| 9304 | `AsiSignTransfer` | host → device |
| 9305 | `AsiSignedDeploy` | device → host |

Reserved for the optional Phase C (arbitrary Rholang, off by default): `9310 AsiSignDeploy`,
`9311 AsiDeploySignature`. They are not implemented in Phase B and must not be registered as
available until Phase C is enabled.

### 6. Supported models

- Every retail Trezor Core model that the pinned commit builds: **T2T1, T2B1, T3B1, T3T1,
  T3W1**. The model enum and per-model configs are authoritative:
  `core/embed/xtask/src/model.rs:14-32`, `core/embed/models/<MODEL>/model.toml`.
- `D001`–`D003` are discovery boards and `T3T2` is a devkit (`core/embed/models/T3T2/model.toml:2`
  `default_board = "devkit"`); they are not milestone-1 targets.
- Trezor Model One (legacy C firmware) is **excluded**; supporting it is a separate project and
  would not share this app.
- Development and testing are **emulator only**. This ADR does not authorize flashing or
  touching a physical device.

## Consequences

- **Migration risk:** replacing `9998` with the registered coin type changes every derived
  address. No production funds may be held under the placeholder. This is acceptable only
  because the work is an unaudited prototype.
- **Wallet interoperability:** no current ASI wallet can import a seed and see the same
  addresses, because they use coin type 60. The ADR records this as intentional. A future
  migration tool would need to derive under both paths and move funds explicitly.
- **No compressed keys:** some host libraries default to compressed SEC1 keys. The host
  interface must require uncompressed keys; the firmware rejects 33-byte keys.
- **Node drift:** the testnet build (`0.4.46-testnet.20261127-7d3455afe56d`) is not the pinned
  commit. The template version and digest logic are covered by vectors, but a testnet change in
  the vault contract would require a new template version.
- **Core model coverage:** T3W1 requires the Tropic model server on the emulator; CI must start
  it per the upstream instructions.

## Alternatives considered

1. **Coin type 60 (wallet-SDK compatible).** Rejected: explicitly forbidden, cross-chain key
   reuse, and it would hide the incompatibility instead of documenting it.
2. **A low unassigned number such as 1 (SLIP-44 "Testnet").** Rejected: it collides with the
   convention for testnet keys of other chains and is not obviously a placeholder in review.
3. **BIP-44 with a custom purpose (e.g. `m/44'/...` replaced by a vendor purpose).** Rejected:
   the task fixes the schema to `m/44'/<coin>'/<account>'/0/0`; a custom purpose would be a
   larger deviation and harder for upstream reviewers to reason about.
4. **Compressed public keys.** Rejected: the node derives no vault address from a 33-byte key.
5. **Signing a host-provided term (blind signing).** Rejected for Phase B: it defeats clear
   signing. Phase C is a separate, gated message type.
