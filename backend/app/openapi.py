"""Regenerate the shared JSON OpenAPI snapshot."""

import json
from pathlib import Path

from .main import app

SNAPSHOT = Path(__file__).resolve().parents[2] / "contracts/claimlens-openapi.json"


def serialized_openapi() -> str:
    return (
        json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


if __name__ == "__main__":
    SNAPSHOT.write_text(serialized_openapi(), encoding="utf-8")
