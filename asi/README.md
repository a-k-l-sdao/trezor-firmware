# ASI Chain support for Trezor firmware — work area

Status: **session 1, setup + initial protocol reconnaissance. Nothing is production ready.**

This directory holds everything that would not belong in an upstream Trezor pull request:
research notes, ADRs, threat model, the conformance harness and testnet scripts. Firmware
changes live in the normal upstream locations and are tracked on the `asi-chain` branch.

## Pinned revisions

| Component | Revision | How it was obtained |
| --- | --- | --- |
| `trezor/trezor-firmware` (upstream base for `asi-chain`) | `28c73cb1c2655d392930bed2f8e6f95b6d511f2e` (2026-12-02) | `upstream/main` at fork time |
| Fork | `a-k-l-sdao/trezor-firmware`, branch `asi-chain` | public fork, default remote `origin` |
| `F1R3FLY-io/f1r3node-rust` (authoritative node) | `25d76c9045f6a2734850ea53cbbf9b3858f3f81f`, tag `v0.4.46-canary.5970` (2026-12-02) | clone of default branch `master` |
| `asi-alliance/asi-chain-client` | `4166a32f562c4e2a85ba10ec2d7cf16451834596` (2026-07-24) | secondary reference (`asi-main`) |
| `asi-alliance/asi-chain-wallet-sdk` | `51ba7e02676b62b1d196c0abf1b5c6994f0b876d` (2026-11-27) | secondary reference |
| `asi-alliance/asi-chain-wallet-cli` | `cd5d37ce651119c39de58e910db538729948e270` (2026-07-24) | secondary reference |

The pinned node revision is a development build (`canary`). The revision actually running on
the public DevNet is **UNVERIFIED** (see `docs/protocol.md`).

## What exists so far

- Fork of `trezor/trezor-firmware` with `origin` → fork and `upstream` → Trezor.
- `asi-chain` integration branch based on the pinned upstream commit.
- Read-only clones of the node and the ASI client/SDK/wallet/explorer/faucet repos as siblings
  of this checkout (not vendored into the firmware tree).
- `docs/protocol.md`: first round of verified protocol findings, with a citation on every claim
  and explicit `UNVERIFIED` markers.

## Not done yet

- No firmware code, protobuf messages, `trezorlib` bindings or tests.
- No conformance harness; no vectors; no emulator build or run.
- No ADRs, threat model or physical-testing guide.
- CI workflow not added.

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

1. Establish whether DevNet actually runs `f1r3node-rust` and at which commit; the documented
   HTTP endpoint did not answer during this session.
2. Finish `docs/protocol.md`: deploy digest, replay/validity rules, transfer template,
   derivation path, endpoints, numeric limits.
3. Write ADR-0001 (key format, path, signing domain) and ADR-0002 (upstream path).
4. Build the `asi/conformance/` Rust harness against the pinned node crates and emit vectors.
5. Only then start the firmware app.
