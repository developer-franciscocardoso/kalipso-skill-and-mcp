"""Validated, deterministic Android scenarios with failure evidence."""
import json
import csv
import io
import hashlib
from pathlib import Path
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

import android


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["assert", "tap", "text", "key", "scan", "launch", "wait",
                    "assert_export", "assert_absent", "dismiss_keyboard"]
    selector: dict[str, str] = Field(default_factory=dict)
    value: str = ""
    component: str = ""
    seconds: float = Field(default=1, ge=0, le=10)
    timeout: float = Field(default=5, ge=0, le=30)
    mode: Literal["keyboard", "broadcast"] = "keyboard"
    suffix: str = "ENTER"
    broadcast_action: str = ""
    data_key: str = ""
    extras: dict[str, str] = Field(default_factory=dict)
    remote_path: str = ""
    delimiter: str = Field(default=";", min_length=1, max_length=1)
    encoding: Literal["utf-8-sig", "utf-16", "cp1252"] = "utf-8-sig"
    expected_rows: list[list[str]] = Field(
        default_factory=list, max_length=1000
    )

    @model_validator(mode="after")
    def valid_step(self):
        if self.action == "assert_export":
            if not self.remote_path or self.delimiter in {"\n", "\r", "\x00"}:
                raise ValueError("Export requires a path and valid delimiter")
        if self.action in {"assert", "assert_absent", "tap"}:
            android.matches("<hierarchy/>", self.selector)
        if self.action in {"text", "scan"} and not self.value:
            raise ValueError("Text and scan steps require a value")
        if self.action == "text" or (
            self.action == "scan" and self.mode == "keyboard"
        ):
            android.validate_text(self.value)
        if self.action == "key" and self.value not in android.KEYS:
            raise ValueError("Unsupported key")
        if self.action == "launch":
            android.validate_component(self.component)
        if self.action == "scan" and self.suffix:
            if self.suffix not in android.KEYS:
                raise ValueError("Unsupported scanner suffix")
        if self.action == "scan" and self.mode == "broadcast":
            android.validate(self.broadcast_action)
            android.validate(self.data_key)
            if len(self.value) > 4096 or "\x00" in self.value:
                raise ValueError("Invalid broadcast value")
            if len(self.extras) > 10 or self.data_key in self.extras:
                raise ValueError("Invalid broadcast extras")
            for name, value in self.extras.items():
                android.validate(name)
                if len(value) > 4096 or "\x00" in value:
                    raise ValueError("Invalid broadcast extra")
        return self


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    package: str
    steps: list[Step] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def valid_scenario(self):
        android.validate(self.package, android.PACKAGE)
        for step in self.steps:
            if step.action == "launch":
                if step.component.split("/")[0] != self.package:
                    raise ValueError("Launch must target the scenario package")
        return self


def wait_for(serial: str, step: Step) -> dict:
    deadline = time.monotonic() + step.timeout
    while True:
        found = android.matches(android.hierarchy(serial), step.selector)
        if step.action == "assert_absent":
            if found:
                raise AssertionError("Unexpected UI element appeared")
            if time.monotonic() >= deadline:
                return {"matches": 0}
            time.sleep(0.25)
            continue
        if found:
            return {"matches": len(found)}
        if time.monotonic() >= deadline:
            raise AssertionError("Expected UI element did not appear")
        time.sleep(0.25)


def execute(serial: str, package: str, step: Step,
            directory: Path | None = None) -> dict:
    if step.action == "assert_export":
        if directory is None:
            raise ValueError("Export assertion requires an evidence directory")
        export = android.pull_export(serial, step.remote_path, directory)
        data = Path(export["local_path"]).read_bytes()
        compare_export(data, step)
        return {**export, "sha256": hashlib.sha256(data).hexdigest(),
                "matched_rows": len(step.expected_rows)}
    if step.action in {"assert", "assert_absent"}:
        return wait_for(serial, step)
    if step.action == "launch":
        return {"output": android.launch(serial, step.component)}
    if step.action == "wait":
        time.sleep(step.seconds)
        return {"seconds": step.seconds}
    if step.action == "dismiss_keyboard":
        return android.dismiss_keyboard(serial)
    xml = android.hierarchy(serial)
    current = android.nodes(xml)
    if not any(n.get("package") == package for n in current):
        raise ValueError("Scenario package is not visible; input stopped")
    if step.action == "tap":
        return android.tap_selector(serial, step.selector, xml)
    if step.action == "text":
        android.type_text(serial, step.value)
    if step.action == "key":
        android.key(serial, step.value)
    if step.action == "scan":
        return android.scan(
            serial, step.value, step.mode, step.suffix, package,
            step.broadcast_action, step.data_key, step.extras,
        )
    return {"sent": True}


def capture(serial: str, directory: Path) -> dict:
    result = {}
    for kind in ("screenshot", "hierarchy", "logs"):
        try:
            result[kind] = capture_one(serial, directory, kind)
        except Exception as error:
            result[kind + "_error"] = str(error)
    return result


def capture_one(serial: str, directory: Path, kind: str) -> str:
    if kind == "screenshot":
        return android.screenshot(serial, directory / "screen.png")
    extension = ".xml" if kind == "hierarchy" else ".txt"
    target = directory / (kind + extension)
    content = (android.hierarchy(serial) if kind == "hierarchy"
               else android.logs(serial))
    target.write_text(content, encoding="utf-8")
    return str(target)


def run(serial: str, scenario: Scenario, root: Path,
        dry_run: bool = True) -> dict:
    if dry_run:
        return {"status": "validated", "name": scenario.name,
                "steps": len(scenario.steps), "device_actions": False}
    result = {"name": scenario.name, "serial": serial,
              "package": scenario.package, "status": "passed", "steps": []}
    started = time.monotonic()
    with android.selected(serial):
        directory = android.evidence_dir(root)
        for index, step in enumerate(scenario.steps):
            outcome = run_step(serial, scenario.package, step, started,
                               directory)
            result["steps"].append({"index": index, **outcome})
            if outcome["status"] == "failed":
                result["status"] = "failed"
                break
        result["artifacts"] = capture(serial, directory)
    result["duration_ms"] = round((time.monotonic() - started) * 1000)
    result["report"] = str(directory / "report.json")
    Path(result["report"]).write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return result


def run_step(serial: str, package: str, step: Step, started: float,
             directory: Path | None = None) -> dict:
    before = time.monotonic()
    try:
        if before - started > 600:
            raise TimeoutError("Scenario exceeded ten minutes")
        detail = execute(serial, package, step, directory)
        return {"action": step.action, "status": "passed", "detail": detail,
                "duration_ms": round((time.monotonic() - before) * 1000)}
    except Exception as error:
        return {"action": step.action, "status": "failed", "error": str(error),
                "duration_ms": round((time.monotonic() - before) * 1000)}


def compare_export(data: bytes, step: Step) -> None:
    stream = io.StringIO(data.decode(step.encoding), newline="")
    reader = csv.reader(stream, delimiter=step.delimiter, strict=True)
    for index, expected in enumerate(step.expected_rows):
        actual = next(reader, None)
        if actual != expected:
            raise AssertionError(f"Export differs at row {index + 1}")
    if next(reader, None) is not None:
        raise AssertionError("Export contains unexpected extra rows")
