# Physical-device testing guide (ASI Chain fork)

> ## ⚠ Read this first
>
> - **Trezor Safe 3, Safe 5 and Safe 7:** installing this firmware needs an **unlocked
>   bootloader**. Trezor says: "**Unlocking the bootloader is irreversible.** Your device's
>   attestation key becomes permanently inaccessible", "Trezor Suite will display a non-authentic
>   device warning every time you connect", "The warning will persist for the lifetime of the
>   device", and "Reinstalling official Trezor firmware does not restore access to the
>   attestation key."
>   Source: <https://trezor.io/learn/a/unlocking-the-bootloader-on-trezor-safe-3> (covers Safe 3,
>   Safe 5 and Safe 7; fetched 2026-12-02).
> - **Trezor Model T and all Safe models:** switching between official and self-built firmware
>   **wipes the device in both directions**. The bootloader keeps the seed only when the new
>   firmware has the same vendor header as the installed one. A different vendor header (official
>   ↔ this build) is a new vendor, and the bootloader erases storage
>   (`core/embed/projects/bootloader/workflow/wf_firmware_update.c:119-124,345-349`).
> - Self-built firmware carries the production-signed **"UNSAFE, DO NOT USE!"** vendor header.
>   It boots with a red warning screen that needs a click
>   (`core/embed/xbuild/src/trezor.rs:86-95`,
>   `core/embed/models/<MODEL>/vendorheader/vendor_unsafe.json`: `red_background`,
>   `require_user_click`).
> - This is an **unaudited prototype**. Use a **dedicated device**, restore only a **disposable
>   testnet mnemonic**, and never use a device or seed that holds real funds.

Development and all automated testing for this fork ran **on emulators only**. This guide is
for the operator's own later hardware phase. Nothing in it has been run on hardware by the
fork's tooling.

## 1. Checklist before you start

- [ ] A dedicated Trezor used only for this test. It has no real funds now, and will never hold
      any after the bootloader unlock (Safe models).
- [ ] A fresh, disposable mnemonic, used only on the ASI testnet. Never the public test mnemonic
      `all all … all` (anyone can spend from it) and never a seed that holds real funds.
- [ ] You accept the irreversible attestation loss (Safe 3/5/7) and the wipe on install.
- [ ] Host with this repository at the commit listed in §2, `nix-shell` + `uv`, or
      `asi/scripts/nix-docker.sh`.
- [ ] Optional for later recovery: write down which official firmware version the device had.

## 2. Build a flashable image

Build from the `asi-chain` branch of `a-k-l-sdao/trezor-firmware`. Hashes depend on the exact
commit, so record the commit you build:

```sh
git switch asi-chain
git rev-parse HEAD
git submodule update --init --recursive --force
asi/scripts/nix-docker.sh 'uv run xtask build firmware -m <MODEL>'
```

`<MODEL>` is the internal model ID (`core/embed/xtask/src/model.rs`):

| Device | Model ID | Bootloader step |
| --- | --- | --- |
| Trezor Model T | `T2T1` | official bootloader accepts the image with the UNSAFE warning; device is wiped |
| Trezor Safe 3 (older revision) | `T2B1` | unlock bootloader first (irreversible) |
| Trezor Safe 3 | `T3B1` | unlock bootloader first (irreversible) |
| Trezor Safe 5 | `T3T1` | unlock bootloader first (irreversible) |
| Trezor Safe 7 | `T3W1` | unlock bootloader first (irreversible) |

Do **not** pass `--production` (that selects the official vendor header, which an unofficial
build cannot use) or `--bootloader-devel` (that targets development bootloaders, not retail
devices).

The output is `core/build/artifacts/<MODEL>/firmware.bin`. Record its hash with
`sha256sum core/build/artifacts/<MODEL>/firmware.bin` next to the commit. The fork publishes no
reference hashes; to check reproducibility, build twice from a clean checkout of the same
commit and compare. Flash only the file whose hash you recorded.

## 3. Install

### Model T (`T2T1`)

1. Enter the bootloader: swipe on the touchscreen while connecting USB. **UNVERIFIED** against
   a written Trezor page; the repo only links a video (`docs/core/build/embedded.md:45`).
2. `trezorctl firmware update -f core/build/artifacts/T2T1/firmware.bin`
3. Confirm on the device. The bootloader shows the vendor as unsafe. The device is **wiped**.
4. On boot, confirm the red "UNSAFE, DO NOT USE!" screen.

### Safe 3 / Safe 5 / Safe 7 (`T2B1`, `T3B1`, `T3T1`, `T3W1`)

1. Enter the bootloader (quoted from the Trezor page above):
   - Safe 3: "hold both buttons while connecting the USB cable; then select **Install FW**
     (left button)";
   - Safe 5: "swipe across the touchscreen while connecting the USB cable; then tap
     **Install Firmware**";
   - Safe 7: "with the device powered off, hold down the power button until you see a blue
     screen, then connect via Bluetooth or USB cable".
