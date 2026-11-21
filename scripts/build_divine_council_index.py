#!/usr/bin/env python3
"""Project the reviewed core Divine-Council Index audit into the API files.

Reads core/docs/research/divine-council-index/{audit.json,release-1.2.json}
and writes static/v1/datasets/divine-council-index{.json,.csv,-observations.csv}.
Run manually with a sibling core checkout; deployment serves the committed
outputs. --check reports drift without writing.
"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.2"
FIELDS = ["reference", "council_term", "presiding_figure", "members", "function"]
BASE_COLUMNS = ["id", "tradition", "source_text", "reference", "council_term",
                "presiding_figure", "members", "function", "woh_library"]
STATE_LABELS = {
    "attested": "Attested", "qualified": "Qualified", "not_stated": "Not stated in the inspected passage",
    "text_damaged": "Undetermined: damaged text", "uncertain": "Uncertain", "not_checked": "Not checked",
}


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def csv_text(columns, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def references(obs, sources):
    parts = []
    for key in obs["source_keys"]:
        s = sources[key]
        parts.append(f"{s['title']}: {obs['locator']} ({s['url']})" if obs["locator"] else f"{s['title']} ({s['url']})")
    return " | ".join(parts)


def project(audit, release, baseline, digest):
    sources = {s["key"]: s for s in audit["sources"]}
    obs = {(o["row_id"], o["field"]): o for o in audit["observations"]}
    withdrawn = {w["row_id"] for w in release["withdrawn"]}
    columns = BASE_COLUMNS + ["scene_type", "deliberation", "deliberation_locator"]
    for field in FIELDS:
        columns += [field + suffix for suffix in ("_state", "_references", "_note")]
    rows, flat_obs = [], []
    for old in baseline["rows"]:
        rid = old["id"]
        if rid in withdrawn:
            continue
        decision = release["rows"][rid]
        overrides = decision.get("values", {})
        item = {"id": rid, "tradition": old["tradition"]}
        st = obs.get((rid, "source_text"))
        item["source_text"] = st["proposed_value"] if st else old["source_text"]
        item["woh_library"] = old["woh_library"]
        if rid == "babylonian-enuma-elish":
            item["woh_library"] = "https://www.wheelofheaven.world/library/enuma-elish/"
        item["scene_type"] = decision["scene_type"]
        item["deliberation"] = decision["deliberation"]
        item["deliberation_locator"] = decision["deliberation_locator"]
        cells = {}
        for field in FIELDS:
            o = obs[(rid, field)]
            value = overrides.get(field, o["proposed_value"])
            item[field] = value
            item[field + "_state"] = o["state"]
            item[field + "_references"] = references(o, sources)
            item[field + "_note"] = o["note"]
            cells[field] = {"value": value, "state": o["state"], "locator": o["locator"],
                            "source_ids": o["source_keys"], "note": o["note"],
                            "value_edited_for_release": field in overrides}
            flat_obs.append({"row_id": rid, "tradition": item["tradition"], "source_text": item["source_text"],
                             "field": field, "value": value, "state": o["state"],
                             "references": item[field + "_references"], "note": o["note"]})
        item["observations"] = cells
        item["legacy"] = {k: old[k] for k in FIELDS}
        rows.append(item)
    used = {k for r in rows for c in r["observations"].values() for k in c["source_ids"]}
    traditions = sorted({r["tradition"] for r in rows})
    result = {
        "name": baseline["name"],
        "description": (f"{len(rows)} passages showing divine beings gathered with a ruler (assembly, court, "
                        "throne vision or allotment) across "
                        f"{len(traditions)} traditions, each field checked against a named edition with an "
                        "evidence state. Row count is not evidence of a shared institution."),
        "license": "CC0-1.0", "version": VERSION, "updated": release["decided_on"],
        "landing_page": baseline["landing_page"], "columns": columns, "count": len(rows),
        "row_unit": "One passage in an inspected edition; not a whole tradition.",
        "inclusion_rule": release["inclusion_rule"],
        "scene_types": release["scene_types"],
        "deliberation_states": release["deliberation_states"],
        "fields": FIELDS,
        "state_definitions": audit["state_definitions"],
        "withdrawn": release["withdrawn"],
        "compatibility": ("The nine 1.1 columns and row IDs are retained; one row is withdrawn (see 'withdrawn'). "
                          "scene_type, deliberation and per-field state, references and note columns are added. "
                          "The 1.1 values are kept per row under 'legacy' for comparison, not endorsed."),
        "review": {"verdict": audit["review"]["verdict"], "date": audit["review"]["date"],
                   "scope": "Independent re-check of the high-impact findings at their locators and 25 attested spot checks; not original-language collation."},
        "provenance": {"research_file": "core/docs/research/divine-council-index/audit.json",
                       "research_sha256": digest, "research_format_version": audit["format_version"],
                       "baseline_version": audit["baseline_version"], "core_bindings": audit["core_bindings"]},
        "sources": [s for s in audit["sources"] if s["key"] in used],
        "rows": rows,
    }
    flat = [{k: v for k, v in r.items() if k not in ("observations", "legacy")} for r in rows]
    return {
        "divine-council-index.json": json_text(result),
        "divine-council-index.csv": csv_text(columns, flat),
        "divine-council-index-observations.csv": csv_text(list(flat_obs[0]), flat_obs),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", type=Path, default=ROOT.parent / "core")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    research = args.core / "docs/research/divine-council-index"
    raw = (research / "audit.json").read_bytes()
    audit = json.loads(raw)
    release = json.loads((research / "release-1.2.json").read_text())
    baseline = json.loads((research / "baseline-1.1.json").read_text())
    if hashlib.sha256((research / "baseline-1.1.json").read_bytes()).hexdigest() != audit["baseline_sha256"]:
        raise SystemExit("Baseline does not match the audit's recorded SHA-256")
    files = project(audit, release, baseline, hashlib.sha256(raw).hexdigest())
    stale = []
    for name, text in files.items():
        path = ROOT / "static/v1/datasets" / name
        if args.check:
            if not path.exists() or path.read_text() != text:
                stale.append(str(path))
        else:
            path.write_text(text)
    if stale:
        raise SystemExit("Stale divine-council projections:\n" + "\n".join(stale))
    data = json.loads(files["divine-council-index.json"])
    print(f"PASS: divine-council index {VERSION}, {data['count']} rows, "
          f"{len(data['rows']) * len(FIELDS)} observations; {len(files)} files")


if __name__ == "__main__":
    main()
