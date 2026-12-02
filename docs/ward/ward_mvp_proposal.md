# WARD Minimum Viable Product (Manager-Free MVP)

## 1. Architectural Scope and Objectives

The WARD MVP (**Manager-Free Evolu Vault + Offline Queue + Policy Backup**) delivers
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
    subgraph Suite["Trezor Suite"]
        UI["Suite UI"]
        Connect["Connect"]
        wardd["wardd"]
        SyncClient["Suite Sync client"]
    end

    Trezor["Trezor"]

    subgraph Cloud["Suite Sync cloud"]
        Relay[("Evolu relay")]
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

### Components

| Component | Tasks | Role in the MVP |
| ----- | ----- | ----- |
| **Suite UI** | `H6` | Labels, policy backup opt-in, queue flush and manual recovery. |
| **Connect** | `H1` (internal) | The device session, and native calls into `wardd`. |
| **`wardd`** | `H2`, `H3`, `H5` | The WARD Evolu store, the keyless trie and linear chain proofs. Runs inside Suite, on the single active host. |
| **Suite Sync client** | `H7` | The delegated key, and funding of the WARD owner. |
| **Trezor** | `F2`–`F8`, `F10` | Keys (`F2`, `F3`), Merkle proofs (`F4`), the `K_auth` chain (`F5`), the durable head (`F6.1`), the offline queue and `F8` migration (`F7`, `F8`, `F10`). The single active device. |
| **Evolu relay** | — | Encrypted off-site backup; an existing Suite Sync service. |
| **Quota Manager** | — | Admits the WARD owner once it is funded; an existing Suite Sync service. Suite Sync runs without a WARD Manager. |

### Core Capabilities Included in MVP

1. **Authenticated Merkle Trie & AEAD Privacy (`F2`, `F3`, `F4`):** Full SLIP-21 key separation
   (`K_path`, `K_ident`, `K_data`), `AES-256-GCM` leaf/identity sealing (`0x04` / `0x05` domains
   with `entry_key` AAD), inclusion/non-inclusion proofs, and `"tombstone"` deletions.

2. **Unified On-Device Offline Queue (`F10`, `F7.1`, `F7.3`, `F6.6`):** Air-gapped and connected
   edits/deletions queue in `APP_WARD`, flush one change per transition, and settle crash-safely
   via durable claims and `adoption_intent` write-ahead logging.

3. **BIP-388 Policy Backup via Migration (`F1`** → **`F8`):** User-confirmed per-wallet migration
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
| **WARD Manager Cloud Service (`H4`)** | Manager-free operation; `wardd` validates `"WARD MVP STEP v1"` signatures and chains transitions locally in Evolu. | WARD3 | 
| **External HWI / Liana / Jade Support (`H1` Adapter)** | No loopback IPC server or external `WARD Adapter`; external wallets continue using local `F1` Mini WARD policy registration offline. | WARD3 | 
| **Background Service Channel (`F9`)** | All proofs, sync walks, and queue flushes run interactively over Connect's primary wallet channel. | WARD4 | 
| **Per-Application Keys (`F3.3` `K_data(app)`)** | Single global capability-separated key set (`K_path`, `K_ident`, `K_data`); `WARDExportKeys` disabled. | WARD3 | 
| **Pointer / Symlink Entries (`F4.2` Pointers)** | Only direct value and tombstone leaves are supported; `"pointer"` `entry_type` is rejected. | WARD3 | 
| **Filtered Per-App Listings (`F4.8` Filtered)** | Only device-confirmed full-wallet enumeration (`F4.8` unfiltered restore stream) is exposed for host rehydration. | WARD3 | 
| **Historical-Root Leaf Restores (`F4.6` Historical)** | `F4.6` pins/restores verified leaves strictly from the device's current `stored_head`. | WARD3 | 
| **Standalone Queue Backup Files (`F10.5`, `S1`)** | Committed state is backed up via Evolu (`H7`); uncommitted offline queue items exist solely in `Trezor` flash until flushed. | WARD4 | 

## 3. Reduced Security and Freshness Guarantees

Removing the WARD Manager (`H4`) preserves **confidentiality**, **authenticity**, and **monotonic
rollback protection on an initialized Trezor**, while explicitly relaxing **liveness/freshness**
and **multi-device fork resolution**:

