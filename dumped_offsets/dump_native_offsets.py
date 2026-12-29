#!/usr/bin/env python3
"""Dump RDR2 native-handler offsets from a PS4 ELF eboot.bin.

The report is static-analysis output. Offsets are ELF virtual addresses, matching
base + offset usage in Project-Dead-main/src/native_invoker.h. Verify the input
build ID/title/version before using any generated offsets in a runtime plugin.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_EBOOT = ROOT / "eboot.bin"
DEFAULT_HEADER = ROOT / "Project-Dead-main" / "src" / "native_hashes_132.h"
DEFAULT_RESOLVER = ROOT / "Project-Dead-main" / "src" / "native_invoker.cpp"
DEFAULT_OUT = ROOT / "Project-Dead-main" / "build"

# These are the natives required by module_start and the menu draw/input path.
CRITICAL = (
    "NAT_GET_FRAME_COUNT",
    "NAT_GET_PLAYER_PED",
    "NAT_PLAYER_ID",
    "NAT_PLAYER_PED_ID",
    "NAT_DOES_ENTITY_EXIST",
    "NAT_DRAW_RECT",
    "NAT_VAR_STRING",
    "NAT_BG_DISPLAY_TEXT",
    "NAT_IS_CONTROL_PRESSED",
    "NAT_IS_DISABLED_CONTROL_PRESSED",
    "NAT_IS_DISABLED_CONTROL_JUST_PRESSED",
    "NAT_DISABLE_CONTROL_ACTION",
    "NAT_SET_INPUT_EXCLUSIVE",
)

ELF_HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
PROGRAM_HEADER = struct.Struct("<IIQQQQQQ")
NATIVE_ROW = re.compile(
    r"\{\s*(NAT_[A-Z0-9_]+),\s*(0x[0-9A-Fa-f]+)ULL,\s*"
    r"(0x[0-9A-Fa-f]+)U,\s*\"([^\"]+)\"\s*\}"
)
ALIAS_ROW = re.compile(r"\{\s*(0x[0-9A-Fa-f]+)ULL,\s*(NAT_[A-Z0-9_]+)\s*\}")


def parse_native_table(header_path: Path) -> list[dict]:
    text = header_path.read_text(encoding="utf-8")
    rows = [
        {"id": native_id, "hash": int(native_hash, 16),
         "fallback_offset": int(fallback, 16), "name": name}
        for native_id, native_hash, fallback, name in NATIVE_ROW.findall(text)
    ]
    if not rows:
        raise ValueError(f"no native table entries found in {header_path}")
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("native table contains duplicate NativeId entries")
    return rows


def parse_aliases(resolver_path: Path) -> list[dict]:
    text = resolver_path.read_text(encoding="utf-8")
    return [
        {"hash": int(native_hash, 16), "id": native_id}
        for native_hash, native_id in ALIAS_ROW.findall(text)
    ]


def parse_elf(data: bytes) -> tuple[dict, list[dict]]:
    if len(data) < ELF_HEADER.size:
        raise ValueError("input is shorter than an ELF64 header")
    fields = ELF_HEADER.unpack_from(data)
    ident, elf_type, machine, version, entry, phoff, _shoff, _flags, ehsize, phentsize, phnum, *_ = fields
    if ident[:4] != b"\x7fELF" or ident[4] != 2 or ident[5] != 1:
        raise ValueError("input is not a little-endian ELF64 file")
    if machine != 62:
        raise ValueError(f"expected x86-64 ELF (e_machine=62), found {machine}")
    if version != 1 or ehsize < ELF_HEADER.size:
        raise ValueError("invalid ELF header version or size")
    if phentsize < PROGRAM_HEADER.size or phnum == 0:
        raise ValueError("invalid or missing ELF program-header table")
    if phoff > len(data) or phnum > (len(data) - phoff) // phentsize:
        raise ValueError("program-header table extends beyond the file")

    segments = []
    for index in range(phnum):
        pos = phoff + index * phentsize
        p_type, p_flags, p_offset, p_vaddr, _paddr, p_filesz, p_memsz, p_align = PROGRAM_HEADER.unpack_from(data, pos)
        if p_type != 1 or not p_memsz:
            continue
        if p_filesz > p_memsz or p_offset > len(data) or p_filesz > len(data) - p_offset:
            raise ValueError(f"PT_LOAD segment {index} has invalid file/memory bounds")
        segments.append({
            "index": index, "offset": p_offset, "vaddr": p_vaddr,
            "filesz": p_filesz, "memsz": p_memsz, "flags": p_flags,
            "align": p_align,
        })
    if not segments:
        raise ValueError("ELF has no non-empty PT_LOAD segments")
    return {
        "type": elf_type, "machine": machine, "entry": entry,
        "program_header_offset": phoff, "program_header_count": phnum,
    }, segments


def in_segment(address: int, segments: list[dict], executable_only: bool = False) -> bool:
    for seg in segments:
        if executable_only and not (seg["flags"] & 1):
            continue
        if seg["vaddr"] <= address < seg["vaddr"] + seg["memsz"]:
            return True
    return False


def file_offset_for_vaddr(address: int, segments: list[dict]) -> int | None:
    for seg in segments:
        delta = address - seg["vaddr"]
        if 0 <= delta < seg["filesz"]:
            return seg["offset"] + delta
    return None


def scan(data: bytes, segments: list[dict], natives: list[dict], aliases: list[dict]) -> dict[str, list[dict]]:
    by_hash: dict[int, list[dict]] = {}
    for row in natives:
        by_hash.setdefault(row["hash"], []).append({"id": row["id"], "kind": "primary"})
    for row in aliases:
        if row["id"] in {native["id"] for native in natives}:
            by_hash.setdefault(row["hash"], []).append({"id": row["id"], "kind": "alias"})

    found: dict[str, list[dict]] = {row["id"]: [] for row in natives}
    prefix = b"\x48\xb9"
    for seg in segments:
        if not (seg["flags"] & 1) or not seg["filesz"]:
            continue
        begin = seg["offset"]
        end = begin + seg["filesz"]
        cursor = begin
        while True:
            anchor_file = data.find(prefix, cursor, end)
            if anchor_file < 0:
                break
            cursor = anchor_file + 1
            if anchor_file + 17 > end:
                continue
            native_hash = struct.unpack_from("<Q", data, anchor_file + 2)[0]
            mapped = by_hash.get(native_hash)
            if not mapped:
                continue
            rex, opcode, modrm = data[anchor_file + 10:anchor_file + 13]
            if rex not in (0x48, 0x4C) or opcode != 0x8D or (modrm & 0xC7) != 0x05:
                continue
            rel = struct.unpack_from("<i", data, anchor_file + 13)[0]
            anchor_vaddr = seg["vaddr"] + (anchor_file - begin)
            target_vaddr = anchor_vaddr + 17 + rel
            if not in_segment(target_vaddr, segments, executable_only=True):
                continue
            candidate = {
                "handler_vaddr": target_vaddr,
                "handler_file_offset": file_offset_for_vaddr(target_vaddr, segments),
                "anchor_vaddr": anchor_vaddr,
                "anchor_file_offset": anchor_file,
                "hash": native_hash,
                "anchor_kind": None,
            }
            for item in mapped:
                candidate_for_id = dict(candidate)
                candidate_for_id["anchor_kind"] = item["kind"]
                found[item["id"]].append(candidate_for_id)

    # Collapse repeated copies of the same hash/target while retaining distinct targets.
    for native_id, candidates in found.items():
        unique = {}
        for candidate in candidates:
            key = (candidate["hash"], candidate["handler_vaddr"], candidate["anchor_vaddr"])
            unique.setdefault(key, candidate)
        found[native_id] = list(unique.values())
    return found


def hex_or_none(value: int | None) -> str | None:
    return f"0x{value:X}" if value is not None else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eboot", type=Path, default=DEFAULT_EBOOT, help="input eboot.bin (default: ./eboot.bin)")
    parser.add_argument("--header", type=Path, default=DEFAULT_HEADER, help="native hash table header")
    parser.add_argument("--resolver", type=Path, default=DEFAULT_RESOLVER, help="resolver source; aliases are read from it")
    parser.add_argument("--title-id", default="", help="optional title ID label for the report")
    parser.add_argument("--version", default="", help="optional game version label for the report")
    parser.add_argument("--json", type=Path, default=DEFAULT_OUT / "native_offsets.json", help="JSON report path")
    parser.add_argument("--csv", type=Path, default=DEFAULT_OUT / "native_offsets.csv", help="CSV report path")
    args = parser.parse_args()

    try:
        data = args.eboot.read_bytes()
        elf, segments = parse_elf(data)
        natives = parse_native_table(args.header)
        aliases = parse_aliases(args.resolver)
        found = scan(data, segments, natives, aliases)
    except (OSError, ValueError, struct.error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    records = []
    for native in natives:
        candidates = found[native["id"]]
        primary = [item for item in candidates if item["anchor_kind"] == "primary"]
        usable = primary if primary else candidates
        target_values = sorted({item["handler_vaddr"] for item in usable})
        status = "missing" if not usable else ("resolved" if len(target_values) == 1 else "ambiguous")
        selected = target_values[0] if status == "resolved" else None
        records.append({
            "id": native["id"], "name": native["name"],
            "hash": hex_or_none(native["hash"]),
            "fallback_offset": hex_or_none(native["fallback_offset"] or None),
            "status": status,
            "offset": hex_or_none(selected),
            "candidates": [
                {"offset": hex_or_none(item["handler_vaddr"]),
                 "file_offset": hex_or_none(item["handler_file_offset"]),
                 "anchor_offset": hex_or_none(item["anchor_vaddr"]),
                 "anchor_file_offset": hex_or_none(item["anchor_file_offset"]),
                 "hash": hex_or_none(item["hash"]),
                 "anchor_kind": item["anchor_kind"]}
                for item in candidates
            ],
        })

    resolved_count = sum(row["status"] == "resolved" for row in records)
    ambiguous_count = sum(row["status"] == "ambiguous" for row in records)
    missing_count = sum(row["status"] == "missing" for row in records)
    critical_rows = {row["id"]: row for row in records}
    digest = hashlib.sha256(data).hexdigest()
    report = {
        "input": str(args.eboot.resolve()),
        "sha256": digest,
        "size": len(data),
        "claimed_title_id": args.title_id or None,
        "claimed_version": args.version or None,
        "label_provenance": "Command-line labels are annotations; ELF metadata does not verify title ID or game version.",
        "elf": {**elf, "type_hex": hex(elf["type"]), "entry_hex": hex(elf["entry"])},
        "segments": [
            {**seg, "offset_hex": hex(seg["offset"]), "vaddr_hex": hex(seg["vaddr"]),
             "filesz_hex": hex(seg["filesz"]), "memsz_hex": hex(seg["memsz"]),
             "flags_hex": hex(seg["flags"])}
            for seg in segments
        ],
        "summary": {
            "native_count": len(records), "resolved": resolved_count,
            "ambiguous": ambiguous_count, "missing": missing_count,
            "critical_resolved": sum(critical_rows[item]["status"] == "resolved" for item in CRITICAL),
            "critical_total": len(CRITICAL),
            "critical_natives": list(CRITICAL),
        },
        "natives": records,
    }

    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    with args.csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("id", "name", "hash", "fallback_offset", "status", "offset", "candidates"))
        writer.writeheader()
        for row in records:
            writer.writerow({**row, "candidates": json.dumps(row["candidates"], separators=(",", ":"))})

    print(f"Input:       {args.eboot}")
    print(f"SHA-256:     {digest}")
    print(f"ELF type:    {hex(elf['type'])}; entry={hex(elf['entry'])}; load segments={len(segments)}")
    print(f"Natives:     {resolved_count}/{len(records)} resolved; {ambiguous_count} ambiguous; {missing_count} missing")
    print(f"Menu core:   {report['summary']['critical_resolved']}/{len(CRITICAL)} resolved")
    for native_id in CRITICAL:
        row = critical_rows[native_id]
        print(f"  {native_id:<42} {row['status']:<9} {row['offset'] or '-'}")
    for row in records:
        if row["status"] != "resolved" and row["id"] not in CRITICAL:
            detail = ", ".join(sorted({item["offset"] for item in row["candidates"]})) or "-"
            print(f"  {row['id']:<42} {row['status']:<9} {detail}")
    print(f"JSON:        {args.json}")
    print(f"CSV:         {args.csv}")
    return 0 if all(critical_rows[item]["status"] == "resolved" for item in CRITICAL) else 1


if __name__ == "__main__":
    raise SystemExit(main())
