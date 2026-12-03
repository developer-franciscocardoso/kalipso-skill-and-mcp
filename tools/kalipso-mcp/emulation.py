"""Manage isolated AVDs without touching physical PDA state."""
import os
import re
import socket
import subprocess

import android
import runtime


def environment() -> dict:
    return {**os.environ, "ANDROID_AVD_HOME": str(runtime.LAB / "avd"),
            "ANDROID_HOME": str(runtime.LAB / "sdk"),
            "ANDROID_SDK_ROOT": str(runtime.LAB / "sdk")}


def command(args: list[str]) -> str:
    return runtime.run([str(runtime.executable("emulator")), *args],
                       env=environment()).decode("utf-8", errors="replace")


def status() -> dict:
    result = {"avds": command(["-list-avds"]).strip().splitlines()}
    try:
        result["acceleration"] = command(["-accel-check"]).strip()
    except RuntimeError as error:
        result["acceleration_error"] = str(error)
    return result


def start(avd: str, port: int = 5580) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", avd):
        raise ValueError("Invalid AVD name")
    if port % 2 or not 5554 <= port <= 5584:
        raise ValueError("Use an even emulator port from 5554 to 5584")
    if avd not in status()["avds"]:
        raise ValueError("AVD is not provisioned in the isolated lab")
    for candidate in (port, port + 1):
        with socket.socket() as connection:
            if connection.connect_ex(("127.0.0.1", candidate)) == 0:
                raise ValueError("Emulator port is already in use")
    log = runtime.LAB / f"emulator-{port}.log"
    args = [str(runtime.executable("emulator")), "-avd", avd,
            "-port", str(port), "-no-window", "-no-audio", "-no-snapshot",
            "-gpu", "swiftshader_indirect", "-no-boot-anim"]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with log.open("ab") as output:
        process = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=output, stderr=output,
            env=environment(), creationflags=flags,
        )
    return {"pid": process.pid, "serial": f"emulator-{port}",
            "log": str(log), "boot_verified": False}


def stop(serial: str) -> dict:
    if not re.fullmatch(r"emulator-\d+", serial):
        raise ValueError("Only an emulator can be stopped")
    with android.selected(serial):
        if android.shell(serial, ["getprop", "ro.kernel.qemu"]) != "1":
            raise ValueError("Device is not an emulator")
        response = android.adb(serial, ["emu", "kill"]).decode(
            "utf-8", errors="replace"
        )
    return {"response": response}


def debug_root(serial: str) -> dict:
    if not re.fullmatch(r"emulator-\d+", serial):
        raise ValueError("ADB root is restricted to test emulators")
    with android.selected(serial):
        if android.shell(serial, ["getprop", "ro.kernel.qemu"]) != "1":
            raise ValueError("Device is not an emulator")
        response = android.adb(serial, ["root"]).decode(
            "utf-8", errors="replace"
        )
    return {"response": response, "reconnect_required": True}
