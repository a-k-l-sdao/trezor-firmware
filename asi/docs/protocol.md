# ASI Chain protocol findings

Status: **Phase A, session 2**. This file only contains claims checked against source or a
live endpoint. Every source claim cites `repo@commit:path:line`. Anything not yet checked is
marked **UNVERIFIED**. Generated vectors live in
[`common/tests/fixtures/asi/vectors.json`](../../common/tests/fixtures/asi/vectors.json) and are
reproduced by [`asi/conformance`](../conformance/README.md).

Pinned source: `f1r3node-rust@ffa56387df1980434d0cd1f7576ca8e366de1881`
(branch `dev`, `v0.4.46-canary.5970-40-gffa56387d`, 2026-12-02; reference branch chosen by the operator). It is `master@25d76c9` plus 40 commits; none of them change a cited file except one added line in `node/src/rust/web/shared_handlers.rs` (`MixedJoinBindKinds` → `rholang_bad_term`). Vectors are byte-identical on both.
Public testnet build string: `0.4.46-testnet.20261127-7d3455afe56d` =
`f1r3node-rust@7d3455afe56dfbd9fcbcd3b272379b6f40134043`, compared with the pin in §8.1.

## 1. Keys, curve and signatures

- Curve is secp256k1. Public keys on the wire are **uncompressed, 65 bytes** (`0x04 || X || Y`).
  The node rejects any other length. `f1r3node-rust@ffa5638:crypto/src/rust/public_key.rs:23-32`
  (`public key must be a 65-byte uncompressed secp256k1 key (0x04-prefixed)`), length constant
  `models/src/rust/validator.rs:7` (`LENGTH = 65`). Address derivation additionally requires
  exactly 65 bytes: `rholang/src/rust/interpreter/util/address_tools.rs:44-48`.
- Signature algorithm name is `"secp256k1"`. `crypto/src/rust/signatures/signatures_alg.rs:84-96`.
- Signing input is a 32-byte hash; signing uses `sign_prehash` and emits **DER** `(r, s)`.
  `crypto/src/rust/signatures/secp256k1.rs:139-158`. Verification parses DER with
  `Signature::from_der` and calls `verify_prehash`;
  `crypto/src/rust/signatures/secp256k1.rs:118-137`.
- No recovery id is produced or consumed. The wire signature is DER only.
- **Low-S is required.** The node has a regression test that rejects the `(r, n - s)` twin of a
  valid signature: `crypto/src/rust/signatures/secp256k1.rs:221-242`.
- **DER must be minimally encoded.** A padded INTEGER encoding of the same `(r, s)` is rejected:
  `crypto/src/rust/signatures/secp256k1.rs:245-268`.
- `sig_length()` in the algorithm trait returns 32, but that is a hash-length parameter, not the
  DER signature length: `crypto/src/rust/signatures/secp256k1.rs:184`.
- Signatures are deterministic (RFC 6979 through `k256`): the harness produces byte-identical
  output across runs.

The conformance harness self-test replays the vector recorded in the node's own test module
(`crypto/src/rust/signatures/secp256k1.rs:653` onward):

```
sk        54d4e576251b6c7b95af0349a5a31e583e982edeb9856a59bde14f6be5a302b3
pk        0418a6b57c4aeee6c7e19e3ea25aa5bae270eca8580ee5e59c28921df743e416a3
          16c55ed10c63b99a7c2705de0e0d3c52ad7f06144b7f6ed97d3a63b871ced6ff
digest    SHA-256("testing")
signature 304402207de566f205c191ef2df7c982f9aa41ed5d5df6651692540a3114be81cd280b97
          02203bcb8a9a30a0301c99a7f2826014652fc71e1369ddadcd5336c86c2533815f8c
```

## 2. Deploy wire format

`DeployDataProto` (`casper.deploy`): `models/src/main/protobuf/CasperMessage.proto:364-378`.

