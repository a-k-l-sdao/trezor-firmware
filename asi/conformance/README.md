# ASI conformance harness

Host-only Rust binary that links the **pinned** `f1r3node-rust` crates and the pinned
`rholang-rs` parser. It does not reimplement address derivation, deploy serialization,
Blake2b hashing, deploy-ID computation or secp256k1 signing/verification; it calls the same
functions the node calls. Its output is the fixture consumed by firmware tests:

```
common/tests/fixtures/asi/vectors.json
```

## Pinned inputs

| Input | Revision |
| --- | --- |
| `F1R3FLY-io/f1r3node-rust` | `ffa56387df1980434d0cd1f7576ca8e366de1881` (branch `dev`, `v0.4.46-canary.5970-40-gffa56387d`) |
| `F1R3FLY-io/rholang-rs` | `3487b7e68ecadced76ab3e3d8c0881b2ef5b2661` (as pinned by the node workspace) |

## Run

```sh
cd asi/conformance
cargo run -q              # JSON on stdout
cargo run -q -- --write   # regenerate common/tests/fixtures/asi/vectors.json
cargo run -q -- verify requests.json   # check signed deploy bodies with the node
```

`verify` takes a JSON array. Each element is either a node `DeployRequest` (the body of
`POST /api/deploy`) or `{"name": ..., "expect_valid": bool, "request": DeployRequest}`. Every
request goes through `DeployRequest::to_signed`, the node's own HTTP admission check (amount
validation, parameters, algorithm, signature). It prints PASS/FAIL per entry and exits non-zero
on any mismatch.

`.cargo/config.toml` enables `+aes,+sse2` because the node's `gxhash` dependency refuses to
build without them. This is an x86-64 host tool; it never goes to the device.

## What is checked

1. **Self-test** — replays a signature vector recorded in the node's own
   `crypto/src/rust/signatures/secp256k1.rs` test module. If the harness is not using the same
   crypto code as the node, this fails first.
2. **Addresses** — the node's `VaultAddressTest.rho` vectors (arbitrary 65-byte strings) plus
   keys derived from the public Trezor test mnemonic at `m/44'/9999'/<account>'/0/<index>`.
   Also records that a 33-byte compressed key yields **no** vault address.
3. **Deploys** — builds the transfer term from structured fields, encodes `DeployDataProto`
   with the node model, hashes it, signs it with the node's `Signed::create`, verifies it with
   the node's `verify`, and parses the term with the node's Rholang parser. Each vector includes
   the serialized protobuf, digest, DER signature, deploy ID (= signature bytes) and the HTTP
   `DeployRequest` body.
   The term comes from the versioned `ASI_TRANSFER_TEMPLATE_V1`, published verbatim in the
   fixture's `transfer_template`.
4. **Amount policy** — the contract rule `amount > 0` (`SystemVault.rho`) versus
   `DeployData::validate_amounts` (which never looks at the term), and the `2^256-1` balance cap.
5. **Literal syntax** — confirms that decimals above `i64::MAX` must use the Rholang `n`
   suffix and that the plain form fails to parse.

## Runtime check of the template

`node-runtime/asi_transfer_template_test.rs` is a test for the node's own `casper` test crate.
`asi/scripts/node-template-check.sh` creates a detached worktree of the pinned node, copies the
test in, and runs it. The test builds genesis, creates real blocks with template transfers signed
by a genesis-funded test key, and checks the balances. The node source is never copied into
this repository.

## Coin type

`9999` is a **placeholder**, not a registered SLIP-44 value. It exists so the work can proceed
without coin type 60. See `asi/docs/adr/0001-key-path-and-signing.md`; the value must be
replaced before any production use.

## Non-goals

- No network access. DevNet submission is a separate phase.
- No firmware code is built here.
- The harness never sees a funded mnemonic.
