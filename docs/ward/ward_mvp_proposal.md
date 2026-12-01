# WARD Minimum Viable Product (MVP — Proposal B)

## 1. Architectural Scope and Objectives

The WARD MVP (**Proposal B: Manager-Free Evolu Vault + Offline Queue + Policy Backup**) delivers
end-to-end encrypted, Merkle-verified backup and offline queueing for Trezor Suite metadata (such
as address and account labels) and Mini WARD BIP-388 multisig/miniscript policy approvals, backed
by Suite Sync's **Evolu Relay** without deploying the cloud **WARD Manager (`H4`)**.

By constraining the MVP operational envelope to **one Trezor device and one `wardd` instance inside
Trezor Suite (`1 wardd + 1 Trezor`)**, the initial release eliminates distributed lockstep
coordination, challenge-response write sessions, competing-writer races, and multi-branch fork
recovery—cutting roughly half of total system complexity while locking in the production `v1`
cryptographic primitives, leaf formats, and Evolu schemas from Day 1.

```mermaid
flowchart LR
    subgraph Suite["Trezor Suite (Single Active Host)"]
        UI["Suite UI (H6 MVP)<br/>Labels, policy backup opt-in,<br/>queue flush & manual recovery"]
        Connect["Connect (H1 Internal)<br/>Device session &<br/>native wardd calls"]
        wardd["wardd (H2, H3, H5 MVP)<br/>WARD Evolu store, keyless trie,<br/>linear chain & batch proofs"]
        SyncClient["Suite Sync Client (H7)<br/>Delegated key &<br/>WARD owner funding"]
    end

    Trezor["Trezor Firmware (Single Active Device)<br/>Keys (F2/F3), Merkle proofs (F4),<br/>K_auth chain (F5), durable head (F6.1),<br/>offline queue & F8 migration (F7/F8/F10)"]

    subgraph Cloud["Suite Sync Cloud (No WARD Manager)"]
        Relay[("Evolu Relay<br/>Encrypted off-site backup")]
        QM["Quota Manager"]
    end

    UI -->|"1 operation"| Connect
    Connect <-->|"2 wallet channel"| Trezor
    Connect <-->|"3 internal call"| wardd
    wardd <-->|"4 replicate encrypted rows"| Relay
    SyncClient -->|"5 allocate WARD quota"| QM
    QM -.->|"admits funded WARD owner"| Relay

    linkStyle 0,1,2,3,4 stroke-width:3px

```

### Core Capabilities Included in MVP

1. **Authenticated Merkle Trie & AEAD Privacy (`F2`, `F3`, `F4`):** Full SLIP-21 key separation
   (`K_path`, `K_ident`, `K_data`), `AES-256-GCM` leaf/identity sealing (`0x04` / `0x05` domains
   with `entry_key` AAD), inclusion/non-inclusion proofs, and Stage 1 `"tombstone"` deletions.

2. **Unified On-Device Offline Queue & `1..8` Batching (`F10`, `F7.1`–`F7.3`, `F6.6`):** Air-gapped
   and connected edits/deletions queue in `APP_WARD`, flush in atomic batches of $1 \le n \le 8$
   changes, and settle crash-safely via durable claims and `adoption_intent` write-ahead logging.

3. **BIP-388 Policy Backup via Migration (`F1`** $\to$ **`F8`):** User-confirmed per-wallet migration
   lazily promotes local Mini WARD policy approvals into `v2` records and backs them up to Evolu.

4. **Encrypted Off-Site Cloud Backup (`H7`, `H2`, `H3`, `H5`):** Suite Sync funds a dedicated WARD
   Evolu owner via the Quota Manager and replicates append-only transition rows to the Evolu Relay.

5. **Host & Device Disaster Recovery (`F5.2`, `F4.8`, `F4.6`):** Full recovery when either the host
   computer is lost (rehydrated via `F4.8` full-wallet restore stream) or the Trezor is lost/wiped
   (restored from seed + linear `F5.2` `K_auth` chain walk from Evolu).

## 2. Operational Constraints and Unavailable Features

### 2.1 Operational Envelope (`1 wardd + 1 Trezor`)

* **Single writer topology:** Each passphrase wallet is operated by **one Trezor device** paired
  with **one active Trezor Suite installation** at a time (a second Suite installation may pull
  from Evolu exclusively to replace a dead/migrated computer, not for concurrent parallel editing).