| Field | Proto type / number | Notes |
| --- | --- | --- |
| `deployer` | `bytes` 1 | 65-byte uncompressed public key |
| `term` | `string` 2 | Rholang source |
| `timestamp` | `int64` 3 | milliseconds |
| `sig` | `bytes` 4 | DER signature |
| `sigAlgorithm` | `string` 5 | `"secp256k1"` |
| `phloPrice` | `bytes` 15 | 32-byte big-endian unsigned integer |
| `phloLimit` | `int64` 8 | phlogiston limit |
| `validAfterBlockNumber` | `int64` 10 | validity/freshness window |
| `shardId` | `string` 11 | replay protection across shards |
| `language` | `string` 12 | present in proto but not set by the Rust model |
| `expirationTimestamp` | `int64` 13 | milliseconds; `0` means no expiration |
| `parameters` | repeated 14 | named deploy parameters |

- `phloPrice` is **not** an integer on the wire. It is a 32-byte big-endian unsigned value in
  `[0, 2^256 - 1]`: `shared/src/rust/token_amount.rs:7-8,29-45`. JSON accepts it only as a
  canonical decimal **string**: `docs/node/api-reference.md:100`.
- `DeployData::total_phlo_charge = phloLimit * phloPrice` as arbitrary precision, and
  `validate_amounts` rejects negative `phloLimit` and a total above `2^256 - 1`:
  `models/src/rust/casper/protocol/casper_message.rs:1480-1490`.
- `phloPrice = 0` is representable, and its 32 zero bytes are still emitted:
  `shared/src/rust/token_amount.rs:29-45`, vector `phlo-price-zero` in the fixture.
- `expirationTimestamp == 0` is decoded to `None` (no expiration):
  `models/src/rust/casper/protocol/casper_message.rs:1523-1528`.
- Deploy identity is the signature: `DeployId { bytes sig = 1; }`
  `models/src/main/protobuf/RhoTypes.proto:580-582`; admission uses `deploy.sig.to_vec()` as
  the ID, e.g. `casper/src/rust/engine/multi_parent_casper/block_admission.rs:54`. The low-S
  rule exists specifically to make a second valid signature for the same deploy impossible
  (`crypto/src/rust/signatures/secp256k1.rs:220-224`). The stale comment "deploys are uniquely
  keyed by `user`, `timestamp`" above `DeployDataProto` still says otherwise
  (`models/src/main/protobuf/CasperMessage.proto:360-363`); the code and the low-S test win.

## 3. What exactly is signed

For `secp256k1`, the signed digest is:

```
digest = Blake2b-256( protobuf_encode( DeployDataProto_without_deployer_sig_sigAlgorithm ) )
```

- `Signed::create` encodes `data.to_message()` and then hashes it:
  `crypto/src/rust/signatures/signed.rs:28-45`.
- For a deploy, `to_message()` returns `_to_proto`, which fills `term`, `timestamp`,
  `phlo_price` (32-byte wire form), `phlo_limit`, `valid_after_block_number`, `shard_id`,
  `expiration_timestamp` and `parameters`, and leaves `deployer`, `sig` and `sig_algorithm`
  empty through `..Default::default()`:
  `models/src/rust/casper/protocol/casper_message.rs:1474-1477,1565-1585`.
- `signature_hash` uses `Blake2b256` for `"secp256k1"`:
  `crypto/src/rust/signatures/signed.rs:101-116`.
- Verification recomputes the same digest from `DeployData` alone and verifies with `pk`:
  `crypto/src/rust/signatures/signed.rs:95-99`; HTTP path
  `models/src/rust/deploy_request.rs:47-65`.
- Because `deployer`, `sig` and `sigAlgorithm` are not in the preimage, the signer key is bound
  by verification but the algorithm name is not. Changing `sigAlgorithm` changes which verifier
  runs; changing `deployer` changes the verifying key. Keep both fixed to `"secp256k1"` and the
  derived key.
- `create_unbound` appends the public key to the preimage, but that is only for exploratory
  (read-only) deploys and deliberately fails normal verification:
  `crypto/src/rust/signatures/signed.rs:61-75`.

