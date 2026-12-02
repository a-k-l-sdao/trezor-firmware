# ASI Chain protocol findings

Status: **partial, session 1**. This file only contains claims checked against source. Every
claim cites `repo@commit:path:line`. Anything not yet checked is marked **UNVERIFIED**.

Pinned source: `f1r3node-rust@25d76c9045f6a2734850ea53cbbf9b3858f3f81f`
(`v0.4.46-canary.5970`, default branch `master`, 2026-12-02).
The revision running on public DevNet is **UNVERIFIED**.

## 1. Keys, curve and signatures

- Curve is secp256k1. Public keys on the wire are **uncompressed, 65 bytes** (`0x04 || X || Y`).
  The node rejects any other length. `f1r3node-rust@25d76c9:crypto/src/rust/public_key.rs:23-32`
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
  `models/src/rust/casper/protocol/casper_message.rs:1480-1489`.
- `phloPrice = 0` is representable: the Rust type allows zero `TokenAmount`
  (`shared/src/rust/token_amount.rs:27-28`).
- `expirationTimestamp == 0` is decoded to `None` (no expiration):
  `models/src/rust/casper/protocol/casper_message.rs:1523-1528`.
- Deploy identity is the signature: `DeployId { bytes sig = 1; }`
  `models/src/main/protobuf/RhoTypes.proto:580-582`. The low-S rule exists specifically to make
  a second valid signature for the same deploy impossible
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
  `models/src/rust/casper/protocol/casper_message.rs:1474-1477,1565-1584`.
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

### Conflict: existing ASI client signing code

`asi-alliance/asi-chain-client@4166a32:src/signing.rs:20-45` signs
`Blake2b-256(data || timestamp.to_le_bytes())` over the term bytes, and
`src/http_client.rs:326-355` passes `term.as_bytes()` plus the timestamp. This does **not**
match the node's digest above (`blake2b256(protobuf(DeployData))`). That client also sends a
64-byte public key without the `0x04` prefix (`src/http_client.rs:333-337`), while the node's
verifier expects SEC1 33/65-byte input (`crypto/src/rust/signatures/secp256k1.rs:130`).

Conclusion: **UNVERIFIED which code the DevNet accepts.** Possible explanations are that the
client targets a different node generation, is stale, or the HTTP layer transforms the request
elsewhere. This must be settled by Phase A against the pinned node's own verification code and,
later, by a DevNet submission. Do not copy the client's digest construction into firmware.

## 4. Address derivation

Source: `f1r3node-rust@25d76c9:rholang/src/rust/interpreter/util/vault_address.rs:14-20` and
`.../address_tools.rs:11-76`.

