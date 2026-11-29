#!/usr/bin/env python3
"""
export_night_alone_csv.py
Extract all translatable strings from Yomawari: Night Alone (`StringListDataBase.dat` +
`StringListDataBase_jp.dat`) into a UTF-8 BOM CSV for Thai translation.
Reads the game directory read-only and writes output into the working directory.
"""

import collections
import csv
import os
import struct

GAME_DATA_DIR = r"C:\Users\Administrator\Downloads\LuaTools Depots\Yomawari Night Alone\data"
OUT_CSV = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\yomawari1_pc_thai.csv"


def read_string_db(path: str):
    with open(path, "rb") as f:
        data = f.read()
    cnt = struct.unpack_from("<I", data, 0)[0]
    recs = []
    for i in range(cnt):
        sid, slen, off = struct.unpack_from("<III", data, 4 + i * 12)
        if slen > 0:
            p = 4 + off
            end = data.find(b"\x00", p)
            raw = data[p:end] if end != -1 else data[p:]
            s = raw.decode("utf-8", errors="replace")
            assert len(s) == slen, f"{path}[{i}] sid={sid}: len({s!r})={len(s)} != {slen}"
        else:
            s = ""
        recs.append((i, sid, slen, s))
    return recs


def classify_id(sid: int) -> str:
    if sid < 20000:
        return "System_UI_Controls"
    if sid < 30000:
        return "Item_Name"
    if sid < 50000:
        return "Item_Description"
    if sid < 60000:
        return "Bulletin_Board_Lore"
    if sid < 70000:
        return "Event_Misc"
    if sid < 80000:
        return "Chapter_Location"
    if sid < 90000:
        return "Location_Code"
    if sid < 100000:
        return "Objective"
    return "Story_Dialogue"


def main():
    en_recs = read_string_db(os.path.join(GAME_DATA_DIR, "StringListDataBase.dat"))
    jp_recs = read_string_db(os.path.join(GAME_DATA_DIR, "StringListDataBase_jp.dat"))
    jp_map = {sid: (slen, s) for _, sid, slen, s in jp_recs}

    rows_out = []
    cat_counts = collections.Counter()
    for idx, sid, en_len, en_str in en_recs:
        if not en_str.strip():
            continue
        jp_len, jp_str = jp_map.get(sid, (0, ""))
        cat = classify_id(sid)
        cat_counts[cat] += 1
        rows_out.append([idx, sid, cat, jp_len, en_len, jp_str, en_str, "", "", "Untranslated"])

    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "RecordIndex",
                "StringID",
                "Category",
                "CharCount_JP",
                "CharCount_EN",
                "JP",
                "EN",
                "TH_Standard",
                "TH_PUA",
                "Status",
            ]
        )
        w.writerows(rows_out)

    print(f"Exported {len(rows_out)} non-empty EN rows (out of {len(en_recs)} slots) -> {OUT_CSV}")
    print("Category breakdown:")
    for cat, n in cat_counts.items():
        print(f"  {cat:22s}: {n:4d} rows")


if __name__ == "__main__":
    main()
