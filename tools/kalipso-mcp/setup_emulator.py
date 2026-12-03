"""Provision isolated Android 11/13 AVDs from verified Google archives."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import urllib.request
import zipfile

from runtime import LAB, executable


EMULATOR = (
    "https://dl.google.com/android/repository/"
     "emulator-windows_x64-16982698.zip",
     "7c3653178d1c61e073b2c245ece357eda7dd4a03", "sdk"
)
IMAGES = {
    30: ("x86_64-30_r16.zip", "6ae21030eaadc041078444d3798e4b399f3e787d"),
    33: ("x86_64-33_r17.zip", "2b96f5bd5c79bfe1cc645e70b3e630b5755d9711"),
}


def checksum_file(path: Path, checksum: str) -> str:
    algorithm = "sha256" if len(checksum) == 64 else "sha1"
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def acquire(url: str, checksum: str) -> Path:
    cache = LAB / "downloads"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / url.rsplit("/", 1)[1]
    if target.exists() and checksum_file(target, checksum) == checksum:
        return target
    partial = target.with_suffix(".partial")
    print("Downloading " + url, flush=True)
    with urllib.request.urlopen(url, timeout=60) as source:
        with partial.open("wb") as destination:
            shutil.copyfileobj(source, destination, 1024 * 1024)
    if checksum_file(partial, checksum) != checksum:
        raise ValueError("Google repository archive checksum mismatch")
    partial.replace(target)
    return target


def extract(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(archive) as source:
        for item in source.infolist():
            if not (root / item.filename).resolve().is_relative_to(root):
                raise ValueError("Archive contains an unsafe path")
        source.extractall(root)


def main(api: int = 30) -> None:
    if os.name != "nt":
        raise ValueError("This pinned bootstrap is for Windows x64")
    LAB.mkdir(parents=True, exist_ok=True)
    name, checksum = IMAGES[api]
    image_directory = f"sdk/system-images/android-{api}/google_apis"
    packages = [EMULATOR, (
        "https://dl.google.com/android/repository/sys-img/google_apis/" + name,
        checksum, image_directory,
    )]
    for url, checksum, directory in packages:
        target = LAB / directory
        marker = target / (checksum + ".installed")
        if marker.exists():
            continue
        extract(acquire(url, checksum), target)
        marker.write_text(url, encoding="utf-8")
    platform = LAB / "sdk/platform-tools"
    if not platform.exists():
        shutil.copytree(executable("adb").parent, platform)
    avd_home = LAB / "avd"
    avd_name = f"LogisticaPDT_API{api}"
    avd = avd_home / (avd_name + ".avd")
    avd.mkdir(parents=True, exist_ok=True)
    config = avd / "config.ini"
    image = LAB / image_directory / "x86_64"
    values = {
        "AvdId": avd_name, "avd.ini.displayname": f"LogisticaPDT API {api}",
        "abi.type": "x86_64", "hw.cpu.arch": "x86_64", "hw.cpu.ncore": "4",
        "hw.ramSize": "2048", "hw.lcd.width": "720",
        "hw.lcd.height": "1440", "hw.lcd.density": "320",
        "hw.keyboard": "yes", "hw.gpu.enabled": "yes",
        "hw.gpu.mode": "swiftshader_indirect", "hw.mainKeys": "no",
        "disk.dataPartition.size": "4G", "image.sysdir.1": str(image),
        "tag.id": "google_apis", "tag.display": "Google APIs",
        "target": f"android-{api}", "showDeviceFrame": "no",
    }
    if not config.exists():
        config.write_text("\n".join(f"{k}={v}" for k, v in values.items()),
                          encoding="utf-8")
    descriptor = avd_home / (avd_name + ".ini")
    descriptor.write_text(
        f"avd.ini.encoding=UTF-8\npath={avd}\ntarget=android-{api}\n",
        encoding="utf-8",
    )
    (LAB / f"provisioning-{api}.json").write_text(json.dumps({
        "avd": avd_name, "packages": packages,
        "scanner_hardware": False, "arm_translation": "requires APK test",
    }, indent=2), encoding="utf-8")
    print(f"Provisioned {avd_name} in {avd_home}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", type=int, choices=IMAGES, default=30)
    main(parser.parse_args().api)