```
prefix   = hex("000000" + "00")            # 4 zero bytes (COIN_ID 000000, VERSION 00)
eth_addr = last 40 hex chars of Keccak-256(public_key[1..65])   # 20 bytes
key_hash = Keccak-256(eth_addr_bytes)                            # 32 bytes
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
  addresses begin with `1111` (secondary confirmation:
  `asi-chain-client@4166a32:src/vault.rs:100-102`).
- `VaultAddress::parse` validates the prefix and checksum on input:
  `rholang/src/rust/interpreter/util/address_tools.rs:96-115`.
- Uncompressed keys are the only supported form; no compressed variant is accepted by this path
  (`address_tools.rs:45-48`). The task's "compressed and uncompressed" vectors therefore need
  an explicit decision: **compressed public keys produce no vault address in this node.**

A concrete vector still needs to be generated from the pinned code (Phase A).

## 5. Validity, expiration and replay

- `validAfterBlockNumber` window (`models/src/rust/deploy_window.rs:14-52`):
  - deploy is open while `validAfterBlockNumber > reference_block_number - deployLifespan`;
  - it stays includable through `validAfterBlockNumber + deployLifespan - 1`;
  - it may name at most `next_block_number + maxParentDepth`.
  These values come from `/api/status` (`deployLifespan`, `maxParentDepth`, `latestBlockNumber`):
  `docs/node/api-reference.md:159-174`.
- A closed window or a past expiration is reported as `deploy_expired`; a height beyond the
  admission horizon is `invalid_deploy_window`:
  `docs/rnode-api/rnode-openapi.json:709`.
- `expirationTimestamp` is checked as `now > expirationTimestamp`, with `0` meaning not set:
  `models/src/rust/casper/protocol/casper_message.rs:1491-1503`.
- Shard mismatch is an admission failure ("shard ID mismatch"):
  `docs/rnode-api/rnode-openapi.json:709`. The shard string is signed, so cross-shard replay
  requires reproducing a valid signature over a different `shardId`.
- Unforgeable names created by a deploy are seeded from
  `protobuf(deployer, timestamp, validAfterBlockNumber)`; zero-valued fields are omitted by
  proto3: `models/src/rust/deploy_seed.rs:8-25`. This is why equal `(deployer, timestamp,
  validAfterBlockNumber)` cannot produce two effective deploys.
- Duplicate submission behaviour (same signature twice) is **UNVERIFIED**; it must be measured
  on DevNet and recorded, not inferred.

## 6. Transfer term and units

Two current ASI templates exist:

- `asi-chain-client@4166a32:src/vault.rs:34-75`: minimal template using
  `rho:vault:system`, `findOrCreate`, `deployerAuthKey`, then `vault!("transfer", to, amount, key, resultCh)`.
- `asi-chain-wallet-sdk@51ba7e0:src/domains/Deploy/factory/rust.ts:32-89`: same calls plus
  `rho:io:stdout`, a result match and logging. It writes amounts `> i64::MAX` with the Rholang
  `n` suffix (`:47-48`), i.e. as a `BigInt` literal, and validates `0 < amount < 2^256`
  (`:37-44`).

Node-side facts:

- The vault accepts a transfer amount only in `1..2^256-1`; the amount may be a Rholang `Int`
  or `BigInt` and is read without loss: `docs/node/api-reference.md:106`.
- `2^63-1` is the largest Rholang `Int` (signed 64-bit); above that the term must use the
  `BigInt` literal syntax (`<decimal>n`) or the value will not parse as intended. The SDK's
  `MAX_INT64 = (1n << 63n) - 1n` and suffix logic implement this:
  `asi-chain-wallet-sdk@51ba7e0:src/utils/constants/index.ts:25`,
  `.../src/domains/Deploy/factory/rust.ts:46-48`.
- Native token decimals: the node reports `nativeTokenDecimals` from genesis
  (`docs/node/api-reference.md:141,168`). The ASI client assumes `1 token = 100,000,000 dust`
  (8 decimals): `asi-chain-client@4166a32:src/vault.rs:10-13`. The value for DevNet is
  **UNVERIFIED** until `/api/status` is read from a reachable node.

The firmware must compile one template with a version identifier and build it from structured
fields, never accept the term from the host.

## 7. Derivation path and SLIP-44

- Current ASI wallet SDK uses coin type **60** (Ethereum):
  `asi-chain-wallet-sdk@51ba7e0:src/utils/constants/index.ts:5`
  (`ASI_COIN_TYPE = 60`), with path shape `m/44'/coinType'/account'/change/index`
  (`CRYPTO_PROFILE.md:140-143`). Task §4 forbids coin type 60; this incompatibility must go in
  the ADR.
- SLIP-44 as fetched on 2026-12-02 has **no ASI, REV, RChain or F1R3 entry**
  (https://github.com/satoshilabs/slips/blob/master/slip-0044.md). A dedicated placeholder coin
  type is therefore required until one is registered.

## 8. Public DevNet (documented values)

Source: https://docs.asichain.io/general/useful-links/ (fetched 2026-12-02). These are
documentation claims, not verified by a successful request.

- HTTP API (write + read): `http://34.196.119.4:40403`
- gRPC: `34.196.119.4:40401`
- Indexer GraphQL: `https://indexer.dev.asichain.io/v1/graphql`
- Faucet API: `https://ffyp8igwwc.execute-api.us-east-1.amazonaws.com`
- Bootstrap (P2P only): `rnode://0d1312b556db1d3fa4745fd88c29f8e15095621e@54.152.57.201?protocol=40400&discovery=40404`
- Explorer: `https://explorer.dev.asichain.io`; wallet `https://wallet.dev.asichain.io`;
  faucet UI `https://faucet.dev.asichain.io`

`GET http://34.196.119.4:40403/api/status` **failed to connect** from this host on 2026-12-02
(connection refused/timeout). Reachability, `shardId`, `networkId`, `nativeTokenSymbol`,
`nativeTokenDecimals`, `minPhloPrice`, `maxPhloLimit`, `deployLifespan` and `maxParentDepth` are
therefore **UNVERIFIED** for DevNet. The docs also disagree internally on gRPC port
(`40401` in the endpoint list, `-p 40402` in an example command), so treat ports as
**UNVERIFIED** until tested.

## 9. Open questions

1. Which node revision and API does DevNet actually run? Is it this `f1r3node-rust` build, the
   Rust node image `public.ecr.aws/f6y9h6x4/asi-chain/node:latest`, or a Scala node?
2. Why does `asi-chain-client` sign `term || timestamp_le` instead of the protobuf digest?
3. Is the SDK template or the client template the current canonical transfer? Which one does
   the node's vault contract accept today?
4. What is the exact duplicate-deploy behaviour on DevNet?
5. Is `nativeTokenSymbol` `ASI`, `F1R3` or something else, and are decimals 8?
6. Does DevNet expose the HTTP JSON API (`/api/deploy`, `/api/status`) or only legacy gRPC?
7. Confirm the shard ID and whether `root` is current.