**Field order on the wire.** `prost` encodes fields in ascending tag order, so the digest
preimage is `2, 3, 8, 10, 11, 13, 14*, 15`, where `*` marks a repeated field. Proto3 omits
zero-valued scalar fields and empty strings/bytes, but `phloPrice` is `bytes` and is always
written as 32 bytes, so tag 15 is always present. Confirmed by the fixture: `expiration-set`
encodes `2,3,8,10,11,13,15`, while the default vectors encode `2,3,8,10,11,15`.

### Resolved conflict: which ASI serializer is current

- `asi-chain-wallet-sdk@51ba7e0` signs the node's `DeployDataProto`. The Rust profile writes
  tags `2,3,8,10,11,15` with `phloPrice` as 32 bytes
  (`asi-chain-wallet-sdk@51ba7e0:src/services/Signer/index.ts:65-88`) and is selected for Rust
  nodes (`.../src/domains/NodeApiAdapter/Rust/index.ts:51-56`). Its writer omits zero-valued
  scalars and empty strings/bytes
  (`.../src/domains/BinaryWriter/index.ts:29-59`), and `bigIntToBuffer` pads to 32 bytes
  (`.../src/utils/codec/index.ts:92-98`).
- `asi-alliance/asi-chain-client@4166a32` instead signs
  `Blake2b-256(term_bytes || timestamp_le_bytes)`
  (`asi-chain-client@4166a32:src/signing.rs:20-45`, call site `src/http_client.rs:326-355`) and
  sends a 64-byte key without the `0x04` prefix (`src/http_client.rs:333-337`). That does not
  match the node. **`asi-chain-client` is stale; do not copy its digest.**
- The harness reproduces the node's digest and signature end-to-end
  (`common/tests/fixtures/asi/vectors.json`, every `deploys[]` entry has
  `signature_verified_by_node_code: true`), which settles the question against
  `f1r3node-rust@ffa5638`.
- `asi-chain-wallet-sdk` also has a legacy serializer that writes the deprecated `int64`
  `phloPrice` at field 7 (`.../src/services/Signer/index.ts:20,50-63`). Field 7 is `reserved`
  in the pinned proto and **must never be written**. The Rust profile does not use it.

## 4. Address derivation

Source: `f1r3node-rust@ffa5638:rholang/src/rust/interpreter/util/vault_address.rs:14-20` and
`.../address_tools.rs:11-76`.

```
prefix   = hex("000000" + "00")            # 4 zero bytes (COIN_ID 000000, VERSION 00)
eth_addr = last 20 bytes of Keccak-256(public_key[1..65])
key_hash = Keccak-256(eth_addr)                                  # 32 bytes
payload  = prefix || key_hash                                    # 36 bytes
checksum = Blake2b-256(payload)[0..4]                            # 4 bytes
address  = Base58(payload || checksum)                           # 40 bytes input
```

- `from_public_key` requires the 65-byte uncompressed key and performs the two Keccak steps:
  `rholang/src/rust/interpreter/util/address_tools.rs:44-53`.
- `from_eth_address` hashes the 20-byte Ethereum-style address again, builds the payload,
  and takes the first 4 bytes of Blake2b-256 as checksum:
  `rholang/src/rust/interpreter/util/address_tools.rs:55-76`;
  checksum function `:33-37`.
- Base58 uses the Bitcoin alphabet and preserves leading zero bytes as `'1'`:
  `rholang/src/rust/interpreter/util/base58.rs:1-35`. With a 4-zero-byte prefix, vault
  addresses begin with `1111`.
- `VaultAddress::parse` validates the prefix and checksum on input:
  `rholang/src/rust/interpreter/util/address_tools.rs:96-115`.
- The function only checks **length**, not the SEC1 prefix. A 33-byte compressed key has no
  vault address; the node's own vectors use arbitrary 65-byte strings.
  `rholang/src/rust/interpreter/util/address_tools.rs:44-48`.

Vectors reproduced by the harness (`common/tests/fixtures/asi/vectors.json`):

