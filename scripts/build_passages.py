#!/usr/bin/env python3
"""Passage addresses: the refs index and per-chapter passage shards.

Every unit in the library is addressable as ``{catalog code}-{chapter}:{n}``
(``GEN-WOH-1:1``, ``BHC-WOH-2:V1``, ``ENUM-WOH-I:1``, ``TBWTT-2:58``). The
canonical address takes the book's catalog code and the chapter:verse part of
the unit's own refId; a few books store a shorter prefix in their data
(``ISA-6:1`` in isaiah-woh), so the stored refId is kept as ``storedRefId``
where it differs.

Writes (gitignored, regenerated on every build):

    static/v1/refs/index.html  (JSON; served at /v1/refs/ and, through the
        /v1/*/index.json rewrite in postbuild.sh, at /v1/refs/index.json.
        A file named index.json would never be reached: that rewrite wins
        over static files on Cloudflare Pages.)
        {codes: {CODE: {slug, titles, kind, originalLang, chapters, url}},
         anchors: {CODE: {canonicalRefId: anchor}}   # only where the anchor
                                                     # is not c{ch}p{n}, and
                                                     # for each address a
                                                     # merged unit absorbed
         aliases: {"genesis": ["GEN-WOH", "GEN"], ...}}

    static/v1/passages/{slug}/{chapter}.json
        one file per chapter: every unit with its original, translations,
        reference lines and official notes.

A shard per chapter, not a file per unit: the library has ~60,000 units and
Cloudflare Pages caps a deployment at 20,000 files.
"""
from __future__ import annotations

import glob
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "data" / "library"
OUT = ROOT / "static" / "v1"
SITE = "https://www.wheelofheaven.world"

# English names (and common abbreviations) a citation may use, mapped to the
# book slugs it may resolve to, in order of preference: the Wheel of Heaven
# translation first, then the public-domain edition. The linker picks the
# first book that has the cited chapter.
BIBLE_NAMES = {
    "genesis": ["genesis"], "gen": ["genesis"], "exodus": ["exodus"], "exod": ["exodus"], "ex": ["exodus"],
    "leviticus": ["leviticus"], "lev": ["leviticus"], "numbers": ["numbers"], "num": ["numbers"],
    "deuteronomy": ["deuteronomy"], "deut": ["deuteronomy"], "joshua": ["joshua"], "josh": ["joshua"],
    "judges": ["judges"], "judg": ["judges"], "ruth": ["ruth"],
    "1 samuel": ["1-samuel"], "1 sam": ["1-samuel"], "2 samuel": ["2-samuel"], "2 sam": ["2-samuel"],
    "1 kings": ["1-kings"], "1 kgs": ["1-kings"], "2 kings": ["2-kings"], "2 kgs": ["2-kings"],
    "1 chronicles": ["1-chronicles"], "2 chronicles": ["2-chronicles"],
    "ezra": ["ezra"], "nehemiah": ["nehemiah"], "esther": ["esther"], "job": ["job"],
    "psalms": ["psalms"], "psalm": ["psalms"], "ps": ["psalms"], "proverbs": ["proverbs"], "prov": ["proverbs"],
    "ecclesiastes": ["ecclesiastes"], "eccl": ["ecclesiastes"], "song of songs": ["song-of-songs"],
    "isaiah": ["isaiah"], "isa": ["isaiah"], "jeremiah": ["jeremiah"], "jer": ["jeremiah"],
    "lamentations": ["lamentations"], "ezekiel": ["ezekiel"], "ezek": ["ezekiel"], "daniel": ["daniel"], "dan": ["daniel"],
    "hosea": ["hosea"], "joel": ["joel"], "amos": ["amos"], "obadiah": ["obadiah"], "jonah": ["jonah"],
    "micah": ["micah"], "nahum": ["nahum"], "habakkuk": ["habakkuk"], "zephaniah": ["zephaniah"],
    "haggai": ["haggai"], "zechariah": ["zechariah"], "zech": ["zechariah"], "malachi": ["malachi"],
    "matthew": ["matthew"], "matt": ["matthew"], "mark": ["mark"], "luke": ["luke"], "john": ["john"],
    "acts": ["acts"], "romans": ["romans"], "rom": ["romans"],
    "1 corinthians": ["1-corinthians"], "1 cor": ["1-corinthians"], "2 corinthians": ["2-corinthians"], "2 cor": ["2-corinthians"],
    "galatians": ["galatians"], "ephesians": ["ephesians"], "philippians": ["philippians"], "colossians": ["colossians"],
    "1 thessalonians": ["1-thessalonians"], "2 thessalonians": ["2-thessalonians"],
    "1 timothy": ["1-timothy"], "2 timothy": ["2-timothy"], "titus": ["titus"], "philemon": ["philemon"],
    "hebrews": ["hebrews"], "heb": ["hebrews"], "james": ["james"], "1 peter": ["1-peter"], "2 peter": ["2-peter"],
    "1 john": ["1-john"], "2 john": ["2-john"], "3 john": ["3-john"], "jude": ["jude"],
    "revelation": ["revelation"], "rev": ["revelation"],
    "tobit": ["tobit"], "wisdom of solomon": ["wisdom-of-solomon"], "jubilees": ["jubilees"],
    "1 enoch": ["book-of-enoch"], "enoch": ["book-of-enoch"], "quran": ["quran"], "qur'an": ["quran"], "qurʾān": ["quran"],
}


