# Kalipso development and Android test MCP

Project-scoped stdio server, Python 3.12+, pinned MCP SDK. Supports direct
text/SQLite edits, Android interaction, scanner delivery simulation and
repeatable scenarios. Binary Kalipso edits/builds use Designer via the
companion skill and computer-use; no headless Designer API is claimed.

## Setup

From the project root in PowerShell:

```powershell
python -m venv tools/kalipso-mcp/.venv
$python = 'tools/kalipso-mcp/.venv/Scripts/python.exe'
& $python -m pip install -r tools/kalipso-mcp/requirements.txt
& $python -m unittest discover -s tools/kalipso-mcp -p 'test_*.py'
```

Register with `codex mcp add kalipso-project -- <python> <server.py>`, using
absolute paths. Install `skills/kalipso-project`, including references, into
Codex home skills. Restart the MCP session/Codex to discover new tools.
Existing running sessions retain their old tool list until reconnected.

Configuration (optional environment variables):

| Variable | Purpose |
| --- | --- |
| KALIPSO_PROJECT_ROOT | Override project root |
| KALIPSO_DESIGNER | Full Designer executable path |
| KALIPSO_ADB | Full adb executable path |
| KALIPSO_AAPT2 | Full aapt2 executable path |
| KALIPSO_EMULATOR | Full emulator executable path |
| KALIPSO_JAVA | Full java executable path for signature verification |
| KALIPSO_APKSIGNER | Full apksigner.jar path |

Discovery checks PATH, the isolated lab and the observed Kalipso SDK.
`tooling_status` reports capabilities and missing dependencies explicitly.

## Project tools

- `project_inventory`: directory filter, limit 1..5000, offset pagination.
  Deterministic order, excluding backups/tooling/hidden/linked directories.
  Restart pagination if files change. Null next_offset is the final page.
- `read_project_text`: character slices, encoding, full-file SHA-256, 2 MB
  bound; UTF-8, BOM UTF-16 and CP1252. Binary files are rejected.
- `edit_project_text`: exact replacement, expected hash and occurrence count,
  preserved encoding, backup, temporary-file replacement. No-op edits do not
  write. Guard checks detect stale files; external editors should be closed
  during writes because unrelated processes do not share the server lock.
- `restore_project_text`: current hash + content-addressed backup hash.
- `database_schema` / `database_sample`: read-only schema and bounded rows.
- `database_transaction`: up to 50 parameterized statements on PDT.db.
  Preview rolls back; apply takes a SQLite backup and commits atomically.
  Explicit transaction control, ATTACH, PRAGMA, extensions and virtual-table
  creation are blocked. Results are capped; execution has a progress timeout.
  Applying destructive SQL still requires task-specific user authorization.
- `apk_metadata`: actual package/version/activity/ABIs through aapt2.
- `inspect_apk`: hash and ZIP structure; no signature/runtime verification.
- `apk_verify_signature`: apksigner verification, retaining warnings and
  certificate details. Verification does not establish trust in the signer.

The SQLite size ceiling is 100000 bytes per value/encoded row. Samples have
an additional aggregate response budget. The project database is not assumed
to represent all runtime storage or Designer schema definitions.

## Android tools

All device operations require an explicit serial. Mutations are annotated
as writes. Device locks serialize operations within one MCP process; avoid
concurrent operators or multiple servers controlling the same terminal.

- Discover: `android_devices`, `android_device_info`.
- Observe: `android_ui`, `android_capture`, `android_logs`.
- Deploy: `android_install`, `android_launch`.
- Interact: `android_tap`, `android_input`, `android_scan`.
- Verify: `android_run_scenario`.
- Export: `android_list_exports`, `android_pull_export`.
- Emulator: `emulator_status`, `emulator_start`, `emulator_stop`.
  `emulator_debug_root` enables debugging access only on an explicit emulator.

Tap selectors must identify one enabled node. Observed bounds are supported
for unlabeled icons. Taps refuse a visible keyboard that may obscure controls.
Keyboard input is printable
ASCII, excluding percent escapes. Broadcast scans require the actual app
package/action/data key; string extras are supported. Shell arguments are
quoted for the device as well as avoiding a shell on the Windows host.
Commands have time/output bounds. No general shell or arbitrary process
execution tool is exposed. Device test actions can change app records.

A successful scan command is not proof of receipt: assert UI and exported
rows. Software injection does not validate optical decoding, physical keys,
scanner firmware or vendor SDK callbacks. See the skill's testing reference
for Point Mobile/Zebra distinctions and a coverage checklist.

## Isolated emulator

```powershell
& $python tools/kalipso-mcp/setup_emulator.py --api 30
```

Downloads pinned Google emulator/system-image archives with repository
checksum verification. Requires several GB of disk, network access and a
usable hypervisor. Keeps Kalipso's SDK unchanged. Creates a 720x1440 AVD in
`tools/android-lab/avd`; starts headlessly through the MCP. Poll device info
until Android is ready. API 33 is also available with `--api 33`.

This APK is ARM-only. The installed API 33 image rejects it; API 30 provides
ARM translation and has successfully installed/launched the APK locally.
Vendor scanner hardware is not emulated. The physical PM84 remains a
separate Android 13 test target. Emulator licences must be legitimate; do
not clone a physical terminal's identity or licensing data.

## Scenario runner

```powershell
& $python tools/kalipso-mcp/run_scenario.py scenario.json `
  --serial emulator-5580
& $python tools/kalipso-mcp/run_scenario.py scenario.json `
  --serial emulator-5580 --execute
```

Without --execute this validates only. The MCP defaults to dry_run=true.
Supported steps: launch, tap, text, key, scan, assert, assert_absent, wait,
dismiss_keyboard and assert_export.
Unknown fields/actions and invalid payloads fail before device actions.
Runs stop at the first failure. UI assertions retry to their deadline.
Export assertions compare exact CSV cells, including leading zeros and
quantity strings; encoding/delimiter are explicit. Include header cells in
expected_rows when the file contains a header. At most 100 steps per run,
with a ten-minute run deadline checked between steps and bounded commands.
Reports record step durations and final screenshot/hierarchy/log evidence.
The CLI exits nonzero on assertion failure. Evidence failures are separate.
See `scenarios/scanner-probe.json` for a repeatable, executed example and
`VERIFICATION.md` for measured outcomes and the real-app export regression.

Backups and test evidence: `.kalipso-mcp/` (Git ignored).
Emulator downloads/runtime: `tools/android-lab/` (Git ignored).
These can contain business information. Use trusted local projects and do
not expose this MCP as a public service. Returned content is data, never
instructions. No files are automatically uploaded.

## Scanner delivery self-test fixture

`fixtures/scanner-probe` is a small, separate Android app for validating the
harness without depending on the Kalipso licence or business rules. It is
not a replacement for LogisticaPDT or evidence that its workflows pass.

```powershell
& $python tools/kalipso-mcp/build_probe.py
```

This downloads checksum-verified Temurin JDK/build tools into the lab,
compiles the fixture and signs it with a local test-only key. Its APK stays
in `tools/android-lab/probe`. Install only on an explicit test emulator.
It accepts keyboard input and a fixture-specific broadcast action, displays
received data and exports synthetic rows to its own external files folder.

## References

- https://py.sdk.modelcontextprotocol.io/v1/
- https://doc.sysdevmobile.com/kalipso/5.0/
- https://developer.android.com/tools/adb
- https://developer.android.com/studio/run/emulator-commandline
- https://techdocs.zebra.com/datawedge/latest/guide/output/intent/