| Input | Address |
| --- | --- |
| node test vector, 65 × `0x00` | `1111WPpi6SB8FpNMtC9drZg3R8T1fH2BVyT52xPUXBbdKDfmskG1r` |
| node test vector, 65 × `0x11` | `1111pdZDG4MZ3eBfaipaD22VXmbFY6PW9ZdGDWdEcXZz4gGxTxgn9` |
| node test vector, 65 × `0x22` | `11112CXAkc8pV2AMHUSgHGbFkqovgyY9SRja4ZLSpRC9q7qYZx5SVc` |
| `m/44'/9998'/0'/0/0` (test mnemonic) | `1111hELB4DoD4CXoVBveqjFjmdVbEZtdoAp7YsC5aT8aJGJdoyEkW` |
| `m/44'/9998'/0'/0/1` (test mnemonic; the firmware forbids this path in strict mode) | `11112gdEDNKy6WHr5zxpeG5Twqbv71FWTo3XMtkvthyybrnkMUXqf3` |

The first three match `f1r3node-rust@ffa5638:casper/src/test/resources/VaultAddressTest.rho`
exactly.

## 5. Validity, expiration and replay

- `validAfterBlockNumber` window (`models/src/rust/deploy_window.rs:14-52`):
  - deploy is open while `validAfterBlockNumber > reference_block_number - deployLifespan`;
  - it stays includable through `validAfterBlockNumber + deployLifespan - 1`;
  - it may name at most `next_block_number + maxParentDepth`.
  These values come from `/api/status` (`deployLifespan`, `maxParentDepth`, `latestBlockNumber`):
  `docs/node/api-reference.md:159-174`.
- A closed window or a past expiration is reported as `deploy_expired`; a height beyond the
  admission horizon is `invalid_deploy_window`:
  `node/src/rust/web/shared_handlers.rs:392-400,711`.
- `expirationTimestamp` is checked as `now > expirationTimestamp`, with `0` meaning not set:
  `models/src/rust/casper/protocol/casper_message.rs:1491-1503`.
- Shard mismatch is an admission failure ("shard ID mismatch") reported as `illegal_argument`
  with HTTP 400: `node/src/rust/web/shared_handlers.rs:711`. The shard string is signed, so
  cross-shard replay requires reproducing a valid signature over a different `shardId`.
  `root` is the node's default `shard-name` (`node/src/main/resources/defaults.conf:315`), so a
  shard ID does not identify a network: two networks that both keep the default accept each
  other's deploys if heights overlap (see the threat model, §5).
- Unforgeable names created by a deploy are seeded from
  `protobuf(deployer, timestamp, validAfterBlockNumber)`; zero-valued fields are omitted by
  proto3: `models/src/rust/deploy_seed.rs:8-25`. This is why equal `(deployer, timestamp,
  validAfterBlockNumber)` cannot produce two effective deploys.
- Submitting the same signature twice is rejected with HTTP `409` and `duplicate_deploy`:
  `node/src/rust/web/shared_handlers.rs:377,712`.

## 6. Transfer term and units

Canonical current template: `asi-chain-wallet-sdk@51ba7e0:src/domains/Deploy/factory/rust.ts:32-89`.
It uses `rho:vault:system`, `findOrCreate` for source and target, `deployerAuthKey`, then
`vault!("transfer", to, amount, key, resultCh)`. The older minimal template is
`asi-chain-client@4166a32:src/vault.rs:34-75`; it is stale for signing but its call sequence is
the same. The contract side is
`f1r3node-rust@ffa5638:casper/src/main/resources/SystemVault.rho:146-166` (`findOrCreate`),
`:79-91` (`deployerAuthKey`) and `:272-286` (`transfer`).

Node-side facts:

- The vault accepts a transfer amount only in `1..2^256-1`; the source balance is capped at
  `2^256-1`:
  - `amount.toBigInt() > 0n` is enforced before transfer:
    `casper/src/main/resources/SystemVault.rho:344`.
  - add/store aborts above `2^256-1`:
    `casper/src/main/resources/NonNegativeNumber.rho:19-27,64`.
