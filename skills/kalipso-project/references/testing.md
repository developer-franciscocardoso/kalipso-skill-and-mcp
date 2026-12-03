# Android PDA test workflow

## Lab and device selection

Use the existing project virtual environment. From the project root:

```powershell
$python = 'tools/kalipso-mcp/.venv/Scripts/python.exe'
& $python tools/kalipso-mcp/setup_emulator.py --api 30
```

The bootstrap downloads pinned, checksum-verified Google archives to an
isolated folder. It does not replace Kalipso's SDK. It provisions a
720x1440 AVD. API 30 is Android 11; API 33 is Android 13. Start with
`emulator_start("LogisticaPDT_API30")`, then poll device state until ready.
`emulator_stop` rejects physical devices. Never wipe an existing AVD merely
because a test fails. Fresh installation and upgrade are separate tests.

Observed locally: the API 33 image has no ARM translator and rejects this
ARM-only APK. API 30 installed and launched it. The PM84 is Android 13.
Recheck current APK ABIs and runtime before deciding compatibility.

## Scanner modes

`android_scan` supports:

- `keyboard`: printable ASCII into the focused field, optional ENTER/TAB
  suffix. Leading zeros are preserved. Percent signs, Unicode and control
  characters are rejected because ADB input text cannot represent them
  reliably. This models keyboard-wedge delivery, not optical decoding.
- `broadcast`: explicit package, action, data_key and string extras.
  Configure these from the actual app/terminal contract. A successful
  broadcast command does not prove that the app received the scan.
  Follow it with a UI or exported-data assertion.

For Zebra DataWedge, the standard data key is
`com.symbol.datawedge.data_string`; common extras include
`com.symbol.datawedge.source=scanner` and
`com.symbol.datawedge.label_type`. The action is app/profile-specific.
This tool implements broadcast delivery, not startActivity/startService,
raw byte arrays, GS1 token bundles or the actual DataWedge service.

Point Mobile supports keyboard events, SDK user messages and intent output.
Confirm the configured mode on the device. Do not substitute invented intent
keys for native Kalipso/Point Mobile SDK callbacks. Vendor SDK integration
requires the real terminal; generic Android emulators do not include it.

Sources:
- https://techdocs.zebra.com/datawedge/latest/guide/output/intent/
- https://www.pointmobile.com/data/bbsData/17561978461.pdf
- https://android-developers.googleblog.com/2020/03/run-arm-apps-on-android-emulator.html

## Repeatable scenarios

The MCP `android_run_scenario` validates before execution. Default
`dry_run=true` performs no device actions. Set false for authorized tests.
The CLI uses the same engine:

```powershell
& $python tools/kalipso-mcp/run_scenario.py scenario.json `
  --serial emulator-5580 --execute
```

Scenario shape (replace example selectors using observed UI evidence):

```json
{
  "name": "single barcode",
  "package": "verified.application.package",
  "steps": [
    {"action": "tap", "selector": {"resource-id": "verified-input-id"}},
    {"action": "scan", "value": "0001234567890", "suffix": ""},
    {"action": "assert", "selector": {"text": "0001234567890"}}
  ]
}
```

Supported actions: launch, tap, text, key, scan, assert, assert_absent, wait,
dismiss_keyboard and assert_export. Selectors match exact text, resource-id,
content-desc, class, package and/or observed bounds. Tap requires
exactly one enabled node. Assertions retry up to their timeout. Unknown
actions/fields and invalid payloads fail validation. Mutating steps stop if
the target package is no longer visible. Scenarios stop on first failure;
reports include durations plus final screenshot, hierarchy and bounded logs.
Capture failures are reported independently. A passing command-only scenario
does not establish application correctness: always assert expected results.

Kalipso can expose button bounds behind the keyboard. Use dismiss_keyboard
before non-input taps; the harness rejects taps while the keyboard is shown.
Bounds selectors are a fallback for unlabeled icons, tied to the observed
screen size. Prefer stable labels/resource IDs whenever they exist.

Saved scenarios are under `tools/kalipso-mcp/scenarios`:
- scanner-probe.json: repeatable harness self-test on the separate probe app.
- duplicate-barcode.json: expects Registos with one existing synthetic row;
  adds a duplicate and asserts two rows, at 720x1440.
- export-regression.json: expects Linhas Doc. with two synthetic rows;
  reproduces the observed export SQL error. Failure is currently expected.

For exact CSV verification, add an assert_export step with remote_path,
delimiter, encoding and expected_rows (all cell values are strings).
The probe scenario provides a complete runnable example. Its configurable
intent test is not a claim that Point Mobile's SDK callback was emulated.

## Barcode/quantity/export coverage

Build cases from actual app behavior and agreed rules:

- One scan with a known quantity; leading zeros preserved.
- Repeated identical and different scans; verify the app's accumulation rule.
- Blank/unknown barcode, maximum length, punctuation and GS1 data where used.
- Zero, negative, decimal and very large quantity; check accepted/rejected
  values against requirements instead of assuming business rules.
- Wrong focus, ENTER/TAB suffix, rapid repetitions and interrupted entry.
- Save/reopen, restart and export after multiple records.
- Export format, delimiter, encoding, decimal separator, header, row count,
  order, duplicate handling, filename and destination.

Use `android_list_exports` to discover the real shared-storage destination.
Use `android_pull_export` to copy it to local evidence and record SHA-256.
Compare exact synthetic barcodes and quantities against parsed export rows.
Private app storage is not exposed by these tools. If export uses a document
provider, use the app's observed picker/share flow to choose a test folder.
API 30 may deny ADB access to Android/data. On the isolated test emulator,
emulator_debug_root can enable debugging access; it refuses physical PDAs.

Physical-only checks: actual printed barcodes, damaged labels, scan distance,
trigger buttons, symbology settings, vibration/beeps, vendor SDK callbacks,
and sustained scan throughput. Never infer these from injected text/intents.
