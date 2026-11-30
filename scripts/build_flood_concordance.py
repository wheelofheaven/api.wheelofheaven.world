#!/usr/bin/env python3
"""Project the reviewed core concordance into API files and the www reading view.

Run manually with sibling core and www checkouts; normal deployment serves the
committed outputs and does not require core. --check detects projection drift.
"""

import argparse
import csv
import hashlib
import html
import io
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.2"
START = "<!-- flood-concordance:start -->"
END = "<!-- flood-concordance:end -->"
LABELS = {
    "survivor": "Survivor", "flood_decreed_by": "Flood decreed by",
    "warned_by": "Warned by", "cause": "Cause", "vessel": "Vessel",
    "birds_released": "Birds released", "landing_place": "Landing place",
    "aftermath": "Aftermath",
}
STATES = {
    "attested": "Attested", "not_stated": "Not stated in the inspected passage",
    "text_damaged": "Undetermined: damaged text", "uncertain": "Uncertain",
    "not_checked": "Not checked", "explicitly_absent": "Explicitly absent",
}


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def csv_text(columns, rows):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def reference_text(refs, sources):
    return " | ".join(f"{sources[r['source_id']]['edition']}: {r['locator']} "
                      f"({sources[r['source_id']]['url']})" for r in refs)


def project(data, baseline, digest):
    sources = {s["id"]: s for s in data["sources"]}
    old = {r["id"]: r for r in baseline["rows"]}
    # Preserve the original column names/order; append explicit evidence metadata.
    columns = baseline["columns"] + ["inspected_scope"]
    for field in data["fields"]:
        columns += [field + suffix for suffix in ("_state", "_references", "_note")]
    columns += ["chronology"]
    rows, observations, dates = [], [], []
    for row in data["rows"]:
        composed = row["chronology"]["composition"]
        item = {k: row[k] for k in ("id", "tradition", "source_text", "inspected_scope")}
        item["approx_date"] = composed["value"] or "Composition date not independently verified in this revision"
        item["woh_library"] = old[row["id"]]["woh_library"]
        if row["id"] == "sumerian-ziusudra":
            item["woh_library"] = "https://www.wheelofheaven.world/library/flood-story-woh/"
        if row["id"] == "islamic-nuh":
            # Qur'an 11 is in the Arabic edition; the WoH translation covers other suras.
            item["woh_library"] = "https://www.wheelofheaven.world/library/quran/"
        for field, cell in row["cells"].items():
            item[field] = cell["value"] if cell["value"] is not None else STATES[cell["state"]]
            item[field + "_state"] = cell["state"]
            item[field + "_references"] = reference_text(cell["references"], sources)
            item[field + "_note"] = cell["note"]
            observations.append({"row_id": row["id"], "tradition": row["tradition"],
                                 "source_text": row["source_text"], "inspected_scope": row["inspected_scope"],
                                 "field": field, "value": cell["value"] or "", "state": cell["state"],
                                 "references": item[field + "_references"], "note": cell["note"]})
        item["chronology"] = row["chronology"]
        item["edition_source_ids"] = row["edition_source_ids"]
        item["observations"] = row["cells"]
        item["legacy_date"] = row["legacy_date"]
        item["editorial_note"] = row["editorial_note"]
        rows.append(item)
        for kind, entry in row["chronology"].items():
            dates.append({"row_id": row["id"], "date_kind": kind, "value": entry["value"] or "",
                          "status": entry["status"], "references": reference_text(entry["references"], sources),
                          "note": entry["note"]})
    result = {
        "name": baseline["name"],
        "description": "Eleven textual flood accounts with 88 passage-level observations, evidence states, named editions and qualified chronology. Row count is not evidence of a shared event.",
        "license": "CC0-1.0", "version": VERSION, "updated": data["reviewed_on"],
        "landing_page": baseline["landing_page"], "columns": columns, "count": len(rows),
        "row_unit": data["row_unit"], "fields": data["fields"],
        "state_definitions": data["state_definitions"],
        "chronology_policy": data["chronology_policy"],
        "chronology_state_definitions": data["chronology_state_definitions"],
        "compatibility": "The first 13 columns and account IDs are retained. Unknown observations now carry explicit labels and states. approx_date contains only a qualified composition estimate or an explicit unresolved label; former mixed dates remain unendorsed in legacy_date. JSON observations preserve nulls; CSV chronology is JSON-encoded.",
        "review": {"scope": "Selected-source verification of all 88 observations and five positive chronology entries; not original-language collation or historical-event verification.",
                   "limitations": "Ten composition dates remain unreassessed. Source adaptations and restorations are disclosed; related textual streams are not independent evidence."},
        "provenance": {"research_file": "core/docs/research/flood-concordance/concordance.json",
                       "research_sha256": digest, "research_format_version": data["format_version"],
                       "baseline_version": data["baseline_version"], "core_bindings": data["core_bindings"]},
        "sources": data["sources"], "relationships": data["relationships"], "rows": rows,
    }
    flat = [dict(r, chronology=json.dumps(r["chronology"], ensure_ascii=False)) for r in rows]
    return result, {
        "flood-myths.json": json_text(result),
        "flood-myths.csv": csv_text(columns, flat),
        "flood-myths-observations.csv": csv_text(list(observations[0]), observations),
        "flood-myths-chronology.csv": csv_text(list(dates[0]), dates),
    }