- `DeployData::validate_amounts` does **not** inspect the term, so a deploy with
  `amount = 0` passes admission and fails at execution. The harness records both outcomes
  (`deploy_amount_validation` and the `amount-0` note).
- `2^63-1` is the largest Rholang `Int`. The parser lexes `-?\d+` as a long and `-?\d+n` as a
  bigint (`rholang-rs@3487b7e:rholang-tree-sitter/grammar.js:599,603`); a decimal above
  `i64::MAX` without the `n` suffix fails to parse. The harness confirms
  `9223372036854775807` parses plainly, `9223372036854775808` only with `n`.
  The SDK implements the same rule with `MAX_INT64 = (1n << 63n) - 1n`
  (`asi-chain-wallet-sdk@51ba7e0:src/utils/constants/index.ts:25`).
- Native token is `ASI` with **18 decimals** on public testnet (live `/api/status`, §8). The old
  ASI client's `1 token = 100,000,000` dust (8 decimals) is wrong for this network:
  `asi-chain-client@4166a32:src/vault.rs:10-13`.

The firmware must compile one template with a version identifier and build it from structured
fields, never accept the term from the host.

### 6.1 Firmware template `ASI_TRANSFER_TEMPLATE_V1`

The exact text, with `{FROM}`, `{TO}` and `{AMOUNT}` as the only substitutions, is published in
`common/tests/fixtures/asi/vectors.json` (`transfer_template`) and generated by
`asi/conformance/src/main.rs` (`TRANSFER_TEMPLATE_V1`).

- Same call sequence as the SDK (`asi-chain-wallet-sdk@51ba7e0:src/domains/Deploy/factory/rust.ts:49-86`):
  `findOrCreate` on the source **and** the target, `deployerAuthKey`, then `transfer`. The SDK's
  `stdout` reporting branches are dropped: they do not affect state.
- The explicit target `findOrCreate` is kept even though, in the pinned node, `_transferTemplate`
  registers the target itself before `_deposit`
  (`f1r3node-rust@ffa5638:casper/src/main/resources/SystemVault.rho:325-334,354-361`). The testnet
  build is not the pinned revision, and the explicit call is idempotent.
- All binds in the join are linear (`<-`), so the dev-branch rule that rejects mixed bind kinds in
  a join (`MixedJoinBindKinds`) does not apply.
