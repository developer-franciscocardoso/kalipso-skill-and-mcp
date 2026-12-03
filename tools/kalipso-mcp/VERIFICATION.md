# Verification - 2026-12-02

## Implemented and checked

28 MCP tools are registered by the updated server. The five original tool
names/defaults remain available. 53 automated tests passed, including an
actual stdio MCP session. Both project and installed skill copies validated
and their entrypoint hashes match. Python source lines are at most 80 chars.

Coverage includes text encoding/BOM/newline preservation, stale edits,
ambiguous replacements, restore, read-only inspection, SQLite preview/apply,
backup consistency, failed-batch rollback, forbidden SQL operations, device
selection, remote shell quoting, selector ambiguity, keyboard obstruction,
scenario validation, failure reports, CSV fidelity and archive traversal.

Project application binaries were not modified. No new Kalipso application
build was generated. The separate scanner probe was compiled, signed and
verified as a test-only fixture. Existing project Git changes were preserved.

## Actual Android execution

| Check | Result |
| --- | --- |
| PM84 discovery | Android 13, ARM, 720x1440 |
| PM84 capture | Screenshot, UI XML and logs saved; screen was locked/off |
| Physical PDA mutations | None |
| Android 13 x86_64 emulator | Booted; APK rejected due to ARM-only ABIs |
| Android 11 x86_64 emulator | Booted with WHPX and ARM translation |
| Existing APK install/launch | Passed on Android 11 emulator |
| App licence | Supplied licence accepted on emulator; not stored in repo |
| Actual APK version | 1.1.89 / versionCode 63, despite V1.2.0 filename |
| APK signature | v1/v2/v3 verified; apksigner emitted META-INF warnings |
| Scanner probe scenario | Passed all 14 steps, including exact CSV comparison |
| Real app duplicate-entry scenario | Passed all 15 steps |
| Real app export regression | Failed: three columns, four inserted values |

Probe results verify keyboard delivery, Zebra-style string extras and a
configurable fixture intent. They do not verify a physical Point Mobile SDK
callback, Zebra DataWedge service, optical decoding or physical trigger keys.

The probe CSV contained exactly these rows (barcode strings preserved):

```text
"0001234567890";"1"
"0009876543210";"1"
"PM-TEST-001";"1"
```

SHA-256:
`644c0046dfecb09d9ec3010870fd4a8b293ae3aa4d452313f4e6b3b4cd1df375`

The duplicate-entry run took 54.286 seconds before redundant tap UI reads
were removed. The independent probe took 25.441 seconds. These are different
scenarios, not a before/after performance comparison.

## Real application export defect

On a fresh licensed emulator, open Inventario Basico, create these records,
open Linhas Doc. and tap the export icon:

| NrArm | Item | Quantidade |
| --- | --- | --- |
| 99 | 0001234567890 | 2.5 |
| 99 | 0001234567890 | 3 |

Observed error:

```text
table DataTable has 3 columns but 4 values were supplied
INSERT INTO "DataTable" VALUES('99','0001234567890','2.5','2.5')
```

After dismissal, the app displayed `Ficheiro Exportado com sucesso!` despite
the SQL failure. No valid real-app export was established. The error was
reproduced again by `scenarios/export-regression.json`, which correctly
stopped at its error-absence assertion. Fixing the application's export
action/schema is still required; it was not hidden by changing test data.

Evidence relative to the project root (ignored by Git):

- `.kalipso-mcp/runs/20261202T150718Z-d17a5700/report.json`: duplicate entry.
- `.kalipso-mcp/runs/20261202T151229Z-934b71a7/report.json`: export failure.
- `.kalipso-mcp/runs/20261202T151229Z-934b71a7/screen.png`: SQL error.
- `.kalipso-mcp/runs/20261202T151409Z-c03bb9cb/report.json`: probe success.
- `.kalipso-mcp/runs/20261202T151409Z-c03bb9cb/export.csv`: exact probe output.

## Not established

Actual optical scans, damaged labels, scan distance, physical trigger keys,
vendor SDK events, sustained hardware throughput, all quantity validation
boundaries, every export format, Designer action edits and a new Kalipso APK
build were not verified. The emulator does not reproduce those hardware
features. The real application export defect prevents a passing end-to-end
business export claim.

The MCP already connected to the chat still exposes the earlier tool set.
Reconnect/restart Codex to load these 28 tools. The updated server itself was
tested through a new stdio session. No claim is made that the old session
hot-reloaded them.
