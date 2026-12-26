# AI Hardware Lab — Pythonista MVP v1.2

A human-approved, structured diagnostic loop for Bluetooth peripherals. First target: TOZO NC3. No vendor command transmission or firmware writes in v1.

## Setup on iPhone

1. Download [AI_Hardware_Lab.py](AI_Hardware_Lab.py) and open it in Pythonista. Run that one file; no sibling modules or ZIP extraction needed. Keep Pythonista visible and the phone awake during tests. Developers can alternatively use the modular source files; regenerate the standalone script with `python3 build_standalone.py` after any source changes.
2. Tap **Set device UUID** and enter the iOS peripheral identifier observed on your phone. It is stored in the device Keychain, not in source or logs. If needed, first connect the headphones with nRF Connect as in the prior successful test.
3. **Local baseline** → **Approve & run**. Review the JSON and tap Run read-only test. The agent discovers services and characteristics, including their properties, and saves the local, timestamped result.
4. For autonomous coordination create a [fine-grained GitHub token](https://github.com/settings/personal-access-tokens/new) restricted to **hambonesoftware/AI-Hardware-Lab**, with repository Contents read/write and the smallest useful expiration. Do not share the token in chat. Tap **Set GitHub token** in the app and paste it there. Revoke the token at any time in GitHub settings. This action only stores the token in iOS Keychain.
5. **Fetch plan** loads the current plan and displays its SHA256. **Approve & run** requires local consent every time. **Upload summary** displays a second approval, then sends a stripped, public report to a unique results path. The result JSON omits raw captures, device identifiers, credentials, precise local run timestamps, and error text. GitHub commit history can publicly reveal commit attribution (including author information) and upload time; public copies may persist. Raw data is kept in Pythonista Documents/AI-Hardware-Lab-results. Do not commit those files. You can select a saved result in the app and retry upload if networking was unavailable.

## Workflow

Read and approve the current JSON at [tests/pending.json](tests/pending.json). Local tests are bounded and only permit device enumeration or B610/B612 notification listening (the latter activates standard CCCD subscriptions, not a vendor command). No arbitrary Python from GitHub, no scanning persistence in the background, no raw hex transmit, no B510 or other firmware access. Raw transmission requires a future explicit command-specific approval, code revision and local test; not present in the MVP. The local decoder records a tentative checksum and raw packet hex, but does not assert the protocol is verified.

The monitoring assistant polls public summaries and records the result in [the experiment ledger](docs/EXPERIMENTS.md). Each result is immutably named by experiment and run ID; the agent never updates existing result files. A failed upload after an uncertain response may mean it exists already; review repository results before repeating. Pythonista cannot run in the background indefinitely, and cloud services cannot initiate physical Bluetooth tests on your phone. Keep the app active and use local approvals. New plans are fetched on demand. Internet is needed for GitHub fetch and upload but not local baseline.

## v1.1 maintenance
Blocking approval dialogs, password entry and network calls now use Pythonista’s interpreter thread, and CoreBluetooth lifecycle remains on the UI thread. One operation may run at a time. Stop or close cancels pending unsubmitted operations; an already-approved network commit may still complete. See [Pythonista UI documentation](https://www.omz-software.com/pythonista/docs-3.4/py3/ios/ui.html).

## Host test
`python3 -m unittest -v`; `python3 -m py_compile lab_core.py lab_ble.py hardware_lab.py test_lab_core.py test_hardware_lab.py`. Host tests validate schema, transport mock, redaction, and simulated UI approvals, cancellations and duplicate-button behavior; iOS callback behavior, real BLE, permissions, radio and actual case behavior require first device run.

See [experiment ledger](docs/EXPERIMENTS.md). No hardware test claimed.
