"""Bounded subprocess execution and explicit Android tool discovery."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile


DESIGNER = Path(os.environ.get(
    "KALIPSO_DESIGNER", "C:/MIS/Kalipso 5.0.0/Designer/Kalipso.exe"
))
SDK = DESIGNER.parent / "Android/android-sdk"
LAB = Path(__file__).resolve().parents[1] / "android-lab"


def executable(name: str) -> Path:
    override = os.environ.get("KALIPSO_" + name.upper())
    if override:
        candidate = Path(override)
        if not candidate.is_file():
            raise ValueError(f"Configured {name} executable does not exist")
        return candidate.resolve()
    suffix = ".exe" if os.name == "nt" else ""
    candidates = {
        "adb": [SDK / "platform-tools" / (name + suffix)],
        "aapt2": [DESIGNER.parent / "Android/Tools/aapt2.exe"],
        "emulator": [LAB / "sdk/emulator" / (name + suffix),
                     SDK / "emulator" / (name + suffix)],
        "java": sorted((LAB / "jdk").glob("*/bin/java.exe")),
        "apksigner": sorted((LAB / "build-tools").glob("*/lib/apksigner.jar")),
    }.get(name, [])
    found = shutil.which(name)
    if found:
        candidates.insert(0, Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise ValueError(f"{name} unavailable; configure KALIPSO_{name.upper()}")


def run(args: list[str], timeout: int = 30,
        max_bytes: int = 2_000_000, env: dict | None = None) -> bytes:
    """Use argument arrays, no host shell, bounded time and response size."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with tempfile.TemporaryFile() as output:
        result = subprocess.run(
            args, stdout=output, stderr=subprocess.STDOUT,
            timeout=timeout, creationflags=flags, check=False, env=env,
        )
        size = output.tell()
        output.seek(0)
        data = output.read(max_bytes + 1)
    if size > max_bytes:
        raise ValueError("Command output exceeded its size limit")
    if result.returncode:
        message = data.decode("utf-8", errors="replace")[-4000:]
        raise RuntimeError(f"Command failed ({result.returncode}): {message}")
    return data


def text(args: list[str], timeout: int = 30) -> str:
    return run(args, timeout).decode("utf-8", errors="replace").strip()
