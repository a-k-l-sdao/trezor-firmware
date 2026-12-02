# ADR-0002: Upstream path, rebase policy and integration shape

- Status: **accepted (work is fork-only)**
- Date: 2026-12-02
- Upstream base: `trezor/trezor-firmware@28c73cb1c2655d392930bed2f8e6f95b6d511f2e` (2026-12-02)

## Context

The task asks for a native ASI Chain app inside a public fork of Trezor firmware, developed as
if it could be proposed upstream, while keeping non-upstream material isolated. Before writing
code we checked Trezor's own contribution rules and their stated policy on new coins.

## What upstream says

- Every PR must be tested, formatted (`make style_check`), have generated files up to date
  (`make gen`), use Conventional Commits, and include a changelog entry:
  `CONTRIBUTING.md:6-15`.
- Review uses rebase, not merge commits; fixes during review are `fixup!` commits that are
  autosquashed before the final force-push; GitHub "Rebase and merge" is used:
  `docs/misc/review.md:3-35`.
- Account-based coins conventionally use a three-part path (`44'/c'/a'`, SEP-0005), and paths
  outside the documented table are allowed only after the user confirms a warning:
  `docs/misc/coins-bip44-paths.md:3-38`. This fork's five-part path
  (`m/44'/c'/a'/0/0`, fixed by the task) is such an exception.
- **New non-Bitcoin-clone / non-EVM-chain coins are not being accepted:**
  > "At the moment, we do not have the capacity to add new coins that do not fit the
  > aforementioned category. […] our team will not be accepting any requests to add new
  > cryptocurrencies." — `CONTRIBUTING.md:37-45`

  Bitcoin clones and EVM networks/tokens are handled by adding definitions, not by adding an
  app: `CONTRIBUTING.md:19-35`. ASI Chain is neither; it needs a new Rholang app. Upstream
  merge is therefore **not available at the pinned commit**, independent of code quality.

## Decision

1. **Fork-only project.** The `asi-chain` branch is the integration branch in the fork; it is
   never pushed to `upstream`. `main` tracks `upstream/main`. The fork is public, so no secrets,
   funded mnemonics or `.env` files are ever committed.
2. **Keep the firmware diff PR-shaped anyway.** Everything a reviewer would need to see lives
   outside the `asi/` directory and follows upstream layout, naming, generated-file and
   changelog rules. `asi/` holds research, ADRs, threat model, conformance harness, scripts and
   the testnet log — none of it belongs in a firmware PR.
3. **Upstream cannot be contacted.** No PRs, issues, comments or discussions on `trezor/*`.
   The policy above is recorded, not negotiated. If Trezor reopens new-coin contributions, this
   ADR is the starting point for a proposal.
4. **Rebase procedure.** To move to a newer upstream commit:
   ```sh
   git fetch upstream
   git switch asi-chain
   git rebase <new-upstream-sha>
   make gen                 # regenerate, never hand-resolve generated files
   make style_check
   ```
   Resolve conflicts in source, not in generated files; rerun `make gen` and commit the result.
   During review, add `fixup!` commits and autosquash rather than force-pushing mid-review, as
   upstream asks. Never merge `upstream/main` into `asi-chain`.

## Consequences

- The branch can track upstream cleanly, but it will not be mergeable upstream as a new coin at
  this commit. We do not pretend otherwise in the README or ADRs.
- Because the project cannot land upstream, the code must still be reviewable on its own terms:
  the ADRs, threat model and vectors are the substitute for an upstream design review.
- The five-part path is a deliberate deviation from the account-based convention; if this ever
  goes upstream, the non-standard-path warning required by
  `docs/misc/coins-bip44-paths.md:37-38` must be part of the app, and the ADR must be revisited.
- Upstream `Makefile`/`xtask` changes could break the fork on rebase. The rebase procedure above
  is the only supported way to move the base.

## Alternatives considered

1. **Wait for upstream to accept a new coin.** Rejected: the policy is explicit at the pinned
   commit and the task requires progress now.
2. **Model ASI as an EVM chain or Bitcoin clone.** Rejected: the node is Rholang-based; the
   transfer, address and signing rules are not EVM-compatible.
3. **Ship only a host-side tool outside the firmware.** Rejected: the task requires device-side
   key derivation, clear signing and a firmware app.
4. **Keep the diff minimal by putting research in commits rather than `asi/`.** Rejected: the
   task requires an isolated `asi/` directory so the firmware diff stays PR-shaped.