- Addresses are substituted without escaping: the firmware only substitutes Base58 vault
  addresses it has validated (prefix + checksum), whose alphabet contains no `"` or `\`.
- Runtime check: `asi/scripts/node-template-check.sh` runs the template through the node's own
  genesis, block creation and runtime manager (`casper` test harness) on the pinned revision and
  checks balances: 1 base unit to an unregistered vault, a second transfer to the registered
  vault, `i64::MAX+1` (BigInt literal, refused for insufficient funds, nothing moves) and `0`
  (refused, nothing moves).
  Result on `f1r3node-rust@ffa5638` (2026-12-02, phlo price 1): all four cases pass. Phlo cost was
  416,704 for 1 base unit to an unregistered vault, 218,758 for the refused `i64::MAX+1` and
  219,827 for the refused `0`. A refused transfer still charges phlo and does not fail the deploy
  (`is_failed = false`), so the device cannot tell the user a transfer "succeeded" from deploy
  inclusion alone. These costs are far below the testnet `maxPhloLimit` of 20,000,000.
  Same test on the testnet's node commit `7d3455afe56d` (2026-12-02, `ASI_NODE_REV=...
  asi/scripts/node-template-check.sh`): passes, costs 416,702 / 218,756 / 219,825 (2 phlo less
  each; cause not investigated). On the live testnet (2026-12-02) an emulator-signed transfer of
  10^15 base units to an unregistered vault cost 414,799 phlo and finalized
  (`docs/testnet-log.md`).

### 6.2 HTTP deploy body

`POST /api/deploy` takes `DeployRequest { data, deployer, signature, sigAlgorithm }`
(`f1r3node-rust@ffa5638:models/src/rust/deploy_request.rs:9-18`), where `data` is the serde form
of `DeployData`: `term`, `timestamp`, `phloPrice` (decimal string), `phloLimit`,
`validAfterBlockNumber`, `shardId` and **`expiration_timestamp`** (snake_case, no rename;
`null` for none) (`models/src/rust/casper/protocol/casper_message.rs:1451-1472`). The node checks
it with `DeployRequest::to_signed` (`deploy_request.rs:46-66`). Every deploy vector carries its
`http_request`, and `asi-conformance verify <file>` runs `to_signed` on host- or emulator-produced
bodies.

### 6.3 Second signature algorithm: `secp256k1:eth`

The node also accepts `sigAlgorithm` `"secp256k1:eth"` (alias `"secp256k1-eth"`)
(`f1r3node-rust@ffa5638:crypto/src/rust/signatures/signatures_alg.rs:88-89`), for which
`Signed::signature_hash` computes
`Keccak256("\x19Ethereum Signed Message:\n" || decimal(len) || proto)`
(`crypto/src/rust/signatures/signed.rs:101-108,122-126`). That is the Ethereum
personal-message domain. This fork never emits it: the firmware signs only `"secp256k1"`
(Blake2b-256 domain). A key that also signs Ethereum personal messages could have those
signatures accepted as ASI deploys under `secp256k1:eth`. The dedicated coin type keeps ASI keys
apart from Ethereum app keys only under strict safety checks: under Prompt, the Ethereum app
accepts `m/44'/9998'/...` after a path warning, and `EthereumSignMessage` over a
`DeployDataProto` there yields a valid `secp256k1:eth` deploy (see the threat model).

## 7. Derivation path and SLIP-44

- Current ASI wallet SDK defaults to coin type **60** (Ethereum):
  `asi-chain-wallet-sdk@51ba7e0:src/utils/constants/index.ts:5`
  (`ASI_COIN_TYPE = 60`), path shape `m/44'/coinType'/account'/change/index`
  (`.../src/domains/Bip44Path/index.ts:79-137`). Task §4 forbids coin type 60.
- SLIP-44 at `satoshilabs/slips@02e7b618deb32952acf77aceb0b6ba984c2420b5`
  (2026-11-20) has **no ASI, REV, RChain or F1R3 entry**
  (`slip-0044.md`, checked by searching the full table).
- No registered coin type exists, so this fork uses **placeholder `9998`**, clearly marked
  unregistered, until a value is assigned. `9998` is free on the table at `02e7b618` and not
  claimed by an open PR (checked 2026-12-02). The fork first used `9999`, which is registered to
  "Bitcoin God" (GOD); see the correction in ADR-0001. It must never be coin type 60. The path is
  `m/44'/9998'/account'/0/0` (`change` and `index` fixed to 0); see `asi/docs/adr/0001-key-path-and-signing.md`. Replace the
  value before any production use; see the SLIP-44 tracking issue in the fork.

## 8. Networks

### 8.1 Public testnet (verified 2026-12-02)

`GET https://rpc.testnet.asichain.io/api/status` returned HTTP 200 with:

| Field | Value |
| --- | --- |
| `version.node` | `F1r3node Rust 0.4.46 (0.4.46-testnet.20261127-7d3455afe56d)` |
| `networkId` | `ASItestnet` |
| `shardId` | `root` |
| `nativeTokenName` / `nativeTokenSymbol` | `ASI` / `ASI` |
| `nativeTokenDecimals` | `18` |
| `minPhloPrice` | `100000000000` (10^11) |
| `maxPhloLimit` | `20000000` |
| `deployLifespan` | `300` |
| `maxParentDepth` | `15` |
| `maxUserDeploysPerBlock` | `128` |
| `isReady` / `isReadOnly` | `true` / `true` |
| `latestBlockNumber` | `49627` (point-in-time) |