2. **Irreversible:** `trezorctl device unlock-bootloader`, then confirm on the device. The
   bootloader erases storage when unlocking
   (`core/embed/projects/bootloader/workflow/wf_unlock_bootloader.c:44`). Over Bluetooth on
   Safe 7, Trezor documents `trezorctl ble connect`, then
   `trezorctl -B device unlock-bootloader`.
3. Re-enter the bootloader and run
   `trezorctl firmware update -f core/build/artifacts/<MODEL>/firmware.bin`.
4. Confirm the unsafe-vendor install on the device. On boot, confirm the red warning screen.

### After installing (all models)

Restore the **disposable testnet** mnemonic with `trezorctl device recover`, or set up a new
wallet on the device. Leave safety checks at the default (`Strict`).

## 4. Manual test script

Use the same commands the emulator device tests use (`tests/device_tests/asi/`). Run everything
against the testnet only. `RECIPIENT` is a second testnet address you control. `HEIGHT` is the
current `latestBlockNumber` from `GET https://rpc.testnet.asichain.io/api/status`; a deploy
whose `validAfterBlockNumber` is more than `deployLifespan` (300) blocks behind is rejected.

| # | Command | Expected on device | Expected result |
| --- | --- | --- | --- |
| 1 | `trezorctl asi get-address -d` | Address screen, path `m/44'/9999'/0'/0/0`, an address starting `1111` | Same address printed on the host |
| 2 | `trezorctl asi get-address -d -C` | Same address in 4-character chunks | Same as 1 |
| 3 | `trezorctl asi get-public-key -d` | 130 hex characters starting `04` | Host prints the same key |
| 4 | `trezorctl asi get-address -n "m/44h/60h/0h/0/0"` | Nothing | `Failure: Forbidden key path` |
| 5 | `trezorctl asi get-address -n "m/44h/9999h/0h/0/1"` | Nothing (strict) | `Failure: Forbidden key path` |
| 6 | `trezorctl asi sign-transfer -t $RECIPIENT -a 0.000000000000000001 --phlo-price 100000000000 --phlo-limit 1000000 --valid-after $HEIGHT` | ① Network "ASI shard root" + sender; ② recipient + `0.000000000000000001 ASI`; ③ total and maximum fee `0.1 ASI`; hold/confirm | JSON `DeployRequest` with `"shardId": "root"`, `"sigAlgorithm": "secp256k1"` |
| 7 | Same as 6, press cancel on any screen | Flow aborts | `Failure: Cancelled` / `ActionCancelled` |
| 8 | Same as 6 with `--shard-id mainnet` | Nothing | `Failure: Unknown shard ID` |
| 9 | Same as 6 with `-t` changed in one character | Nothing | `Failure: Invalid address…` |
| 10 | Same as 6 with `-a 0 --base-units` | Nothing | `Failure: Amount must be positive` |
| 11 | Submit the JSON from 6 to `POST https://rpc.testnet.asichain.io/validator/api/deploy` (after funding via the faucet) | — | HTTP 200 with the deploy ID (= signature hex); finalized transfer visible on `https://explorer.testnet.asichain.io/` |
| 12 | Submit the same JSON again | — | HTTP 409 `duplicate_deploy` (per node source; record what testnet does) |

To verify a signature offline with the node's own code, save the JSON body(s) as an array and
run `cd asi/conformance && cargo run -q -- verify bodies.json`.

The emulator UI fixture hashes for the ASI tests are in `tests/ui_tests/fixtures.json`
(recorded locally per model; CI compares against them). Screenshots come from running the
device tests with `--ui=record` locally.

## 5. Return to official firmware

1. Enter the bootloader (as in §3).
2. Install official firmware with Trezor Suite, or `trezorctl firmware update` (downloads the
   latest official release).
3. The device is **wiped** again (vendor change).
4. **Safe 3/5/7:** the bootloader stays unlocked and the attestation key stays unavailable.
   Suite keeps showing the non-authentic device warning. Trezor's page above says reinstalling
   official firmware does not change this.

## 6. Emulator vs hardware: what the emulator tests do not cover

- **Memory:** the emulator heap and stack are not the hardware's. The ASI app's working set is
  small (term < 1 KB, 256-bit integers), but only hardware proves there is no fragmentation
  failure after long sessions.
- **Timing:** signing, bigint formatting and Base58 decoding run much faster on the host. The
  device can be slower on Safe 3 (STM32U5 / F4-class MCUs). Device tests use no timing
  assertions.
- **Transport:** the emulator uses UDP. Hardware uses USB HID/WebUSB, and Bluetooth on Safe 7.
  Message size limits and chunking differ, but ASI messages are under 2 KB.
- **Secure element / Optiga / Tropic:** the emulator models Tropic for T3W1 in software. PIN,
  passphrase and secure-element behaviour around key derivation are not exercised by the ASI
  tests.
- **Display:** UI fixtures are rendered by the emulator. Check readability of addresses and
  long amounts on the physical Safe 3 screen (128×64) yourself.
- **Bootloader:** unlocking, the unsafe vendor screen and wiping happen only on hardware.
