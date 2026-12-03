"""Run the same validated scenarios through a local CLI or the MCP."""
import argparse
import json
from pathlib import Path

from scenarios import Scenario, run
from server import ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--execute", action="store_true")
    options = parser.parse_args()
    scenario = Scenario.model_validate_json(
        options.scenario.read_text(encoding="utf-8-sig")
    )
    result = run(options.serial, scenario, ROOT, not options.execute)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
