"""Kalipso development and Android testing; Designer owns binary edits."""
from pathlib import Path
import hashlib
import os
import sqlite3
import zipfile
import re

import android
import editing
import runtime
import scenarios
import emulation
import database_workbench
from typing import Literal

from mcp.server.fastmcp import FastMCP

ROOT = Path(os.environ.get(
    "KALIPSO_PROJECT_ROOT", Path(__file__).resolve().parents[2]
)).resolve(strict=True)
mcp = FastMCP("kalipso-project")
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False,
             "openWorldHint": False}
LOCAL_WRITE = {"readOnlyHint": False, "destructiveHint": False,
               "openWorldHint": False}
DEVICE_WRITE = {"readOnlyHint": False, "destructiveHint": True,
                "openWorldHint": True}
TEXT_SUFFIXES = {".txt", ".css", ".html", ".xml", ".json", ".csv", ".md"}
FOLDERS = {"Source", "Style", "Resources", "Documentation",
           "Files To Send", "Print Layouts", "Deploy"}


def project_path(relative: str) -> Path:
    """Reject traversal, alternate streams, and resolved link escapes."""
    path = Path(relative)
    if path.is_absolute() or ":" in relative or ".." in path.parts:
        raise ValueError("A project-relative path is required")
    resolved = (ROOT / path).resolve(strict=True)
    if not resolved.is_relative_to(ROOT) or not resolved.is_file():
        raise ValueError("Expected a file inside the project")
    parts = resolved.relative_to(ROOT).parts
    if len(parts) > 1 and parts[0] not in FOLDERS:
        raise ValueError("Not a supported project directory")
    if any(part.startswith(".") for part in parts):
        raise ValueError("Hidden files are not exposed")
    return resolved


def describe(path: Path) -> dict:
    stat = path.stat()
    return {"path": path.relative_to(ROOT).as_posix(),
            "bytes": stat.st_size, "modified_ns": stat.st_mtime_ns}


@mcp.tool(annotations=READ_ONLY)
def project_inventory(directory: str = "", offset: int = 0,
                      limit: int = 5000) -> dict:
    """List a project directory; paginate using next_offset when truncated."""
    if offset < 0 or not 1 <= limit <= 5000:
        raise ValueError("Invalid offset or limit")
    if directory and directory not in FOLDERS:
        raise ValueError("Expected a supported top-level directory")
    start = ROOT / directory
    if start.is_symlink() or start.is_junction():
        raise ValueError("Linked directories are not exposed")
    if not start.is_dir():
        raise ValueError("Directory does not exist")
    files = []
    skipped = 0
    for folder, dirs, names in os.walk(start, followlinks=False):
        base = Path(folder)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                         (base != ROOT or d in FOLDERS) and
                         not (base / d).is_symlink() and
                         not (base / d).is_junction())
        for name in sorted(names):
            try:
                path = project_path(str((base / name).relative_to(ROOT)))
                entry = describe(path)
            except (ValueError, OSError):
                continue
            if skipped < offset:
                skipped += 1
                continue
            if len(files) == limit:
                return {"files": files, "truncated": True,
                        "next_offset": offset + len(files)}
            files.append(entry)
    return {"files": files, "truncated": False,
            "next_offset": None,
            "binary_editing": "Use Kalipso Designer for .mfs and Source"}


@mcp.tool(annotations=READ_ONLY)
def read_project_text(path: str, offset: int = 0,
                      limit: int = 12000) -> dict:
    """Read bounded text, including SQLDump diagnostics; never binary source."""
    target = project_path(path)
    if target.suffix.lower() not in TEXT_SUFFIXES:
        raise ValueError("Unsupported text format")
    if not 0 <= offset or not 1 <= limit <= 30000:
        raise ValueError("Invalid offset or limit")
    data = editing.read(target)
    content, encoding = editing.decode(data)
    return {"text": content[offset:offset + limit], "encoding": encoding,
            "next_offset": min(offset + limit, len(content)),
            "truncated": offset + limit < len(content),
            "sha256": hashlib.sha256(data).hexdigest()}


def database() -> sqlite3.Connection:
    path = project_path("PDT.db")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA query_only=ON")
    connection.execute("PRAGMA trusted_schema=OFF")
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100000)
    connection.set_progress_handler(lambda: 1, 200000)
    return connection


