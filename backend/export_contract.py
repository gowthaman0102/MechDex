"""Run from backend with --check in verification, or without it to refresh."""

import argparse
import json
from pathlib import Path

from app import create_app

app = create_app()

target = Path(__file__).resolve().parents[1] / "docs" / "contracts" / "openapi.json"


def snapshot():
    return (
        json.dumps(app.openapi(), sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != snapshot():
            raise SystemExit(
                "OpenAPI drift. Review changes, then regenerate the contract."
            )
        print("OpenAPI snapshot matches the application.")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(snapshot(), encoding="utf-8", newline="\n")
        print("Exported", target.name)
