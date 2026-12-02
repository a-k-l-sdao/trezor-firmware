# ASI testnet E2E log

Appended by `asi/scripts/testnet-e2e`. Emulator signing only; no secrets are recorded.

Entries dated 2026-12-02 before the coin-type correction used `m/44'/9999'/...` (Bitcoin God's
coin type, used by mistake; see ADR-0001). The firmware now derives `m/44'/9998'/...`.

## 2026-12-02 21:22 UTC — blocked on funding

- Commit: `24ea60de07`
- Sender: `11112sGTEseHieJaU3eZ1A9JscV38owedhNeM9PGro9yyBPvoANBDS` (balance 0, needs 101000000000000000)

## 2026-12-02 21:32 UTC — blocked on funding

- Commit: `80f3dca039`
- Sender: `1111Jkan6jS53C98iMRTy9oAb9BfZDo2HV5ddvEpw32Ep292zJ6AB` (balance 0, needs 101000000000000000)

## 2026-12-02 21:35 UTC — finalized

- Commit: `80f3dca039`, emulator model `T2T1`
- Sender `11112sGTEseHieJaU3eZ1A9JscV38owedhNeM9PGro9yyBPvoANBDS` → recipient `11112fC8WQe6H35FYgG8LxASwRKD1F6GzW63dK46aYNrj5VmtZkywP`, 1000000000000000 base units (0.001 ASI); phloPrice 100000000000, phloLimit 1000000, validAfterBlockNumber 51260
- Deploy ID: `304402206c8170675e4473e75462c835526f7866f8aa50a2a97661e2d64a51fd138b3b1902200b52e97e0453cf6696d6de0135ac2d616c1267b8f186c857a6bd03165ad43f05`
- Block: `0d1528da41d8b50c9ac4df0fbc06d5fb10a05a829718bb49bc88f8eee519646f`
- Explorer: https://explorer.testnet.asichain.io/ (search the deploy ID)
- Sender balance 100000000000000000000 → 99957520100000000000 (spent 42479900000000000); recipient 0 → 1000000000000000
- Resubmitting the same body: HTTP 200 `Success!
DeployId is: 304402206c8170675e4473e75462c835526f7866f8aa50a2a97661e2d64a51fd138b3b1902200b52e97e0453cf6696d6de`
- Submissions this run: 2