* **Trezor Suite native scope only:** WARD operations are available exclusively inside Trezor Suite
  (and Connect-integrated flows using Suite's internal `wardd`) over the primary wallet channel.

### 2.2 Features Unavailable in MVP

| Deferred Capability | MVP Substitute / Behavior | Target Phase | 
| ----- | ----- | ----- | 
| **WARD Manager Cloud Service (`H4`)** | Manager-free operation; `wardd` validates `"WARD MVP STEP v1"` signatures and chains transitions locally in Evolu. | Phase 2 | 
| **External HWI / Liana / Jade Support (`H1` Adapter)** | No loopback IPC server or external `WARD Adapter`; external wallets continue using local `F1` Mini WARD policy registration offline. | Phase 2 | 
| **Background Service Channel (`F9`)** | All proofs, sync walks, and queue flushes run interactively over Connect's primary wallet channel. | Phase 2+ | 
| **Per-Application Keys (`F3.3` `K_data(app)`)** | Single global capability-separated key set (`K_path`, `K_ident`, `K_data`); `WARDExportKeys` disabled. | Phase 2+ | 
| **Stage 2 Physical Trie Purge (`F4.5` Stage 2)** | All deletions execute as **Stage 1 Tombstones** (`entry_type = "tombstone"`, empty value, `C_leaf` preserved). | Phase 2+ | 
| **Pointer / Symlink Entries (`F4.2` Pointers)** | Only direct value and tombstone leaves are supported; `"pointer"` `entry_type` is rejected. | Phase 2+ | 
| **Filtered Per-App Listings (`F4.8` Filtered)** | Only device-confirmed full-wallet enumeration (`F4.8` unfiltered restore stream) is exposed for host rehydration. | Phase 2+ | 
| **Historical-Root Leaf Restores (`F4.6` Historical)** | `F4.6` pins/restores verified leaves strictly from the device's current `stored_head`. | Phase 2+ | 
| **Standalone Queue Backup Files (`F10.5`, `S1`)** | Committed state is backed up via Evolu (`H7`); uncommitted offline queue items exist solely in `Trezor` flash until flushed. | Phase 2+ | 

## 3. Reduced Security and Freshness Guarantees

Removing the WARD Manager (`H4`) preserves **confidentiality**, **authenticity**, and **monotonic
rollback protection on an initialized Trezor**, while explicitly relaxing **liveness/freshness**
and **multi-device fork resolution**:

| Security Property | Full Architecture (With WM) | MVP (Proposal B — Manager-Free) | Practical Impact & Mitigation | 
| ----- | ----- | ----- | ----- | 
| **Data Confidentiality & Integrity** | `AES-256-GCM` (`K_data`, `K_ident`) + `F4` Merkle proof + `K_auth` HMAC | **Identical** (`100%` preserved) | Untrusted hosts and Evolu relays never learn identifiers or plaintext values and cannot forge entries or transitions. | 
| **Read Freshness (Active Trezor)** | Live nonce-bound WM attestation proves global recency (`SYNCED_FRESH`). | Trezor verifies read against its own durable `stored_head` (`MVP_VERIFIED`); no external witness exists. | Under `1 wardd + 1 Trezor`, the single Trezor's `stored_head` **is** the latest state once flushed; on-device UI omits `"Manager-signed date"` and shows verified local/replicated status. | 
| **Freshness on Wiped / Replacement Trezor** | Live WM attestation prevents a host from serving a truncated chain. | **Reduced:** A replacement Trezor at counter $0$ verifies `K_auth` ancestry $0 \to K$, so a withholding host or lagging relay could omit tail steps $K+1..N$. | User must ensure Evolu sync finishes before restoring on a replacement Trezor; Suite UI displays last Evolu relay sync status (`H5.6`). | 
| **Anti-Rollback Floor** | Enforced by both `Trezor` `stored_counter` and `WM` monotonic register. | Enforced solely by `Trezor` durable `stored_counter` (`F6.1`). | Intact Trezor refuses any Evolu state below `stored_counter`. | 
| **Multi-Device / Multi-Host Concurrency** | Ordered by WM single-successor check + seamless queue re-offer (`F7.3`). | **Unsupported:** Concurrent writes on two hosts/Trezors create diverging `K_auth` branches at overlapping counters. | `F5.2` / `F6.5` **fails closed** (refuses adoption on root mismatch at `stored_counter`), preventing silent data corruption. | 

## 4. Simplified and Less-Automated Recovery Scenarios

MVP replaces automated multi-branch recovery (`F7.5` LCA Rejoin, 2-pass WM Roll-forward, and 3-way
dead-branch re-addition) with four deterministic, user-driven recovery flows:

### Scenario 1: Host Computer Lost or Wiped (`Trezor` Intact at Counter $N$)

1. User installs Trezor Suite on a new computer and signs in to Suite Sync (`H7`).

2. `wardd` pulls encrypted transition rows $0 \to N$ from the Evolu Relay and reconstructs
   `(N, root_N)` (`H2`, `H3`).

3. On connect, Trezor checks `offered_head == stored_head` (`Zero-link` match in `F6.4`).

4. Suite triggers a user-confirmed **`F4.8` full-wallet restore stream** on the Trezor to decrypt
   and re-index display labels locally if needed; migrated `F8` BIP-388 policies on the Trezor
   never stopped working offline.

### Scenario 2: Trezor Lost, Damaged, or Wiped (`Suite / Evolu` Intact at Counter $N$)

1. User restores BIP-39 seed + passphrase onto a replacement Trezor (`stored_head` unallocated $\equiv (0, \text{SHA-256}(0x02))$).

2. `wardd` streams the `K_auth`-authenticated transition chain $N \to 0$ (`F5.2`, `F5.3`).

3. Replacement Trezor verifies every step's `K_auth` HMAC back to `(0, SHA-256(0x02))` and
   persists `(N, root_N)` into its durable head slot (`F6.1`).

4. To repopulate local offline BIP-388 policy approvals (`F1.6`), Suite walks policy leaves via
   `F4.8` / `F4.6` (`stored_head` provenance) so the user confirms pinning them into `APP_WARD`.

### Scenario 3: Unsynced Tail Loss (Host Dies Before Evolu Upload: $M_{\text{evolu}} < N_{\text{trezor}}$)

Suppose Laptop 1 committed transitions $M+1..N$ locally (`Trezor` adopted $N$), and Laptop 1's disk
died permanently before Evolu uploaded $M+1..N$ to the relay. On Laptop 2, Evolu holds only $0..M$:

1. **Detection (`H5.6`):** Trezor reports `stored_head = (N, root_N)`; `wardd` rebuilds highest
   available Evolu state `(M, root_M)` with $M < N$ and surfaces `tail_records_missing(M, N)` in
   Suite UI (asking the user to reconnect Laptop 1 first if it still exists).

2. **Manual Local Tail Reset (Simplified `F7.4`):** If Laptop 1 is permanently gone, the user
   initiates **Reset to Last Backed-Up State** in Suite:

   * Trezor verifies the `K_auth` chain from `(M, root_M)` back to genesis `(0, SHA-256(0x02))` to
     prove `(M, root_M)` is authentic wallet history.

   * Trezor displays a held-confirmation warning: *"Cloud backup only reaches counter $M$; device is
     at $N$ (up to $N - M$ unsynced changes were lost). Reset state to backup $M$ at counter $N + 1$?"*

   * On hold-approval, Trezor persists `pending_revert_tag` (`F6.1`) and emits a `revert`
     transition `(N, root_N) -> (N + 1, root_M)` (`"WARD MVP STEP v1"` + `K_auth`), resetting
     `has_verified_base = false` on any unoffered local queue items (`F7.3`).

   * `wardd` stores the `revert` row alongside an explicit local anchor annotation `base_state = M`
     (verifying `replay(0..M) == root_M` so `H3` can reconstruct `N + 1` without rows $M+1..N$),
     and runs a 1-step sync where Trezor adopts `(N + 1, root_M)` via `pending_revert_tag`.

   * User manually re-enters any lost tail labels. *(Note: As tracked in [gaps.md](gaps.md#3-recovery-availability-and-stranded-devices),
     a subsequent seed-wipe walk across missing links $M+1..N$ requires Post-MVP `Option 1A`
     `target_counter` bridging in `TAG_REVERT` or an Evolu snapshot compaction step.)*

### Scenario 4: Accidental Out-of-Policy Fork (User Violated `1 wardd + 1 Trezor`)

* **Behavior:** `F5.2` / `F6.5` detects `root_evolu != stored_root` at `stored_counter` (or fails to
  land on `stored_head`) and refuses sync with an explicit `history_diverged` error in Suite (`H5.6`),
  keeping the Trezor's local state and offline queue safe.

* **Manual Resolution:** Automated `F7.5` LCA Rejoin and 3-way dead-branch re-add are deferred to
  Phase 2. In MVP, the user either reconnects the Trezor to its original host until Phase 2 ships
  or performs an explicit manual wallet-metadata re-initialization.

## 5. Forward-Compatibility Invariants (Zero-Migration Path to Phase 2)

To guarantee that every Evolu store and Trezor head created in MVP upgrades seamlessly when the
**WARD Manager (`H4`)** and multi-device support launch in Phase 2, MVP implementations **MUST**
enforce the following wire and storage rules without shortcuts:

1. **Production cryptography & encodings:** Use final SLIP-21 paths, `u32be` counters, `F4.1` hash
   domains (`0x00`–`0x03`), `AES-256-GCM` leaf/identity domains (`0x04` / `0x05`), Stage 1
   `"tombstone"` encoding, and `105`-byte `F5.1` `T_body` preimages.

2. **Always emit `K_auth` alongside `"WARD MVP STEP v1"`:** Every MVP transition row stored in Evolu
   must include both the `K_auth` HMAC (`"WARD TRANSITION TAG v1" || T_body`) and the `"WARD MVP STEP v1"`
   `Ed25519` signature so Phase 2 devices can walk Phase 1 history via `K_auth`.

3. **Phase 2 WM Onboarding Rule for Pre-Existing MVP Wallets ($N > 0$):** When `H4` launches in
   Phase 2, existing MVP wallets will be at `stored_counter = N > 0` while the WM returns
   `"WARD WM UNREGISTERED v1"` and `wardd` holds zero historical WM receipts for steps $0 \to N$.
   Phase 2 `F7.5` / `H5.5` MUST support **Initial MVP-to-WM Onboarding**: when `unregistered`, if
   Pass 1 verifies a contiguous genesis-anchored chain $0 \to N$ landing on exact `stored_head`
   via `K_auth` tags (without requiring historical WM receipts for pre-enrollment MVP steps), the
   Trezor prompts the user to confirm onboarding existing wallet history ($N$ changes) to the WARD
   Manager, emits `0 -> 0` enrollment, and re-signs steps $0 \to N$ (or a future WM checkpoint
   enrollment) into the WM.

## 6. Implementation Task Split (`MVP` vs. `Post-MVP`)

### 6.1 Firmware Tasks (`F1` – `F10`)

| Task ID | Component / Sub-Task | Phase | MVP Developer Guidance & Scope Delta | 
| ----- | ----- | ----- | ----- | 
| **`F1.1`–`F1.6`** | Mini WARD offline cache & BIP-388 policy reuse | **MVP (Base)** | Already on `main`; extend `F1.2` reader to accept `v2` records transparently (`F10.1`). | 
| **`F2`** | Keyed `entry_key` & `leaf_identity` encoding | **MVP (Full)** | Implement exact `HMAC-SHA256(K_path, "WARD PATH v1" \|\| leaf_identity)` and big-endian lengths. |
| **`F3.1`–`F3.2`** | Global key set (`K_path`, `K_ident`, `K_data`) & `AES-256-GCM` | **MVP (Full)** | Implement `0x04` (`sealed_identity`) and `0x05` (`sealed_content`) with `entry_key` AAD and 12 B CSPRNG nonces. | 
| **`F3.3`** | Per-application `K_data(app)` & `WARDExportKeys` | **Post-MVP** | Defer per-app key derivation and key-export ceremony to Phase 2+. | 
| **`F4.1`** | Canonical crit-bit leaf, branch, empty & value hashing | **MVP (Full)** | Full MSB-first (`bit 0..255`) `0x00`–`0x03` hashing. | 
| **`F4.2`** | Membership proof verification & tombstone read | **MVP (Simplified)** | Verify inclusion proofs and `"tombstone"` leaves; **omit `"pointer"` single-hop resolution** (reject `"pointer"` type). | 
| **`F4.3`** | Non-membership witness proof verification | **MVP (Full)** | Full 32-byte width checks and crit-bit witness path verification. | 
| **`F4.4`** | Insert & update root calculation | **MVP (Full)** | Full empty-insert, leaf-update, and witness-splice root math. | 
| **`F4.5`** | Two-stage deletion (Tombstone vs. Full Purge) | **MVP (Stage 1 Only)** | Implement **Stage 1 Tombstone** (`queued_tombstone` + `F4.4` update). **Defer Stage 2 physical Full Purge to Post-MVP.** | 
| **`F4.6`** | Restore verified leaves into offline queue | **MVP (Simplified)** | Support pinning verified leaves from current `stored_head` only (for `F8` policy restore onto new Trezor). **Defer historical-root restores to Post-MVP.** | 
| **`F4.8`** | Trie leaf enumeration / listing | **MVP (Simplified)** | Implement root-verified full-wallet streaming + user-approved host export (rehydrates wiped Suite). **Defer filtered per-app & released-key listings to Post-MVP.** | 
| **`F5.1`** | Authenticated transition records | **MVP (Simplified)** | Emit `K_auth` HMAC + `"WARD MVP STEP v1"` `Ed25519` sig (`u32be` counters). **Defer `"WARD WM STEP v1"` session sigs to Post-MVP.** | 
| **`F5.2`** | Complete chain verification & adoption | **MVP (Simplified)** | Linear backwards `K_auth` walk $N \to M$ (or $N \to 0$ on unallocated slot) + `pending_revert_tag` match. **Defer fork-rejoin triggers to Post-MVP.** | 
| **`F5.3`** | Paged history transfer & O(1) RAM bounds | **MVP (Full)** | Constant-memory chunked pull and clean restart on disconnect/timeout. | 
| **`F5.4`** | Offline & transport sync corner cases | **MVP (Simplified)** | Implement manager-free chain persistence rules only. **Defer cached WM attestations (`OFFLINE_CAUGHT_UP`) & WM race cases to Post-MVP.** | 
| **`F6.1`** | Durable per-wallet trusted heads | **MVP (Simplified)** | Persist `(counter, root, pending_revert_tag, adoption_intent)` with fail-closed `no_root` and non-eviction. Omit `wm_signed_date`. | 
| **`F6.2`** | Nonce-bound WM attestation verification | **Post-MVP** | Defer round nonces, WM public keys, and WM signature checks to Phase 2. | 
| **`F6.3`** | WM session, read, & enrollment signatures | **Post-MVP** | Defer `"WARD WM SESSION/READ/ENROLL v1"` to Phase 2. | 
| **`F6.4`** | Synchronized head reconciliation | **MVP (Simplified)** | Persist verified chains directly (0-link, 1-link, or `F5.2` walk). **Defer 6-state WM freshness machine & `persist-without-WM` toggle to Post-MVP.** | 
| **`F6.5`** | Anti-rollback counter & root guards | **MVP (Simplified)** | Enforce `stored_counter` floor, equal-counter root match, $\Delta \in 1..8$ (`1` for revert), and tag-based claim settlement. **Defer WM checks to Post-MVP.** | 
| **`F6.6`** | Atomic updates & `adoption_intent` WAL | **MVP (Full)** | Full claim-before-offer ordering and idempotent `adoption_intent` boot replay. | 
| **`F7.1`** | Persistent pending edit & tombstone queue | **MVP (Full)** | Backed by `F10` (`queued_change`, `queued_tombstone`, `pinned_copy`). | 
| **`F7.2`** | `1..8` batch folding & proof validation | **MVP (Simplified)** | Fold $1..8$ items ($\ge 3.2\text{ KiB}$ reply cap for `2.5 KiB` `F8` policies) directly against `stored_head` without `SYNCED_FRESH` gating. | 
| **`F7.3`** | Claim settlement, conflict UI, & discard | **MVP (Simplified)** | Tag-matched settlement + basic conflict screen (for `F8` convergence) + held-confirm discard. Omit WM session claim reclamation. | 
| **`F7.4`** | Monotonic reverts | **MVP (Simplified)** | Implement **Manual Local Tail Reset** (`N -> N + 1` carrying `root_M` when $M_{\text{evolu}} < N_{\text{trezor}}$). **Defer WM-attested & `WM_BEHIND` reverts to Post-MVP.** | 
| **`F7.5`** | Branch `Rejoin`, `Roll-forward`, & `Re-add` | **Post-MVP** | Defer LCA Rejoin, 2-pass WM Roll-forward, Force-Rejoin, and dead-branch re-add/closure to Phase 2+. | 
| **`F7.6`** | WM session & recovery replay protection | **Post-MVP** | Defer WM session-nonce replay tracking to Phase 2 (`K_auth` + monotonic counter suffice in MVP). | 
| **`F8`** | Migration from Mini WARD (`F1`) store | **MVP (Full)** | Per-wallet on-device opt-in, lazy `v1 -> v2` slot upgrade, and policy replication into Evolu. | 
| **`F9`** | Dedicated background service channel | **Post-MVP** | Defer secondary USB/UDP service channel to Phase 2+. | 
| **`F10.1`–`F10.4`** | Unified `v1`/`v2` `APP_WARD` queue & claim journal | **MVP (Full)** | Coexist `v1`/`v2` schemas, $\ge 16$-slot claim journal, and `stored_head` leaf pinning. | 
| **`F10.5`** | Encrypted standalone queue backup export/import | **Post-MVP** | Defer standalone file backup of uncommitted queue items to Phase 2+. | 

### 6.2 Host, Cloud, and UI Tasks (`H1` – `H7`, `S1`)

| Task ID | Component / Sub-Task | Phase | MVP Developer Guidance & Scope Delta | 
| ----- | ----- | ----- | ----- | 
| **`H1` (Internal)** | Suite `Connect` $\leftrightarrow$ `wardd` in-process binding | **MVP (Full)** | Direct internal Suite integration carrying WARD messages over Connect's lent wallet session. | 
| **`H1` (External)** | Standalone `WARD Adapter` & loopback IPC server | **Post-MVP** | Defer loopback daemon socket and external adapter for HWI, Liana, and Jade to Phase 2. | 
| **`H2.1`–`H2.4`** | Keyless host Merkle trie & proof generation | **MVP (Full)** | Full crit-bit trie builder, membership/witness proofs, and firmware test-vector parity. | 
| **`H3`** | Host history chain reconstruction | **MVP (Simplified)** | Reconstruct linear `0 -> N` chains (plus `base_state = M` anchor on manual tail resets) and verify `"WARD MVP STEP v1"` sigs. **Defer fork trees & WM receipt stores to Post-MVP.** | 
| **`H4.1`–`H4.10`** | WARD Manager Cloud Service (DB, KMS, routes) | **Post-MVP** | **100% deferred to Phase 2** (zero backend deployment beyond existing Suite Sync Evolu + Quota Manager). | 
| **`H5.1`–`H5.3`** | `wardd` manager-free sync & Evolu persistence | **MVP (Simplified)** | Sync Trezor against local Evolu head, verify `"WARD MVP STEP v1"` + replayed `to_root`, write Evolu row, then run 1-step device adoption. Omit all WM calls. | 
| **`H5.4`** | Batch queue flush & manual tail-reset driver | **MVP (Simplified)** | Drive `1..8` `F7.2` batch flush loop and Scenario 3 manual tail-loss reset. | 
| **`H5.5`** | Fork rejoin, roll-forward, & dead-branch driver | **Post-MVP** | Defer to Phase 2; in MVP, surface explicit `history_diverged` error if conflicting Evolu branches appear. | 
| **`H5.6`** | Sync status & recovery action API | **MVP (Simplified)** | Report Evolu relay sync status, local counter, device counter, queued edit count, `tail_records_missing`, and `history_diverged`. | 
| **`H6`** | Trezor Suite WARD UX | **MVP (Simplified)** | Label CRUD, pending queue badge + flush button, `F8` policy backup opt-in, wiped-host `F4.8` restore flow, and manual tail-reset warning modal. **Defer WM freshness dates & fork/roll-forward wizards to Post-MVP.** | 
| **`H7`** | Suite Sync Evolu owner & Quota Manager funding | **MVP (Full)** | Derive isolated WARD Evolu owner via delegated Suite Sync key, fund via Quota Manager, and replicate encrypted records to Evolu Relay. | 
| **`S1`** | Suite standalone local queue backup UX | **Post-MVP** | Defer local file backup UX for uncommitted offline edits (`F10.5`) to Phase 2+. | 

## Related

* [WARD Architecture](implementation/architecture.md)

* [F7 Batching, reverts, and branch recovery](implementation/f7-rollback-batching.md), [F8 Migration](implementation/f8-migration.md), and [F10 Unified offline queue](implementation/f10-offline-queue.md)

* [WARD Security Gaps](gaps.md)