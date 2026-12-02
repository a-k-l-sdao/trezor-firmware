# ASI Chain support for Trezor firmware — work area

Status: **Phase A done; Phase B (firmware app, host library/CLI, tests on every Core model
emulator) done; CI workflow added; public testnet E2E passed (emulator-signed transfer finalized, 2026-12-02).
Unaudited prototype — nothing here is production ready.**

This directory holds everything that would not belong in an upstream Trezor pull request:
research notes, ADRs, threat model, the conformance harness and testnet scripts. Firmware
changes live in the normal upstream locations and are tracked on the `asi-chain` branch.

## Pinned revisions

| Component | Revision | How it was obtained |
| --- | --- | --- |
| `trezor/trezor-firmware` (upstream base for `asi-chain`) | `28c73cb1c2655d392930bed2f8e6f95b6d511f2e` (2026-12-02) | `upstream/main` at fork time |
| Fork | `a-k-l-sdao/trezor-firmware`, branch `asi-chain` | public fork, default remote `origin` |
| `F1R3FLY-io/f1r3node-rust` (authoritative node) | `ffa56387df1980434d0cd1f7576ca8e366de1881`, branch `dev` (`v0.4.46-canary.5970-40-gffa56387d`, 2026-12-02) | reference branch chosen by the operator; previously `master@25d76c9`, vectors identical |
| `F1R3FLY-io/rholang-rs` (parser, as pinned by the node) | `3487b7e68ecadced76ab3e3d8c0881b2ef5b2661` | node workspace `Cargo.toml` |
| `asi-alliance/asi-chain-client` | `4166a32f562c4e2a85ba10ec2d7cf16451834596` (2026-07-24) | secondary reference (`asi-main`) |
| `asi-alliance/asi-chain-wallet-sdk` | `51ba7e02676b62b1d196c0abf1b5c6994f0b876d` (2026-11-27) | secondary reference |
| `asi-alliance/asi-chain-wallet-cli` | `cd5d37ce651119c39de58e910db538729948e270` (2026-07-24) | secondary reference |

The pinned node revision is a development build. The public testnet reports build
`0.4.46-testnet.20261127-7d3455afe56d` = `f1r3node-rust@7d3455afe56dfbd9fcbcd3b272379b6f40134043`;
its signing, serialization and admission code match the pin (`docs/protocol.md` §8.1).

## What exists so far

