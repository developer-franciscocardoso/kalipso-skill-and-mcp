"""Recoverable text changes; never rewrite Designer binary storage."""
import codecs
import hashlib
import os
from pathlib import Path
import tempfile
from threading import Lock


EDIT_LOCK = Lock()
MAX_TEXT = 2_000_000


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode(data: bytes) -> tuple[str, str]:
    if data.startswith(codecs.BOM_UTF16_LE):
        return data[2:].decode("utf-16-le"), "utf-16-le-bom"
    if data.startswith(codecs.BOM_UTF16_BE):
        return data[2:].decode("utf-16-be"), "utf-16-be-bom"
    if b"\x00" in data:
        raise ValueError("Binary or unsupported encoding")
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig"), "utf-8-sig"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252"), "cp1252"


def encode(text: str, encoding: str) -> bytes:
    if encoding == "utf-16-le-bom":
        return codecs.BOM_UTF16_LE + text.encode("utf-16-le")
    if encoding == "utf-16-be-bom":
        return codecs.BOM_UTF16_BE + text.encode("utf-16-be")
    return text.encode(encoding)


def read(target: Path) -> bytes:
    with target.open("rb") as stream:
        data = stream.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise ValueError("Text file exceeds 2 MB")
    return data


def replace(target: Path, expected_sha256: str, old: str, new: str,
            occurrences: int, backup_dir: Path) -> dict:
    if not old or not 1 <= occurrences <= 10000:
        raise ValueError("Provide nonempty old text and an occurrence count")
    with EDIT_LOCK:
        original = read(target)
        if digest(original) != expected_sha256:
            raise ValueError("File changed; read it again before editing")
        content, encoding = decode(original)
        if content.count(old) != occurrences:
            raise ValueError("Occurrence count mismatch; no change made")
        replacement = encode(content.replace(old, new), encoding)
        if len(replacement) > MAX_TEXT:
            raise ValueError("Replacement exceeds 2 MB")
        if replacement == original:
            return {"changed": False, "sha256": expected_sha256}
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / (expected_sha256 + ".bin")
        if not backup.exists():
            backup.write_bytes(original)
        atomic_write(target, original, replacement)
    return {"changed": True, "sha256": digest(replacement),
            "previous_sha256": expected_sha256, "backup": str(backup),
            "encoding": encoding, "occurrences": occurrences}


def atomic_write(target: Path, original: bytes, replacement: bytes) -> None:
    descriptor, name = tempfile.mkstemp(prefix=".kalipso-", dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(replacement)
            stream.flush()
            os.fsync(stream.fileno())
        if read(target) != original:
            raise ValueError("Concurrent edit detected; no change made")
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