def unit_address(code: str, stored: str, chapter_n, multi_chapter: bool) -> str:
    """Canonical passage address {catalog code}-{locator}. The locator is the
    stored refId minus the book's prefix (the catalog code, or a shorter one
    such as ISA- in isaiah-woh); a locator without a chapter gets the chapter
    number in books with more than one chapter (hidden-words-woh)."""
    if code and stored.startswith(code + "-"):
        loc = stored[len(code) + 1:]
    else:
        m = re.match(r"^[A-Z][A-Z0-9]*(?:-WOH)?-(.+)$", stored or "")
        loc = m.group(1) if m else (stored or "")
    if ":" not in loc and multi_chapter:
        loc = f"{chapter_n}:{loc}"
    return f"{code}-{loc}"


def unit_anchor(chapter_n, unit: dict) -> str:
    return unit.get("anchor") or f"c{chapter_n}p{unit.get('n')}"


def load(path: Path):
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def book_chapters(slug: str) -> tuple[dict, list[dict]]:
    """(meta, chapters) for split or single-file books; chapters carry `n`
    and a flat `units` list (segments flattened)."""
    meta_path = LIB / slug / "_meta.json"
    chapters: list[dict] = []
    if meta_path.exists():
        meta = load(meta_path)
        files = [LIB / slug / c["file"] for c in meta.get("chapterFiles", [])]
        if not files:
            files = sorted((LIB / slug).glob("chapter-*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
        for f in files:
            if f.exists():
                chapters.append(load(f))
    else:
        single = LIB / f"{slug}.json"
        if not single.exists():
            return {}, []
        meta = load(single)
        chapters = meta.get("chapters", [])
    for ch in chapters:
        units = ch.get("paragraphs")
        if not units and ch.get("segments"):
            units = [ln for seg in ch["segments"] for ln in seg.get("lines", [])]
        ch["_units"] = units or []
    return meta, chapters


def pick(obj, lang="en"):
    if isinstance(obj, dict):
        return obj.get(lang) or obj.get("en") or ""
    return obj or ""


def build() -> tuple[int, int]:
    catalog = load(LIB / "catalog.json")
    books = catalog["books"]
    slugs = {b["slug"] for b in books}
    codes: dict[str, dict] = {}
    anchors: dict[str, dict] = {}
    shards = 0
    units_total = 0
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    passages_root = OUT / "passages"

    for b in books:
        slug, code = b["slug"], b.get("code")
        if not code:
            continue
        meta, chapters = book_chapters(slug)
        if not chapters:
            continue
        titles = meta.get("titles") or {"en": b.get("title", slug)}
        original_lang = meta.get("originalLang") or b.get("originalLang") or meta.get("primaryLang")
        primary_lang = meta.get("primaryLang") or original_lang
        text_is_original = primary_lang == original_lang

        # Reference edition (genesis-woh -> genesis), as the reader does it.
        ref_slug = slug[:-4] if slug.endswith("-woh") and slug[:-4] in slugs else None
        ref_by_n: dict[int, dict] = {}
        ref_label = ""
        if ref_slug:
            ref_meta, ref_chapters = book_chapters(ref_slug)
            ref_label = pick(ref_meta.get("versionTitles")) or ref_slug
            for rc in ref_chapters:
                ref_by_n[rc.get("n")] = {u.get("n"): u for u in rc["_units"]}
        layers = meta.get("referenceLayers", []) if isinstance(meta, dict) else []

        book_anchors: dict[str, str] = {}
        chapter_ns = []
        for ch in chapters:
            n = ch.get("n")
            chapter_ns.append(n)
            layer_units = {}
            for layer in layers:
                lp = LIB / slug / "layers" / layer["id"] / f"chapter-{n}.json"
                if lp.exists():
                    layer_units[layer["id"]] = load(lp).get("units", {})
            out_units = []
            for u in ch["_units"]:
                stored = u.get("refId") or str(u.get("n"))
                canonical = unit_address(code, stored, n, len(chapters) > 1)
                anchor = unit_anchor(n, u)
                naive = None
                cv = canonical[len(code) + 1:].split(":")
                if len(cv) == 2:
                    naive = f"c{cv[0]}p{cv[1]}"
                if anchor != naive:
                    book_anchors[canonical] = anchor
                unit = {"refId": canonical, "anchor": anchor, "n": u.get("n")}
                if stored and stored != canonical:
                    unit["storedRefId"] = stored
                # A merged quotation (`through`, TBWTT/ETTMTTP) holds a range
                # of addresses; the ones it absorbed resolve to it.
                if u.get("through") and len(cv) == 2 and str(u.get("n")) == cv[1]:
                    unit["through"] = u["through"]
                    unit["aliases"] = [f"{code}-{cv[0]}:{k}" for k in range(u["n"] + 1, u["through"] + 1)]
                    for alias in unit["aliases"]:
                        book_anchors[alias] = anchor
                if u.get("kind") and u.get("kind") != "body":
                    unit["kind"] = u["kind"]
                if text_is_original:
                    if u.get("text"):
                        unit["original"] = u["text"]
                else:
                    orig = u.get("original") or u.get("he")
                    if orig:
                        unit["original"] = orig
                    if u.get("text"):
                        unit.setdefault("i18n", {})[primary_lang] = u["text"]
                for key in ("translit", "cuneiform", "cuneiform_confidence", "hieroglyphs", "rasm", "witness_primary", "text_lang"):
                    if u.get(key):
                        unit[key] = u[key]
                if u.get("i18n"):
                    unit.setdefault("i18n", {}).update({k: v for k, v in u["i18n"].items() if v and k != original_lang})
                refs = []
                if isinstance(u.get("reference"), dict) and (u["reference"].get("en")):
                    refs.append({"label": u["reference"].get("source") or ref_label, "text": u["reference"]["en"]})
                elif ref_by_n:
                    rv = u.get("referenceVerse") or {}
                    rch = ref_by_n.get(rv.get("chapter", n), {})
                    ru = rch.get(rv.get("n", u.get("n")))
                    if ru and ru.get("text"):
                        refs.append({"label": ref_label, "text": ru["text"]})
                for layer in layers:
                    t = layer_units.get(layer["id"], {}).get(stored) or layer_units.get(layer["id"], {}).get(canonical)
                    if t:
                        refs.append({"label": layer.get("label", layer["id"]), "text": t, "layer": layer["id"]})
                if refs:
                    unit["references"] = refs
                # citation marks kept as metadata: reference + printed label
                if u.get("cites"):
                    unit["cites"] = [{"ref": c["ref"], "label": c["label"]} for c in u["cites"]]
                notes = (u.get("notes") or {}).get("official")
                if notes:
                    unit["notes"] = notes
                out_units.append(unit)
            units_total += len(out_units)
            dump(passages_root / slug / f"{n}.json", {
                "apiVersion": "v1", "kind": "PassageChapter", "generated": generated,
                "book": slug, "code": code, "chapter": n,
                "chapterTitle": pick(ch.get("title")) if not isinstance(ch.get("title"), str) else ch.get("title"),
                "titles": titles, "originalLang": original_lang,
                "url": f"{SITE}/library/{slug}/",
                "license": ((meta.get("licensing") or {}).get("output") or {}).get("spdx") or meta.get("versionLicense") or b.get("license") or "",
                **({"notice": meta["notice"]} if meta.get("notice") else {}),
                "units": out_units,
            })
            shards += 1
        codes[code] = {
            "slug": slug, "titles": titles,
            "kind": "woh" if slug.endswith("-woh") else ("canon" if b.get("tradition") == "raelian" else "edition"),
            "originalLang": original_lang, "chapters": chapter_ns,
            "url": f"{SITE}/library/{slug}/",
        }
        if book_anchors:
            anchors[code] = book_anchors

    by_slug = {v["slug"]: k for k, v in codes.items()}
    aliases = {}
    for name, bases in BIBLE_NAMES.items():
        found = []
        for base in bases:
            for s in (f"{base}-woh", base):
                if s in by_slug:
                    found.append(by_slug[s])
        if found:
            aliases[name] = found
    dump(OUT / "refs" / "index.html", {
        "apiVersion": "v1", "kind": "RefIndex", "generated": generated,
        "pattern": "{CODE}-{locator}; locator is chapter:n for most books (GEN-WOH-1:26), tablet and column for some (ATRA-WOH-II:vii.5)",
        "passages": "/v1/passages/{slug}/{chapter}.json",
        "codes": codes, "anchors": anchors, "aliases": aliases,
    })
    return shards, units_total


def main() -> int:
    if not (LIB / "catalog.json").exists():
        print("  passages: data/library missing; skipping")
        return 0
    shards, units = build()
    print(f"  passages: {units} units in {shards} chapter shards; refs index written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