- Fork of `trezor/trezor-firmware` with `origin` → fork and `upstream` → Trezor; `gh` defaults to
  the fork. Tracking issues: [#1 testnet revision (closed)](https://github.com/a-k-l-sdao/trezor-firmware/issues/1),
  [#2 SLIP-44 placeholder](https://github.com/a-k-l-sdao/trezor-firmware/issues/2),
  [#3 testnet E2E blocker (closed)](https://github.com/a-k-l-sdao/trezor-firmware/issues/3).
- [`docs/protocol.md`](docs/protocol.md): verified protocol findings with citations.
- [`docs/adr/0001-key-path-and-signing.md`](docs/adr/0001-key-path-and-signing.md) and
  [`docs/adr/0002-upstream-path.md`](docs/adr/0002-upstream-path.md).
- [`conformance/`](conformance/README.md): Rust harness linking the pinned node crates. It emits
  `common/tests/fixtures/asi/vectors.json` (addresses, deploy digests/signatures, amount and phlo
  edges, the `ASI_TRANSFER_TEMPLATE_V1` text, HTTP deploy bodies) and verifies host/emulator
  deploy bodies with the node's own `DeployRequest::to_signed` (`cargo run -- verify <file>`).
- [`scripts/node-template-check.sh`](scripts/node-template-check.sh): runs the transfer template
  through the node's genesis, block creation and runtime on the pinned revision.

- Firmware app `core/src/apps/asi/` (messages 9300–9305 in `common/protob/messages-asi.proto`):
  `AsiGetPublicKey`, `AsiGetAddress`, `AsiSignTransfer`. The device builds the transfer term from
  `ASI_TRANSFER_TEMPLATE_V1`, serializes `DeployDataProto`, hashes with Blake2b-256 and signs
  (secp256k1, DER, low-S). Path `m/44'/9998'/account'/0/0` (placeholder coin type).
- `trezorlib.asi` and `trezorctl asi get-address | get-public-key | sign-transfer`.
- Tests: firmware unit tests (`core/tests/test_apps.asi.helpers.py`, deploy table generated from
  `vectors.json` by `scripts/gen-unit-vectors.py`), device tests (`tests/device_tests/asi/`),
  node-side verification of every emulator-signed body (`scripts/emulator-conformance.sh`).
- [`docs/threat-model.md`](docs/threat-model.md), [`docs/physical-testing.md`](docs/physical-testing.md).
- CI: [`.github/workflows/asi.yml`](../.github/workflows/asi.yml) (model matrix, conformance,
  node runtime, manual testnet E2E).
- [`scripts/testnet-e2e`](scripts/testnet-e2e): public testnet E2E (needs `ASI_TESTNET_MNEMONIC`).

## Reproduce

All firmware commands run in upstream's Nix shell; `scripts/nix-docker.sh '<cmd>'` provides it
through Docker when Nix is not installed.

```sh
cd asi/conformance && cargo run -q -- --write     # regenerate vectors (must produce no diff)
cargo run -q -- verify <deploy-requests.json>     # node verification of signed deploy bodies
asi/scripts/gen-unit-vectors.py --check           # unit-test table matches vectors.json
asi/scripts/node-template-check.sh                # template on node runtime (ASI_NODE_REV to override)
asi/scripts/test-models.sh [MODEL...]             # build emulator, unit + device tests per model
asi/scripts/emulator-conformance.sh               # node verifies emulator-signed bodies
ASI_TESTNET_MNEMONIC=... asi/scripts/testnet-e2e  # public testnet (operator key only)
```

## Test results

Emulator runs on 2026-12-02 (`asi/scripts/test-models.sh`, debuglink `test-live` builds):

| Model | Firmware unit tests | Device tests | UI fixtures |
| --- | --- | --- | --- |
| T2T1 | 12 passed | 60 passed | recorded |
| T2B1 | 12 passed | 60 passed | recorded |
| T3B1 | 12 passed | 60 passed | recorded |
| T3T1 | 12 passed | 60 passed | recorded |
| T3W1 | 12 passed | 60 passed | recorded |

Rerun 2026-12-02 after the coin-type correction (9999 → 9998, see ADR-0001); recording only
completes when every test passes. The earlier 59-test run also replayed T2T1/T2B1/T3B1 with
`--ui=test`.

Node-side checks:
- `asi-conformance verify` on the 17 emulator-signed bodies (T3W1 build, coin type 9998) and their 51 tampered copies
  (`scripts/verify-input.py`): 68/68 as expected.
- `scripts/node-template-check.sh`: passes on the `dev` pin and on the testnet commit `7d3455afe56d`.

Public testnet (2026-12-02, `scripts/testnet-e2e`, T2T1 emulator, **under the former coin type
9999**; not yet repeated on 9998): 0.001 ASI transfer signed on the emulator, accepted (HTTP 200) and finalized in block 51261, deploy ID
`304402206c8170675e4473e75462c835526f7866f8aa50a2a97661e2d64a51fd138b3b1902200b52e97e0453cf6696d6de0135ac2d616c1267b8f186c857a6bd03165ad43f05`;
balances changed by exactly one transfer plus 414,799 phlo. Details in
[`docs/testnet-log.md`](docs/testnet-log.md).

Known limitation: the label "ASI shard" is hard-coded English (no translation key exists).

## Not done yet

- Upstream workflows are not disabled on the fork: they register only after Actions runs.
- Phase C (optional).

## Local layout (outside the repo)

```
/home/snet/projects/trezor/
├── trezor-firmware/        # this checkout, branch asi-chain
├── f1r3node-rust/          # pinned node source
├── asi-chain-client/       # secondary reference
├── asi-chain-wallet-sdk/   # secondary reference
├── asi-chain-wallet/       # secondary reference
├── asi-chain-wallet-cli/   # secondary reference
├── asi-chain-explorer/     # secondary reference
├── asi-chain-faucet/       # secondary reference
└── asi-chain/              # docs/config reference
```

## Next steps

1. Decide on per-network key separation before any non-testnet `root` shard exists
   (`docs/threat-model.md` §5).
2. Replace coin type 9998 once SLIP-44 assigns one (fork issue #2).
3. Optional Phase C (arbitrary Rholang signing).