def reading_view(data):
    esc = html.escape
    sources = {s["id"]: s for s in data["sources"]}
    parts = [START, '<div data-ai-concordance="flood-myths">']
    for row in data["rows"]:
        parts += [f'<details class="dataset__account" id="account-{esc(row["id"])}">',
                  f'<summary><strong>{esc(row["tradition"])}</strong> · {esc(row["source_text"])}</summary>',
                  f'<p><strong>Inspected scope:</strong> {esc(row["inspected_scope"])}</p>', '<dl>']
        for field, cell in row["cells"].items():
            parts.append(f'<dt><strong>{LABELS[field]}</strong> · <em>{STATES[cell["state"]]}</em></dt>')
            parts.append(f'<dd data-evidence-state="{cell["state"]}">')
            if cell["value"] is not None:
                parts.append(f'<p>{esc(cell["value"])}</p>')
            if cell["note"]:
                parts.append(f'<p>{esc(cell["note"])}</p>')
            links = [f'<a href="{esc(sources[r["source_id"]]["url"], quote=True)}">{esc(sources[r["source_id"]]["title"])} — {esc(r["locator"])}</a>' for r in cell["references"]]
            parts.append('<p><small>' + '; '.join(links) + '</small></p></dd>')
        parts.append('</dl>')
        for kind, entry in row["chronology"].items():
            if entry["value"] is not None:
                refs = reference_text(entry["references"], sources)
                parts.append(f'<p><strong>{esc(kind.replace("_", " ").title())}:</strong> {esc(entry["value"])}. {esc(entry["note"])}</p>')
                parts.append(f'<p><small>{esc(refs)}</small></p>')
        parts.append('</details>')
    parts += ['</div>', '', '### Editions and access', '',
              'These are the representations used for the observations. Several are adapted excerpts; their limits remain part of each citation.', '']
    for source in data["sources"]:
        # The initial Foster excerpt is retained in JSON as audit provenance,
        # but the displayed Atrahasis row now cites SEAL.
        if not any(source["id"] == r["source_id"] for row in data["rows"]
                   for cell in row["cells"].values() for r in cell["references"]) and source["id"] != 'sum-penn-cbs10673':
            continue
        parts += [f'<details class="dataset__source" id="source-{esc(source["id"])}">',
                  f'<summary>{esc(source["title"])}</summary>',
                  f'<p>{esc(source["edition"])}</p>',
                  f'<p><strong>Read:</strong> {esc(source["inspected_scope"])}</p>',
                  f'<p>{esc(source["limitations"])}</p>',
                  f'<p><a href="{esc(source["url"], quote=True)}">Open source</a></p>', '</details>']
    parts.append(END)
    return '\n'.join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--core', type=Path, default=ROOT.parent / 'core')
    parser.add_argument('--site', type=Path, default=ROOT.parent / 'www.wheelofheaven.world')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    checker = runpy.run_path(str(args.core / 'scripts/research/check_flood_concordance.py'))
    data, baseline = checker['checked_data']()
    raw = (args.core / 'docs/research/flood-concordance/concordance.json').read_bytes()
    _, files = project(data, baseline, hashlib.sha256(raw).hexdigest())
    outputs = {}
    for name, value in files.items():
        outputs[ROOT / 'static/v1/datasets' / name] = value
        outputs[args.site / 'static/datasets' / name] = value
    page = args.site / 'content/datasets/flood-myths.md'
    text = page.read_text()
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) >= text.index(END):
        raise ValueError('Dataset page must contain one ordered pair of projection markers')
    before, rest = text.split(START)
    _, after = rest.split(END)
    outputs[page] = before + reading_view(data) + after
    stale = []
    for path, expected in outputs.items():
        if args.check:
            if not path.exists() or path.read_text() != expected:
                stale.append(str(path))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(expected)
    if stale:
        raise SystemExit('Stale flood projections:\n' + '\n'.join(stale))
    print(f'PASS: flood concordance {VERSION}, 11 accounts, 88 observations; {len(outputs)} synchronized projections')


if __name__ == '__main__':
    main()