@mcp.tool(annotations=READ_ONLY)
def database_schema() -> list[dict]:
    """Inspect local SQLite schema without exposing application row values."""
    connection = database()
    try:
        rows = connection.execute(
            "SELECT name, type, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [dict(zip(("name", "type", "sql"), row)) for row in rows]
    finally:
        connection.close()


@mcp.tool(annotations=READ_ONLY)
def database_sample(table: str, limit: int = 10) -> dict:
    """Read up to 100 local rows when needed; may contain business data."""
    if not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    connection = database()
    try:
        allowed = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        if (table,) not in allowed:
            raise ValueError("Unknown application table")
        quoted = '"' + table.replace('"', '""') + '"'
        cursor = connection.execute(f"SELECT * FROM {quoted} LIMIT ?",
                                    (limit,))
        values = []
        size = 0
        for row in cursor:
            value = [v.hex() if isinstance(v, bytes) else v for v in row]
            size += len(str(value))
            if size > 100000:
                raise ValueError("Result too large; request fewer rows")
            values.append(value)
        return {"columns": [c[0] for c in cursor.description],
                "rows": values, "blob_encoding": "hex"}
    finally:
        connection.close()


@mcp.tool(annotations=READ_ONLY)
def inspect_apk(path: str) -> dict:
    """Hash and inspect APK structure; does not validate signing or runtime."""
    target = project_path(path)
    if target.suffix.lower() != ".apk":
        raise ValueError("Expected an APK")
    digest = hashlib.sha256()
    with target.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
    return {**describe(target), "sha256": digest.hexdigest(),
            "entries": len(names),
            "has_manifest": "AndroidManifest.xml" in names,
            "dex_files": [n for n in names if n.endswith(".dex")][:100],
            "signature_verified": False, "runtime_verified": False}


def backup_directory() -> Path:
    directory = ROOT / ".kalipso-mcp" / "backups"
    if not directory.resolve().is_relative_to(ROOT):
        raise ValueError("Backup directory escapes project")
    return directory


def editable(path: str) -> Path:
    target = project_path(path)
    if target.suffix.lower() not in TEXT_SUFFIXES:
        raise ValueError("Use Designer for binary edits")
    if target.relative_to(ROOT).parts[0] == "Source":
        raise ValueError("Use Designer for source object edits")
    return target


@mcp.tool(annotations=LOCAL_WRITE)
def edit_project_text(path: str, expected_sha256: str, old: str, new: str,
                      occurrences: int = 1) -> dict:
    """Replace exact text with hash guard, preserved encoding and backup."""
    return editing.replace(editable(path), expected_sha256, old, new,
                           occurrences, backup_directory())


@mcp.tool(annotations=LOCAL_WRITE)
def restore_project_text(path: str, expected_sha256: str,
                         backup_sha256: str) -> dict:
    """Restore backed-up text only if the current hash still matches."""
    if not re.fullmatch(r"[a-f0-9]{64}", backup_sha256):
        raise ValueError("Expected a SHA-256 backup identifier")
    target = editable(path)
    backup = backup_directory() / (backup_sha256 + ".bin")
    data = editing.read(backup)
    if editing.digest(data) != backup_sha256:
        raise ValueError("Backup checksum mismatch")
    editing.decode(data)
    with editing.EDIT_LOCK:
        current = editing.read(target)
        if editing.digest(current) != expected_sha256:
            raise ValueError("File changed; read it again before restoring")
        (backup_directory() / (expected_sha256 + ".bin")).write_bytes(current)
        editing.atomic_write(target, current, data)
    return {"sha256": backup_sha256, "restored": True}


@mcp.tool(annotations=READ_ONLY)
def tooling_status() -> dict:
    """Discover editing, Designer, ADB and emulator capabilities."""
    result = {"project": str(ROOT), "designer": str(runtime.DESIGNER),
              "designer_available": runtime.DESIGNER.is_file(),
              "binary_editing": "Designer UI required",
              "headless_build": "not established", "tools": {}}
    for name in ("adb", "aapt2", "emulator", "java", "apksigner"):
        try:
            result["tools"][name] = str(runtime.executable(name))
        except ValueError as error:
            result["tools"][name] = {"available": False, "reason": str(error)}
    return result


@mcp.tool(annotations=READ_ONLY)
def apk_metadata(path: str) -> dict:
    """Read package, real version, launch activity and ABIs using aapt2."""
    target = project_path(path)
    if target.suffix.lower() != ".apk":
        raise ValueError("Expected an APK")
    output = runtime.text([str(runtime.executable("aapt2")),
                           "dump", "badging", str(target)])
    wanted = ("package:", "minSdkVersion:", "sdkVersion:",
              "targetSdkVersion:", "launchable-activity:", "native-code:")
    return {"path": path, "metadata": [line for line in output.splitlines()
                                       if line.startswith(wanted)]}


@mcp.tool(annotations=READ_ONLY)
def apk_verify_signature(path: str) -> dict:
    """Verify APK signatures with apksigner; does not establish signer trust."""
    target = project_path(path)
    if target.suffix.lower() != ".apk":
        raise ValueError("Expected an APK")
    output = runtime.text([str(runtime.executable("java")), "-jar",
                           str(runtime.executable("apksigner")), "verify",
                           "--verbose", "--print-certs", str(target)], 60)
    return {"signature_verified": True, "output": output,
            "signer_trust_verified": False}


@mcp.tool(annotations=READ_ONLY)
def android_devices() -> list[dict]:
    """List devices and authorization state; never choose one implicitly."""
    return android.devices()


@mcp.tool(annotations=READ_ONLY)
def android_device_info(serial: str) -> dict:
    """Read selected device model, Android version, ABI and screen size."""
    return android.info(serial)


@mcp.tool(annotations=LOCAL_WRITE)
def android_capture(serial: str) -> dict:
    """Save screenshot, UI hierarchy and bounded logs as test evidence."""
    with android.selected(serial):
        directory = android.evidence_dir(ROOT)
        return scenarios.capture(serial, directory)


@mcp.tool(annotations=READ_ONLY)
def android_ui(serial: str) -> list[dict]:
    """Read current Android UI nodes; custom-drawn controls may be absent."""
    with android.selected(serial):
        return android.nodes(android.hierarchy(serial))


@mcp.tool(annotations=READ_ONLY)
def android_logs(serial: str, package: str = "", lines: int = 200) -> str:
    """Read bounded logcat, optionally restricted to a running package PID."""
    with android.selected(serial):
        return android.logs(serial, package, lines)


@mcp.tool(annotations=DEVICE_WRITE)
def android_install(serial: str, path: str) -> dict:
    """Install/upgrade a project APK on an explicitly selected test device."""
    target = project_path(path)
    if target.suffix.lower() != ".apk":
        raise ValueError("Expected an APK")
    with android.selected(serial):
        output = android.adb(serial, ["install", "-r", str(target)], 180)
    message = output.decode("utf-8", errors="replace")
    if "Success" not in message:
        raise RuntimeError("APK install did not report success: " + message)
    return {"installed": True, "output": message}


@mcp.tool(annotations=DEVICE_WRITE)
def android_launch(serial: str, component: str) -> str:
    """Launch a verified package/activity on the selected test device."""
    with android.selected(serial):
        return android.launch(serial, component)


@mcp.tool(annotations=DEVICE_WRITE)
def android_tap(serial: str, selector: dict[str, str]) -> dict:
    """Tap one enabled node matched exactly; reject ambiguous selectors."""
    with android.selected(serial):
        return android.tap_selector(serial, selector)


@mcp.tool(annotations=DEVICE_WRITE)
def android_input(serial: str, value: str = "", key: str = "") -> dict:
    """Type printable ASCII or one named key into the focused UI."""
    if bool(value) == bool(key):
        raise ValueError("Provide either value or key")
    with android.selected(serial):
        if value:
            android.type_text(serial, value)
        else:
            android.key(serial, key)
    return {"sent": True}


@mcp.tool(annotations=DEVICE_WRITE)
def android_scan(serial: str, value: str, mode: str = "keyboard",
                 suffix: str = "ENTER", package: str = "", action: str = "",
                 data_key: str = "", extras: dict[str, str] | None = None
                 ) -> dict:
    """Simulate keyboard or configured intent scan; not optical hardware."""
    with android.selected(serial):
        return android.scan(serial, value, mode, suffix, package, action,
                            data_key, extras)


@mcp.tool(annotations=DEVICE_WRITE)
def android_run_scenario(serial: str, scenario: scenarios.Scenario,
                         dry_run: bool = True) -> dict:
    """Validate or execute steps; stop on failure and save evidence."""
    return scenarios.run(serial, scenario, ROOT, dry_run)


@mcp.tool(annotations=READ_ONLY)
def emulator_status() -> dict:
    """List available AVDs and report acceleration; no emulator is started."""
    return emulation.status()


@mcp.tool(annotations=LOCAL_WRITE)
def emulator_start(avd: str, port: int = 5580) -> dict:
    """Start an isolated AVD headlessly; poll boot with device info."""
    return emulation.start(avd, port)


@mcp.tool(annotations=DEVICE_WRITE)
def emulator_stop(serial: str) -> dict:
    """Stop an explicitly selected emulator; physical devices are rejected."""
    return emulation.stop(serial)


@mcp.tool(annotations=DEVICE_WRITE)
def emulator_debug_root(serial: str) -> dict:
    """Enable ADB debug root on a test emulator; never on a physical PDA."""
    return emulation.debug_root(serial)


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True,
                       "openWorldHint": False})
def database_transaction(statements: list[database_workbench.Statement],
                         mode: Literal["preview", "apply"] = "preview"
                         ) -> dict:
    """Preview/rollback or atomically apply local PDT.db SQL with a backup."""
    return database_workbench.execute(project_path("PDT.db"), statements,
                                      backup_directory(), mode)


@mcp.tool(annotations=READ_ONLY)
def android_list_exports(serial: str, directory: str = "/sdcard") -> str:
    """List a shared-storage directory to locate actual exported files."""
    with android.selected(serial):
        remote = android.shared_path(serial, directory)
        return android.shell(serial, ["ls", "-la", remote])


@mcp.tool(annotations=LOCAL_WRITE)
def android_pull_export(serial: str, remote_path: str) -> dict:
    """Copy a shared-storage export to local evidence without changing it."""
    with android.selected(serial):
        result = android.pull_export(serial, remote_path,
                                     android.evidence_dir(ROOT))
    result["sha256"] = hashlib.sha256(
        Path(result["local_path"]).read_bytes()
    ).hexdigest()
    return result


if __name__ == "__main__":
    mcp.run(transport="stdio")
