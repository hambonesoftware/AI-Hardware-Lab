# TOZO NC3 experiment ledger

## Evidence

User reported a successfully discovered B610 service with command B611 and notification B612, plus B510 and an additional proprietary service. A dedicated smart-case service was not found. The observed product mark CB0D matches PairFree's app-derived TOZO NC3 entry (unified BLE stack, BES2600IHC3-4X). PairFree lists ANC, EQ and other earbuds features but **not case or wallpaper support** for both NC3 profiles. A separate smart-case service exists for other models: 000001ff-3c17-d293-8e48-14fe2e4da212. No known case-batch rows for the CB product are present in the pinned table. These are source-derived clues and user observations, not proof that the physical display is unprogrammable.

| ID | Hypothesis / action | Status |
|---|---|---|
| NC3-001-enumerate | Enumerate all exposed GATT services and characteristics with properties. | Complete; screenshot corroborates real phone enumeration. |
| NC3-002-notifications | Passive B612 monitor for a bounded interval; no vendor packets. | Ready; 45-second approved notification-only test. |
| NC3-003-case-scan | Compare case open/closed and buds inside/outside while observing case-specific advertising; no commands to a case. | Candidate; needs a new locally installed and approved scan capability. |

NC3-001 completed on physical hardware; no case-control claim. Log each processed result path, digest, observations and limitations here; do not overwrite past results. If an experiment result is incomplete, document the failure and test an evidence-based correction instead of claiming success.

## Pinned research

- [PairFree TOZO protocol](https://github.com/Omega-Destroyer/PairFree/blob/62990bd4dc517e19bcc2064effc7c6f1b270fab6/docs/tozo/PROTOCOL.md)
- [PairFree product command profiles](https://github.com/Omega-Destroyer/PairFree/blob/62990bd4dc517e19bcc2064effc7c6f1b270fab6/data/tozo/commands.json)
- [PairFree product database](https://github.com/Omega-Destroyer/PairFree/blob/62990bd4dc517e19bcc2064effc7c6f1b270fab6/data/tozo/server_products.json)
- [tozo-control code](https://github.com/GabriWar/tozo-control/blob/eb40bdf22203078aa635e8c61d960538f679cfab/tozo_control.py)
- [CoreBluetooth characteristic discovery](https://developer.apple.com/documentation/corebluetooth/cbperipheral/discovercharacteristics(_:for:))
- [Apple background restrictions](https://developer.apple.com/library/archive/documentation/NetworkingInternetWeb/Conceptual/CoreBluetooth_concepts/CoreBluetoothBackgroundProcessingForIOSApps/PerformingTasksWhileYourAppIsInTheBackground.html)
- [Pythonista objc_util](https://omz-software.com/pythonista/docs-3.4/py3/ios/objc_util.html), [Pythonista cb](https://omz-software.com/pythonista/docs-3.4/py3/ios/cb.html)

### Protocol candidates (research only, not execution instructions)

The public reverse-engineering sources describe a unified frame with a group byte, command byte, length, payload and payload-only 8-bit checksum. The reported firmware and battery GETs are source-derived, but not validated on this physical NC3. Do not send them in phase 1. PairFree's smart-case clock sync is a write; not authorized. No firmware operations, fuzzing, settings changes or physical modifications. Correct Objective-C selector: discoverCharacteristics:forService:, Pythonista discoverCharacteristics_forService_(None, service).

### Public data boundary

The repo is public. Never include a phone-specific peripheral UUID, manufacturer address, precise timestamps, non-public device data, raw packet contents, token, or arbitrary log/error text. The local agent publishes only allowlisted diagnostic metadata after review. The user can share particular additional evidence privately if necessary, after reviewing it.

### Agent maintenance — v1.1
Static API review identified blocking dialogs in main-thread button callbacks. Updated scheduling and cancellation handling without changing the diagnostic allowlist or pending plan. Host mock tests check the ordinary script entry point, approval/cancel, duplicate taps, stop/close and public upload consent; real Pythonista and BLE testing are still pending.

### Standalone distribution — v1.1
First phone launch showed a missing sibling module (lab_core), not a BLE failure. Generated a single script from unchanged modular sources; 34 desktop tests passed, including standalone launch with stubs and approval/cancellation cases. No hardware result yet.

### NC3-001 phone attempt and v1.2
User screenshot verified Pythonista UI launch, local device target saved, and startup AttributeError before any BLE state/enumeration. Exact failing line was not exposed; pointer conversion is a suspected cause. Changed pointer handling to accept ctypes and integer representations, used documented three-argument central initializer, hardened cleanup and added local startup details; no new vendor writes. 37 host tests passed including native bridge mocks. Retry succeeded (see below).

### NC3-001 device result (v1.2)
Verified from the operator's private on-device result screen; no raw result uploaded yet. Bluetooth powered on (5), connection succeeded on attempt 1, discovery finished complete and a local result was saved. Observed services and characteristic property bitmasks:

| Service | Characteristic | Properties (decimal) |
|---|---|---:|
| B610 | B612 | 16 (notify) |
| B610 | B611 | 4 (write without response) |
| B610 | B512 | 18 (read, notify) |
| B610 | B511 | 28 (write without response, write, notify) |
| B510 | B511 | 28 |
| B510 | B512 | 18 |
| 86868686-8686-8686-8686-868686868686 | 97979797-9797-9797-9797-979797979797 | 24 (write, notify) |

No dedicated smart-case service exposed by the connected peripheral. The proprietary service warrants research; properties alone do not establish its purpose. No writes or subscriptions to that service authorized. NC3-002 monitors documented B612 notifications for 45 seconds, no vendor packet, and the operator may open/close the case while maintaining the earbuds connection. No evidence yet about case pixel control. No screenshot, run identifier or precise timestamps reproduced publicly.

### Proprietary UUID cross-check (research only)
The same 8686 service and 9797 characteristic appear in a [reported EarFun Wave Pro GATT capture](https://discourse.nixos.org/t/bluetooth-headset-pairing-complete-on-pc-but-not-headset/59347), a headset without a charging-case display. This is comparative evidence that the pair is not unique to display-equipped products; it does not prove its function on NC3. Do not send any commands to this undocumented service. Continue with the documented B612 notification experiment.