| Security Property | Full Architecture (With WM) | MVP (Manager-Free) | Practical Impact & Mitigation | 
| ----- | ----- | ----- | ----- | 
| **Data Confidentiality & Integrity** | `AES-256-GCM` (`K_data`, `K_ident`) + `F4` Merkle proof + `K_auth` HMAC | **Identical** (`100%` preserved) | Untrusted hosts and Evolu relays never learn identifiers or plaintext values and cannot forge entries or transitions. | 
| **Read Freshness (Active Trezor)** | Live nonce-bound WM attestation proves global recency (`SYNCED_FRESH`). | Trezor verifies read against its own durable `stored_head` (`MVP_VERIFIED`); no external witness exists. | Under `1 wardd + 1 Trezor`, the single Trezor's `stored_head` **is** the latest state once flushed; on-device UI omits `"Manager-signed date"` and shows verified local/replicated status. | 
| **Freshness on Wiped / Replacement Trezor** | Live WM attestation prevents a host from serving a truncated chain. | **Reduced:** A replacement Trezor at counter 0 verifies `K_auth` ancestry 0 → K, so a withholding host or lagging relay could omit tail steps K+1..N. | User must ensure Evolu sync finishes before restoring on a replacement Trezor; Suite UI displays last Evolu relay sync status (`H5.6`). | 
| **Anti-Rollback Floor** | Enforced by both `Trezor` `stored_counter` and `WM` monotonic register. | Enforced solely by `Trezor` durable `stored_counter` (`F6.1`). | Intact Trezor refuses any Evolu state below `stored_counter`. | 
| **Multi-Device / Multi-Host Concurrency** | Ordered by WM single-successor check + seamless queue re-offer (`F7.3`). | **Unsupported:** Concurrent writes on two hosts/Trezors create diverging `K_auth` branches at overlapping counters. | `F5.2` / `F6.5` **fails closed** (refuses adoption on root mismatch at `stored_counter`), preventing silent data corruption. | 

## 4. Simplified and Less-Automated Recovery Scenarios

MVP replaces automated multi-branch recovery (`F7.5` LCA Rejoin, 2-pass WM Roll-forward, and 3-way
dead-branch re-addition) with four deterministic, user-driven recovery flows:

### Scenario 1: Host Computer Lost or Wiped (`Trezor` Intact at Counter N)

1. User installs Trezor Suite on a new computer and signs in to Suite Sync (`H7`).

2. `wardd` pulls encrypted transition rows 0 → N from the Evolu Relay and reconstructs
   `(N, root_N)` (`H2`, `H3`).

3. On connect, Trezor checks `offered_head == stored_head` (`Zero-link` match in `F6.4`).

4. Suite triggers a user-confirmed **`F4.8` full-wallet restore stream** on the Trezor to decrypt
   and re-index display labels locally if needed; migrated `F8` BIP-388 policies on the Trezor
   never stopped working offline.

### Scenario 2: Trezor Lost, Damaged, or Wiped (`Suite / Evolu` Intact at Counter N)

1. User restores BIP-39 seed + passphrase onto a replacement Trezor (`stored_head` unallocated ≡ (0, SHA-256(0x02))).

2. `wardd` streams the `K_auth`-authenticated transition chain N → 0 (`F5.2`, `F5.3`).

3. Replacement Trezor verifies every step's `K_auth` HMAC back to `(0, SHA-256(0x02))` and
   persists `(N, root_N)` into its durable head slot (`F6.1`).

4. To repopulate local offline BIP-388 policy approvals (`F1.6`), Suite walks policy leaves via
   `F4.8` / `F4.6` (`stored_head` provenance) so the user confirms pinning them into `APP_WARD`.

### Scenario 3: Unsynced Tail Loss (Host Dies Before Evolu Upload: `M_evolu < N_trezor`)

Suppose Laptop 1 committed transitions M+1..N locally (`Trezor` adopted N), and Laptop 1's disk
died permanently before Evolu uploaded M+1..N to the relay. On Laptop 2, Evolu holds only 0..M:

1. **Detection (`H5.6`):** Trezor reports `stored_head = (N, root_N)`; `wardd` rebuilds highest
   available Evolu state `(M, root_M)` with `M < N` and surfaces `tail_records_missing(M, N)` in
   Suite UI (asking the user to reconnect Laptop 1 first if it still exists).

