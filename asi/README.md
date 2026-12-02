# ASI Chain support for Trezor firmware — work area

Status: **Phase A (protocol research, vectors, conformance harness) done; Phase B (firmware) not started.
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
`0.4.46-testnet.20261127-7d3455afe56d`, whose source is not available, so the testnet revision is
**UNVERIFIED** ([fork issue #1](https://github.com/a-k-l-sdao/trezor-firmware/issues/1)).

## What exists so far

- Fork of `trezor/trezor-firmware` with `origin` → fork and `upstream` → Trezor; `gh` defaults to
  the fork. Tracking issues: [#1 testnet revision](https://github.com/a-k-l-sdao/trezor-firmware/issues/1),
  [#2 SLIP-44 placeholder](https://github.com/a-k-l-sdao/trezor-firmware/issues/2).
- [`docs/protocol.md`](docs/protocol.md): verified protocol findings with citations.
- [`docs/adr/0001-key-path-and-signing.md`](docs/adr/0001-key-path-and-signing.md) and
  [`docs/adr/0002-upstream-path.md`](docs/adr/0002-upstream-path.md).
- [`conformance/`](conformance/README.md): Rust harness linking the pinned node crates. It emits
  `common/tests/fixtures/asi/vectors.json` (addresses, deploy digests/signatures, amount and phlo
  edges, the `ASI_TRANSFER_TEMPLATE_V1` text, HTTP deploy bodies) and verifies host/emulator
  deploy bodies with the node's own `DeployRequest::to_signed` (`cargo run -- verify <file>`).
- [`scripts/node-template-check.sh`](scripts/node-template-check.sh): runs the transfer template
  through the node's genesis, block creation and runtime on the pinned revision.

## Reproduce

```sh
cd asi/conformance && cargo run -q -- --write     # regenerate vectors (must produce no diff)
cargo run -q -- verify <deploy-requests.json>     # node verification of signed deploy bodies
asi/scripts/node-template-check.sh                # template runtime check (long first build)
```

## Not done yet

- Firmware app, protobuf messages, `trezorlib`/`trezorctl`, unit and device tests (Phase B).
- Firmware build environment (`nix-shell` + `uv`, submodules) and emulator builds.
- Threat model, physical-testing guide, CI workflow, testnet E2E.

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

1. Set up the firmware toolchain and build the `T2T1` emulator; run an existing app's device tests.
2. Phase B on `T2T1`: protobuf + `make gen`, `core/src/apps/asi/`, `trezorlib`/`trezorctl`, unit
   and device tests driven by `vectors.json`, emulator output checked with `asi-conformance verify`.
3. Extend to every Core model; threat model; physical-testing guide; CI; testnet E2E.
