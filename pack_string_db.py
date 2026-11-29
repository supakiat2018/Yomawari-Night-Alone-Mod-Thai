#!/usr/bin/env python3
"""
pack_string_db.py
Pack translated `TH_PUA` strings from `yomawari1_pc_thai.csv` back into
`mod_data/StringListDataBase.dat` using the exact original binary layout
(including byte-for-byte self-test against the original EN `.dat`).
"""

import csv
import os
import struct

ORIG_DAT = r"C:\Users\Administrator\Downloads\LuaTools Depots\Yomawari Night Alone - สำเนา\data\StringListDataBase.dat"
CSV_PATH = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\yomawari1_pc_thai.csv"
OUT_DAT = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\mod_data\StringListDataBase.dat"


def read_dat(path: str):
    data = open(path, "rb").read()
    cnt = struct.unpack_from("<I", data, 0)[0]
    recs = []
    for i in range(cnt):
        sid, slen, off = struct.unpack_from("<III", data, 4 + i * 12)
        if slen > 0:
            p = 4 + off
            end = data.find(b"\x00", p)
            raw = data[p:end] if end != -1 else data[p:]
            s = raw.decode("utf-8", errors="strict")
            assert len(s) == slen, f"SID {sid}: len={len(s)} != {slen}"
        else:
            s = ""
        recs.append((i, sid, slen, s))
    return data, recs


def build_dat(recs) -> bytes:
    cnt = len(recs)
    pool = bytearray(b"\x00")
    cur_off = cnt * 12 + 1  # offset relative to byte 4
    table = bytearray()

    for idx, (sid, text) in enumerate(recs):
        raw = text.encode("utf-8")
        slen = len(text)
        table += struct.pack("<III", sid, slen, cur_off)
        term = b"\x00\x00" if idx < cnt - 1 else b"\x00"
        chunk = raw + term
        pool += chunk
        cur_off += len(chunk)

    return struct.pack("<I", cnt) + bytes(table) + bytes(pool)


def main():
    orig_bytes, orig_recs = read_dat(ORIG_DAT)

    # 1. Byte-for-byte format verification using original EN strings
    en_rebuilt = build_dat([(sid, s) for _, sid, _, s in orig_recs])
    assert en_rebuilt == orig_bytes, (
        f"Format mismatch vs original EN! len {len(en_rebuilt)} vs {len(orig_bytes)}"
    )
    print(f"Byte-for-byte EN format self-test PASSED ({len(orig_bytes):,} bytes, {len(orig_recs)} slots)")

    # 2. Load CSV TH_PUA map
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    csv_map = {int(r["StringID"]): r["TH_PUA"] for r in rows}

    # 3. Replace translated slots, preserving all 1,748 slots & empty/whitespace fallbacks
    thai_recs = []
    replaced = 0
    cleared = 0
    for _, sid, _, orig_s in orig_recs:
        if sid in csv_map:
            th_pua = csv_map[sid]
            thai_recs.append((sid, th_pua))
            if th_pua:
                replaced += 1
            else:
                cleared += 1
        else:
            thai_recs.append((sid, orig_s))

    os.makedirs(os.path.dirname(OUT_DAT), exist_ok=True)
    out_bytes = build_dat(thai_recs)
    with open(OUT_DAT, "wb") as f:
        f.write(out_bytes)

    # 4. Round-trip verification on mod_data/StringListDataBase.dat
    _, rt_recs = read_dat(OUT_DAT)
    assert len(rt_recs) == len(orig_recs) == 1748
    for (i1, sid1, _, _), (i2, sid2, slen2, s2), (_, expected_s) in zip(orig_recs, rt_recs, thai_recs):
        assert i1 == i2 and sid1 == sid2
        assert s2 == expected_s and len(s2) == slen2

    print(
        f"Packed & verified: {OUT_DAT}\n"
        f"  Size: {len(out_bytes):,} bytes (orig EN: {len(orig_bytes):,} B)\n"
        f"  Slots: {len(rt_recs)} total | {replaced} non-empty TH_PUA | {cleared} intentional empty | {len(orig_recs) - replaced - cleared} orig empty/fallback"
    )


if __name__ == "__main__":
    main()
