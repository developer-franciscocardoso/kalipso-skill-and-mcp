"""Explicit-device Android inspection, interaction and scan simulation."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
import re
import shlex
from threading import Lock, RLock
import uuid
import xml.etree.ElementTree as ET

import runtime


LOCKS: dict[str, RLock] = {}
LOCK_GUARD = Lock()
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+")
TOKEN = re.compile(r"[A-Za-z0-9_.:-]{1,200}")
KEYS = {"ENTER", "TAB", "BACK", "HOME", "DEL", "ESCAPE",
        "APP_SWITCH", "WAKEUP", "DPAD_UP", "DPAD_DOWN",
        "DPAD_LEFT", "DPAD_RIGHT", "DPAD_CENTER"}


def validate(value: str, pattern=TOKEN) -> str:
    if not pattern.fullmatch(value):
        raise ValueError("Invalid Android identifier")
    return value


def devices() -> list[dict]:
    output = runtime.text([str(runtime.executable("adb")), "devices", "-l"])
    result = []
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[0] == "List" or line.startswith("*"):
            continue
        details = dict(v.split(":", 1) for v in fields[2:] if ":" in v)
        result.append({"serial": fields[0], "state": fields[1], **details})
    return result


@contextmanager
def selected(serial: str):
    validate(serial)
    with LOCK_GUARD:
        lock = LOCKS.setdefault(serial, RLock())
    with lock:
        matches = [d for d in devices() if d["serial"] == serial]
        if len(matches) != 1 or matches[0]["state"] != "device":
            raise ValueError("Device is missing, offline or unauthorized")
        yield matches[0]


def adb(serial: str, args: list[str], timeout: int = 30,
        max_bytes: int = 2_000_000) -> bytes:
    validate(serial)
    return runtime.run(
        [str(runtime.executable("adb")), "-s", serial, *args],
        timeout, max_bytes,
    )


def shell(serial: str, args: list[str], timeout: int = 30) -> str:
    # ADB invokes a remote shell even when the host uses an argument array.
    command = " ".join(shlex.quote(str(arg)) for arg in args)
    return adb(serial, ["shell", command], timeout).decode(
        "utf-8", errors="replace"
    ).strip()


def info(serial: str) -> dict:
    with selected(serial) as device:
        props = shell(serial, ["getprop"])
        properties = dict(re.findall(r"\[([^]]+)\]: \[([^]]*)\]", props))
        keys = ("ro.product.model", "ro.product.manufacturer",
                "ro.build.version.release", "ro.build.version.sdk",
                "ro.product.cpu.abilist", "ro.kernel.qemu")
        return {**device, "properties": {k: properties.get(k) for k in keys},
                "display": shell(serial, ["wm", "size"])}


def hierarchy(serial: str) -> str:
    remote = "/sdcard/kalipso-" + uuid.uuid4().hex + ".xml"
    try:
        shell(serial, ["uiautomator", "dump", "--compressed", remote])
        xml = shell(serial, ["cat", remote])
        if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
            raise ValueError("Unexpected XML declarations")
        ET.fromstring(xml)
        return xml
    finally:
        shell(serial, ["rm", "-f", remote])


def nodes(xml: str) -> list[dict]:
    return [dict(node.attrib) for node in ET.fromstring(xml).iter("node")]


def matches(xml: str, selector: dict[str, str]) -> list[dict]:
    allowed = {"text", "resource-id", "content-desc", "class", "package",
               "bounds"}
    if not selector or set(selector) - allowed:
        raise ValueError("Use exact UI attributes, including observed bounds")
    return [node for node in nodes(xml)
            if all(node.get(key) == value for key, value in selector.items())]


def tap_selector(serial: str, selector: dict[str, str],
                 xml: str | None = None) -> dict:
    found = matches(hierarchy(serial) if xml is None else xml, selector)
    if len(found) != 1:
        raise ValueError(f"Selector must match one node; got {len(found)}")
    node = found[0]
    if node.get("enabled") != "true":
        raise ValueError("Selected node is disabled")
    if node.get("class") != "android.widget.EditText":
        if keyboard_visible(serial):
            raise ValueError("Keyboard visible; dismiss it before tapping")
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]",
                          node.get("bounds", ""))
    if not bounds:
        raise ValueError("Selected node has no usable bounds")
    x1, y1, x2, y2 = map(int, bounds.groups())
    if x1 >= x2 or y1 >= y2:
        raise ValueError("Selected node has empty bounds")
    position = [str((x1 + x2) // 2), str((y1 + y2) // 2)]
    shell(serial, ["input", "tap", *position])
    return {"selector": selector, "bounds": node["bounds"]}


def keyboard_visible(serial: str) -> bool:
    state = shell(serial, ["dumpsys", "input_method"])
    shown = re.search(r"\bmInputShown=(true|false)", state)
    if shown is None:
        raise ValueError("Cannot determine keyboard visibility on this device")
    return shown.group(1) == "true"


def dismiss_keyboard(serial: str) -> dict:
    shown = keyboard_visible(serial)
    if shown:
        key(serial, "BACK")
    return {"dismissed": shown}


def key(serial: str, name: str) -> None:
    if name not in KEYS:
        raise ValueError("Unsupported key")
    shell(serial, ["input", "keyevent", "KEYCODE_" + name])


def validate_text(value: str) -> None:
    # input text is ASCII-only; %s is Android's special space escape.
    if not value or len(value) > 1024:
        raise ValueError("Text must contain 1 to 1024 characters")
    if not value.isascii() or any(ord(c) < 32 or ord(c) > 126 for c in value):
        raise ValueError("ADB text supports printable ASCII only")
    if "%" in value:
        raise ValueError("Percent is ambiguous in ADB input text")


def type_text(serial: str, value: str) -> None:
    validate_text(value)
    shell(serial, ["input", "text", value.replace(" ", "%s")])


def scan(serial: str, value: str, mode: str = "keyboard",
         suffix: str = "ENTER", package: str = "", action: str = "",
         data_key: str = "", extras: dict[str, str] | None = None) -> dict:
    if not value or len(value) > 4096 or "\x00" in value:
        raise ValueError("Barcode must contain 1 to 4096 non-NUL characters")
    if suffix and suffix not in KEYS:
        raise ValueError("Unsupported scanner suffix")
    if mode == "keyboard":
        type_text(serial, value)
        if suffix:
            key(serial, suffix)
        return {"mode": mode, "hardware_verified": False}
    if mode != "broadcast":
        raise ValueError("Scanner mode must be keyboard or broadcast")
    validate(package, PACKAGE)
    validate(action)
    validate(data_key)
    extras = extras or {}
    if len(extras) > 10 or data_key in extras:
        raise ValueError("Invalid scanner extras")
    arguments = ["am", "broadcast", "-p", package, "-a", action,
                 "--es", data_key, value]
    for name, extra in extras.items():
        validate(name)
        if len(extra) > 4096 or "\x00" in extra:
            raise ValueError("Invalid scanner extra value")
        arguments.extend(["--es", name, extra])
    response = shell(serial, arguments)
    return {"mode": mode, "response": response,
            "delivery_verified": False, "hardware_verified": False}


def evidence_dir(root: Path) -> Path:
    parent = root / ".kalipso-mcp" / "runs"
    if parent.resolve().is_relative_to(root.resolve()) is False:
        raise ValueError("Evidence directory escapes project")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = parent / (stamp + "-" + uuid.uuid4().hex[:8])
    target.mkdir(parents=True, exist_ok=False)
    return target


def screenshot(serial: str, destination: Path) -> str:
    data = adb(serial, ["exec-out", "screencap", "-p"], max_bytes=20_000_000)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Device did not return a PNG screenshot")
    destination.write_bytes(data)
    return str(destination)


def logs(serial: str, package: str = "", lines: int = 200) -> str:
    if not 1 <= lines <= 2000:
        raise ValueError("Log limit must be between 1 and 2000")
    args = ["logcat", "-d", "-t", str(lines), "-v", "threadtime"]
    if package:
        validate(package, PACKAGE)
        pid = shell(serial, ["pidof", package]).split()
        if not pid or not pid[0].isdigit():
            raise ValueError("Package is not running; no PID-filtered logs")
        args.append("--pid=" + pid[0])
    return adb(serial, args).decode("utf-8", errors="replace")


def validate_component(component: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.]+/[A-Za-z0-9_.$]+", component):
        raise ValueError("Use the verified package/activity component")


def launch(serial: str, component: str) -> str:
    validate_component(component)
    result = shell(serial, ["am", "start", "-W", "-n", component], 60)
    if "Error:" in result or "Exception" in result:
        raise RuntimeError(result)
    return result


def shared_path(serial: str, path: str) -> str:
    requested = PurePosixPath(path)
    roots = ("/sdcard", "/storage/emulated/0", "/mnt/sdcard")
    if (".." in requested.parts or not requested.is_absolute()
            or "\x00" in path):
        raise ValueError("Use an absolute shared path without traversal")
    if not any(requested.is_relative_to(root) for root in roots):
        raise ValueError("Only shared-storage exports are exposed")
    resolved = shell(serial, ["readlink", "-f", path])
    if not any(PurePosixPath(resolved).is_relative_to(root) for root in roots):
        raise ValueError("Export resolves outside shared storage")
    return resolved


def pull_export(serial: str, remote_path: str, directory: Path) -> dict:
    remote = shared_path(serial, remote_path)
    size = int(shell(serial, ["stat", "-c", "%s", remote]))
    if not 0 <= size <= 20_000_000:
        raise ValueError("Export exceeds 20 MB")
    data = adb(serial, ["exec-out", "cat", shlex.quote(remote)],
               max_bytes=20_000_000)
    if len(data) != size:
        raise ValueError("Export size changed while reading; retry after save")
    suffix = PurePosixPath(remote).suffix
    if not re.fullmatch(r"\.[A-Za-z0-9]{1,10}", suffix):
        suffix = ".bin"
    target = directory / ("export" + suffix)
    target.write_bytes(data)
    return {"remote_path": remote, "local_path": str(target), "bytes": size}