2. **Without the optional simplified `F7.4`, this is unsupported:** the Trezor stays at N, and
   sync and writes fail until Laptop 1 returns ([accepted MVP gap](gaps.md#3-recovery-availability-and-stranded-devices)).

3. **Manual Local Tail Reset (optional simplified `F7.4`):** If the MVP includes it and Laptop 1 is
   permanently gone, the user initiates **Reset to Last Backed-Up State** in Suite:

   * Trezor verifies the `K_auth` chain from `(M, root_M)` back to genesis `(0, SHA-256(0x02))` to
     prove `(M, root_M)` is authentic wallet history.

   * Trezor displays a held-confirmation warning: *"Cloud backup only reaches counter M; device is
     at N (up to N - M unsynced changes were lost). Reset state to backup M at counter N + 1?"*

   * On hold-approval, Trezor persists `pending_revert_tag` (`F6.1`) and emits a `revert`
     transition `(N, root_N) -> (N + 1, root_M)` (`"WARD MVP STEP v1"` + `K_auth`), resetting
     `has_verified_base = false` on any unoffered local queue items (`F7.3`).

   * `wardd` stores the `revert` row alongside an explicit local anchor annotation `base_state = M`
     (verifying `replay(0..M) == root_M` so `H3` can reconstruct `N + 1` without rows M+1..N),
     and runs a 1-step sync where Trezor adopts `(N + 1, root_M)` via `pending_revert_tag`.

   * User manually re-enters any lost tail labels. *(Note: As tracked in [gaps.md](gaps.md#3-recovery-availability-and-stranded-devices),
     a subsequent seed-wipe walk across missing links M+1..N requires the post-MVP bridge walk
     (`target_counter` bound into `TAG_REVERT`) or an Evolu snapshot compaction step.)*

### Scenario 4: Accidental Out-of-Policy Fork (User Violated `1 wardd + 1 Trezor`)

* **Behavior:** `F5.2` / `F6.5` detects `root_evolu != stored_root` at `stored_counter` (or fails to
  land on `stored_head`) and refuses sync with an explicit `history_diverged` error in Suite (`H5.6`),
  keeping the Trezor's local state and offline queue safe.

* **Manual Resolution:** Automated `F7.5` LCA Rejoin and 3-way dead-branch re-add are deferred to
  WARD3. In MVP, the user either reconnects the Trezor to its original host until WARD3 ships
  or performs an explicit manual wallet-metadata re-initialization.

## 5. Forward-Compatibility Invariants (Zero-Migration Path to WARD3)

To guarantee that every Evolu store and Trezor head created in MVP upgrades seamlessly when the
**WARD Manager (`H4`)** and multi-device support launch in WARD3, MVP implementations **MUST**
enforce the following wire and storage rules without shortcuts:

1. **Production cryptography & encodings:** Use final SLIP-21 paths, `u32be` counters, `F4.1` hash
   domains (`0x00`–`0x03`), `AES-256-GCM` leaf/identity domains (`0x04` / `0x05`),
   `"tombstone"` encoding, and `105`-byte `F5.1` `T_body` preimages.

2. **Always emit `K_auth` alongside `"WARD MVP STEP v1"`:** Every MVP transition row stored in Evolu
   must include both the `K_auth` HMAC (`"WARD TRANSITION TAG v1" || T_body`) and the `"WARD MVP STEP v1"`
   `Ed25519` signature so WARD3 devices can walk MVP history via `K_auth`.

3. **WARD3 WM Onboarding Rule for Pre-Existing MVP Wallets (`N > 0`):** When `H4` launches in
   WARD3, existing MVP wallets will be at `stored_counter = N > 0` while the WM returns
   `"WARD WM UNREGISTERED v1"` and `wardd` holds zero historical WM receipts for steps 0 → N.
   WARD3 `F7.5` / `H5.5` MUST support **Initial MVP-to-WM Onboarding**: when `unregistered`, if
   Pass 1 verifies a contiguous genesis-anchored chain 0 → N landing on exact `stored_head`
   via `K_auth` tags (without requiring historical WM receipts for pre-enrollment MVP steps), the
   Trezor prompts the user to confirm onboarding existing wallet history (N changes) to the WARD
   Manager, emits `0 -> 0` enrollment, and re-signs steps 0 → N (or a future WM checkpoint
   enrollment) into the WM.

## 6. Implementation Task Split (`Mini-WARD`, `MVP1`, `MVP2`, `WARD2`, `WARD3`, `WARD4`)

Features by the **Phase** of the tasks below:

**Mini-WARD**:

* Offline address labels and BIP-388 policies kept on the Trezor (`F1`).

**MVP1**, without the WARD Manager:

* Encrypted entries: keyed entry paths and encrypted identities and values (`F2`, `F3.1`–`F3.2`).
* Merkle-verified storage: membership and absence proofs, insert and update roots on the Trezor,
  and the host's trie and proofs; pointers are not supported (`F4.1`–`F4.4`, `H2`).
* Chain verification and sync along a single history, no fork handling (`F5.1`–`F5.2`, `F6.1`,
  `F6.4`–`F6.5`, `H3`, `H5.1`–`H5.3`).
* Suite integration over Connect, and backup to the Evolu relay of Suite Sync (`H1` internal,
  `H7`).
* Deletion that removes the entry from the tree (`F4.5` purge).
* Suite screens for labels (`H6` labels).

**MVP2**, offline use and recovery:

* Offline queue for edits and deletions, with crash-safe head updates (`F7.1`, `F10.1`–`F10.4`,
  `F6.6`).
* Deletions queued offline, as tombstones (`F4.5` tombstones).
* One change per transition, with a basic conflict screen and the queue flush (`F7.3`, `H5.4`).
* Restore and export of all entries from the current head only (`F4.6`, `F4.8`).
* Offline and transport corner cases of the chain sync (`F5.4`).
* Migration of Mini-WARD policies into WARD (`F8`).
* Sync status in `wardd`, and Suite screens for the queue, policy backup and restore (`H5.6`,
  `H6` offline & recovery).
* **Unsupported:** reverts, so a lost unsynced tail cannot be reset. An optional simplified manual
  tail reset (`F7.4`, optional) can be added; left out, it is an [accepted gap](gaps.md#3-recovery-availability-and-stranded-devices).

**WARD2**:

* History transfer in constant memory (`F5.3`).
* Verification of nonce-bound WARD Manager attestations (`F6.2`).

**WARD3**:

* Per-application keys and key export (`F3.3`).
* Batches of 1–8 changes in one transition (`F7.2`).
* Manual reset after unsynced changes are lost, and reverts (`F7.4`).
* The WARD Manager: sessions, rejoin, roll-forward and replay protection (`F6.3`, `F7.5`–`F7.6`,
  `H4`, `H5.5`).
* The external adapter for HWI, Liana and Jade (`H1` external).

**WARD4**:

* The service channel (`F9`).
* File backup of the offline queue, and its Suite screens (`F10.5`, `S1`).

### 6.1 Firmware Tasks (`F1` – `F10`)

| Task ID | Component / Sub-Task | Phase | MVP Developer Guidance & Scope Delta | 
| ----- | ----- | ----- | ----- | 
| **`F1.1`–`F1.6`** | Mini WARD offline cache & BIP-388 policy reuse | **Mini-WARD** | Extend `F1.2` reader to accept `v2` records transparently (`F10.1`). | 
| **`F2`** | Keyed `entry_key` & `leaf_identity` encoding | **MVP1** | Implement exact `HMAC-SHA256(K_path, "WARD PATH v1" \|\| leaf_identity)` and big-endian lengths. |
| **`F3.1`–`F3.2`** | Global key set (`K_path`, `K_ident`, `K_data`) & `AES-256-GCM` | **MVP1** | Implement `0x04` (`sealed_identity`) and `0x05` (`sealed_content`) with `entry_key` AAD and 12 B CSPRNG nonces. | 
| **`F4.1`** | Canonical crit-bit leaf, branch, empty & value hashing | **MVP1** | Full MSB-first (`bit 0..255`) `0x00`–`0x03` hashing. | 
| **`F4.2`** | Membership proof verification & tombstone read | **MVP1** | Verify inclusion proofs and `"tombstone"` leaves; **omit `"pointer"` single-hop resolution** (reject `"pointer"` type). | 
| **`F4.3`** | Non-membership witness proof verification | **MVP1** | Full 32-byte width checks and crit-bit witness path verification. | 
| **`F4.4`** | Insert & update root calculation | **MVP1** | Full empty-insert, leaf-update, and witness-splice root math. | 
| **`F4.5` (purge)** | Physical deletion | **MVP1** | Remove the leaf through its proof, which `rust/trezor-ward` and the firmware already implement. |
| **`F5.1`** | Authenticated transition records | **MVP1** | Emit `K_auth` HMAC + `"WARD MVP STEP v1"` `Ed25519` sig (`u32be` counters). **Defer `"WARD WM STEP v1"` session sigs to WARD3.** | 
| **`F5.2`** | Complete chain verification & adoption | **MVP1** | Linear backwards `K_auth` walk N → M (or N → 0 on unallocated slot) + `pending_revert_tag` match. **Defer fork-rejoin triggers to WARD3.** | 
| **`F6.1`** | Durable per-wallet trusted heads | **MVP1** | Persist `(counter, root, pending_revert_tag, adoption_intent)` with fail-closed `no_root` and non-eviction. Omit `wm_signed_date`. | 
| **`F6.4`** | Synchronized head reconciliation | **MVP1** | Adopt and store the host's head once its chain checks out, however far it is: already there, one transition ahead, or several (the `F5.2` walk). **The WARD Manager's freshness states, and the setting to keep a head while the Manager is unreachable, come with WARD3.** | 
| **`F6.5`** | Anti-rollback counter & root guards | **MVP1** | Enforce `stored_counter` floor, equal-counter root match, Δ = 1 (batches of up to 8 come with `F7.2`), and tag-based claim settlement. **Defer WM checks to WARD3.** | 
| **`F4.5` (tombstones)** | Deletions queued offline | **MVP2** | Implement **tombstones** (`queued_tombstone` + `F4.4` update) for deletions held in the offline queue (`F10`). | 
| **`F4.6`** | Restore verified leaves into offline queue | **MVP2** | Support pinning verified leaves from current `stored_head` only (for `F8` policy restore onto new Trezor). **Defer historical-root restores to WARD3.** | 
| **`F4.8`** | Trie leaf enumeration / listing | **MVP2** | Implement root-verified full-wallet streaming + user-approved host export (rehydrates wiped Suite). **Defer filtered per-app & released-key listings to WARD3.** | 
| **`F5.4`** | Offline & transport sync corner cases | **MVP2** | Implement manager-free chain persistence rules only. **Defer cached WM attestations (`OFFLINE_CAUGHT_UP`) & WM race cases to WARD3.** | 
| **`F6.6`** | Atomic updates & `adoption_intent` WAL | **MVP2** | Full claim-before-offer ordering and idempotent `adoption_intent` boot replay. | 
| **`F7.1`** | Persistent pending edit & tombstone queue | **MVP2** | Backed by `F10` (`queued_change`, `queued_tombstone`, `pinned_copy`). | 
| **`F7.3`** | Claim settlement, conflict UI, & discard | **MVP2** | Tag-matched settlement + basic conflict screen (for `F8` convergence) + held-confirm discard. Omit WM session claim reclamation. | 
| **`F7.4` (optional)** | Simplified manual local tail reset | **MVP2** | A held reset `(N, root_N) -> (N + 1, root_M)` to the last state Evolu holds (`M_evolu < N_trezor`), adopted via `pending_revert_tag`. Left out, a lost unsynced tail is an [accepted gap](gaps.md#3-recovery-availability-and-stranded-devices). |
| **`F8`** | Migration from Mini WARD (`F1`) store | **MVP2** | Per-wallet on-device opt-in, lazy `v1 -> v2` slot upgrade, and policy replication into Evolu. | 
| **`F10.1`–`F10.4`** | Unified `v1`/`v2` `APP_WARD` queue & claim journal | **MVP2** | Coexist `v1`/`v2` schemas, ≥ 16-slot claim journal, and `stored_head` leaf pinning. | 
| **`F5.3`** | Paged history transfer & O(1) RAM bounds | **WARD2** | Constant-memory chunked pull and clean restart on disconnect/timeout. | 
| **`F6.2`** | Nonce-bound WM attestation verification | **WARD2** | Verify round nonces, WM public keys, and WM signatures on attestations. | 
| **`F3.3`** | Per-application `K_data(app)` & `WARDExportKeys` | **WARD3** | Defer per-app key derivation and key-export ceremony to WARD3. | 
| **`F6.3`** | WM session, read, & enrollment signatures | **WARD3** | Defer `"WARD WM SESSION/READ/ENROLL v1"` to WARD3. | 
| **`F7.2`** | `1..8` batch folding & proof validation | **WARD3** | Fold 1..8 items into one transition (≥ 3.2 KiB reply cap for `2.5 KiB` `F8` policies). Until then each change is its own transition. | 
| **`F7.4`** | Monotonic reverts | **WARD3** | Implement **Manual Local Tail Reset** (`N -> N + 1` carrying `root_M` when `M_evolu < N_trezor`), together with WM-attested & `WM_BEHIND` reverts. | 
| **`F7.5`** | Branch `Rejoin`, `Roll-forward`, & `Re-add` | **WARD3** | Defer LCA Rejoin, 2-pass WM Roll-forward, Force-Rejoin, and dead-branch re-add/closure to WARD3. | 
| **`F7.6`** | WM session & recovery replay protection | **WARD3** | Defer WM session-nonce replay tracking to WARD3 (`K_auth` + monotonic counter suffice in MVP). | 
| **`F9`** | Dedicated background service channel | **WARD4** | Defer secondary USB/UDP service channel to WARD4. | 
| **`F10.5`** | Encrypted standalone queue backup export/import | **WARD4** | Defer standalone file backup of uncommitted queue items to WARD4. | 

### 6.2 Host, Cloud, and UI Tasks (`H1` – `H7`, `S1`)

| Task ID | Component / Sub-Task | Phase | MVP Developer Guidance & Scope Delta | 
| ----- | ----- | ----- | ----- | 
| **`H1` (Internal)** | Suite `Connect` ↔ `wardd` in-process binding | **MVP1** | Direct internal Suite integration carrying WARD messages over Connect's lent wallet session. | 
| **`H2.1`–`H2.4`** | Keyless host Merkle trie & proof generation | **MVP1** | Full crit-bit trie builder, membership/witness proofs, and firmware test-vector parity. | 
| **`H3`** | Host history chain reconstruction | **MVP1** | Reconstruct linear `0 -> N` chains (plus `base_state = M` anchor on manual tail resets, with the optional `F7.4`) and verify `"WARD MVP STEP v1"` sigs. **Defer fork trees & WM receipt stores to WARD3.** | 
| **`H5.1`–`H5.3`** | `wardd` manager-free sync & Evolu persistence | **MVP1** | Sync Trezor against local Evolu head, verify `"WARD MVP STEP v1"` + replayed `to_root`, write Evolu row, then run 1-step device adoption. Omit all WM calls. | 
| **`H6` (labels)** | Trezor Suite WARD UX: labels | **MVP1** | Screens to add, edit and delete labels. |
| **`H7`** | Suite Sync Evolu owner & Quota Manager funding | **MVP1** | Derive isolated WARD Evolu owner via delegated Suite Sync key, fund via Quota Manager, and replicate encrypted records to Evolu Relay. | 
| **`H5.4`** | Queue flush & manual tail-reset driver | **MVP2** | Drive the queue flush loop, one change per transition, and the Scenario 3 manual tail-loss reset with the optional `F7.4`. | 
| **`H5.6`** | Sync status & recovery action API | **MVP2** | Report Evolu relay sync status, local counter, device counter, queued edit count, `tail_records_missing`, and `history_diverged`. | 
| **`H6` (offline & recovery)** | Trezor Suite WARD UX: queue, backup and restore | **MVP2** | A badge counting queued changes, with a button to flush them; opting in to policy backup (`F8`); restoring a wiped host (`F4.8`); and, with the optional `F7.4`, the warning before a manual tail reset. **WM freshness dates and the fork and roll-forward wizards come with WARD3.** |
| **`H1` (External)** | Standalone `WARD Adapter` & loopback IPC server | **WARD3** | Defer loopback daemon socket and external adapter for HWI, Liana, and Jade to WARD3. | 
| **`H4.1`–`H4.10`** | WARD Manager Cloud Service (DB, KMS, routes) | **WARD3** | **100% deferred to WARD3** (zero backend deployment beyond existing Suite Sync Evolu + Quota Manager). | 
| **`H5.5`** | Fork rejoin, roll-forward, & dead-branch driver | **WARD3** | Defer to WARD3; in MVP, surface explicit `history_diverged` error if conflicting Evolu branches appear. | 
| **`S1`** | Suite standalone local queue backup UX | **WARD4** | Defer local file backup UX for uncommitted offline edits (`F10.5`) to WARD4. | 

## Related

* [WARD Architecture](implementation/architecture.md)

* [F7 Batching, reverts, and branch recovery](implementation/f7-rollback-batching.md), [F8 Migration](implementation/f8-migration.md), and [F10 Unified offline queue](implementation/f10-offline-queue.md)

* [WARD Security Gaps](gaps.md)