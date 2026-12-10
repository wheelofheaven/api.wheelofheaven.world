#!/usr/bin/env python3
"""Project the core passage parallels (core RFC 0011) into the API.

Run manually with a sibling core checkout; the output is committed, because
the Cloudflare build has no core checkout (same pattern as
build_flood_concordance.py).

    python3 scripts/build_parallels.py [--core ../core] [--check]

Writes static/v1/parallels/index.html (JSON; served at /v1/parallels/ and,
through the /v1/*/index.json rewrite, at /v1/parallels/index.json; a file
named index.json would never be reached). Rejected records are left out.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "static" / "v1" / "parallels" / "index.html"


def render(core: Path) -> str:
    src = json.loads((core / "model" / "parallels" / "parallels.json").read_text(encoding="utf-8"))
    records = [r for r in src["parallels"] if r.get("status") != "rejected"]
    doc = {
        "apiVersion": "v1",
        "kind": "PassageParallels",
        "formatVersion": src.get("format_version"),
        "source": "https://github.com/wheelofheaven/core/blob/main/model/parallels/parallels.json",
        "note": "Interpretations, not source reports. 'proposed' records are not yet reviewed. "
                "Addresses resolve through /v1/refs/index.json.",
        "count": len(records),
        "parallels": records,
    }
    return json.dumps(doc, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", type=Path, default=ROOT.parent / "core")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    text = render(args.core)
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("parallels projection is stale; run scripts/build_parallels.py")
            return 1
        print("parallels projection up to date")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