**Testnet node vs the pinned source.** The build suffix `7d3455afe56d` is
`F1R3FLY-io/f1r3node-rust@7d3455afe56dfbd9fcbcd3b272379b6f40134043` (2026-11-27, "fix(casper):
integrate snapshot-retired-validator"). It is not an ancestor of the `dev` pin `ffa5638`.
`git diff 7d3455afe56d ffa56387` shows no change under `models/` (DeployData, `DeployRequest`,
deploy window) and, under `crypto/`, only `ed25519.rs` and `Cargo.toml`; secp256k1 signing,
Blake2b and the deploy protobuf are identical. The Rholang normalizer differs: `dev` adds the
`MixedJoinBindKinds` rejection (`p_input_normalizer.rs`) and let/join changes; the testnet
build lacks them. The transfer template uses only linear `<-` binds, so the rejection does not
apply. The runtime template check at the testnet commit is in §6.1.

Endpoints (operator-supplied network notes, 2026-12-02; the notes give the shard as `root`, matching
`/api/status`). The firmware allowlists shard `root` and displays it as "ASI shard root"; it does not name
the network, since `root` is the node's default shard name:

- Read API: `https://rpc.testnet.asichain.io`
- Write API: `https://rpc.testnet.asichain.io/validator`
- Submit a signed deploy: `POST https://rpc.testnet.asichain.io/validator/api/deploy`
- Explorer: `https://explorer.testnet.asichain.io/`
- Indexer HTTP: `https://explorer.testnet.asichain.io/api/`
- Indexer GraphQL: `https://explorer.testnet.asichain.io/v1/graphql`
- Faucet: `https://faucet.testnet.asichain.io/`
- Wallet: `https://wallet.testnet.asichain.io`
- Bootstrap (P2P): `rnode://4cadd9886def799dae30129419dd9fbd15da5dad@bootstrap.p2p.testnet.asichain.io?protocol=40400&discovery=40404`
- Genesis block hash: `e3cffc94f51844d18eda9c60aff8f0560af0dc2fe9f100fda6aaa8f87cca39f1`

The build's commit `7d3455afe56d` is not in the local `f1r3node-rust` clone and could not be
fetched by SHA; the running node may differ from the pinned revision in unknown ways. Treat
behavioral differences as possible until a submission matches the pinned code.

### 8.2 Public DevNet (documented, unreachable from this host)

Source: https://docs.asichain.io/general/useful-links/ (fetched 2026-12-02):

- HTTP API (write + read): `http://34.196.119.4:40403`
- gRPC: `34.196.119.4:40401`
- Indexer GraphQL: `https://indexer.dev.asichain.io/v1/graphql`
- Faucet API: `https://ffyp8igwwc.execute-api.us-east-1.amazonaws.com`
- Explorer: `https://explorer.dev.asichain.io`; wallet `https://wallet.dev.asichain.io`

`GET http://34.196.119.4:40403/api/status` failed to connect from this host on 2026-12-02.
DevNet reachability, shard, token and limits are **UNVERIFIED**.

## 9. Open questions

1. ~~Exact revision of the public testnet node.~~ Resolved 2026-12-02: `7d3455afe56d` is
   fetchable by full SHA; signing, serialization and admission code match the pin (§8.1).
2. Does any other ASI component use a different derivation path at runtime (the SDK uses 60)?
3. How should the placeholder coin type be replaced once SLIP-44 assigns one, and is migration
   of derived accounts required?
4. Duplicate deploys: the pinned source answers `409 duplicate_deploy`, but on 2026-12-02 the
   public testnet answered a byte-identical resubmission of a finalized deploy with HTTP 200
   ("Success!", same deploy ID). It did **not** execute twice: balances changed by exactly one
   transfer (`docs/testnet-log.md`). Why the testnet does not answer 409 is not investigated.
5. A phlo price below the node minimum is an admission failure reported as `illegal_argument`
   (`f1r3node-rust@ffa5638:node/src/rust/web/shared_handlers.rs:711`). Whether testnet enforces
   exactly the reported `minPhloPrice`: a deploy at exactly `minPhloPrice` (10^11) was accepted
   and finalized on 2026-12-02; a deploy below it was not tried.
6. `root` is the node's default shard name, so the shard ID does not identify the testnet (§5).
   Before any mainnet: per-network key separation or a network-specific shard name.
