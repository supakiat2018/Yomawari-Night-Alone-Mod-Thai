#!/usr/bin/env python3
"""
apply_length_fixes.py
Apply user-requested text shortenings to `yomawari1_pc_thai.csv` and recompute `TH_PUA`.
Preserves `@` quote pairs while awaiting user confirmation on global `@` handling.
"""

import collections
import csv
import json

CSV_PATH = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\yomawari1_pc_thai.csv"
MAPPING_PATH = r"D:\Users\Supakiat\Desktop\Village_in_the_Shade_ThaiMod_Dev\Mapping.json"

UPDATES = {
    40041: "จากกระบะทรายในสวน",
    43012: "ไปวางไว้ตามจุดต่างๆรอบๆ",
    43022: "ไปวางไว้ตามจุดต่างๆรอบๆ",
    43032: "ไปวางไว้ตามจุดต่างๆรอบๆ",
    43042: "ไปวางไว้ตามจุดต่างๆรอบๆ",
    43100: "กล้องฟิล์มพลาสติก",
    44123: "เอาคืนมานะเอาคืนมานะ@",
    46103: "บนกระดาษเขียนไว้",
    48031: "เป็นของโปรดของเจ้าโปโระ",
    41051: "อ่านข้างในไม่ออก",
    42143: "ได้ไพเราะและเก่งมากเลย",
    43112: "ใครเป็นคนเอามาวางไว้ตรงนี้",
    44042: "เขียนหวัดๆว่า@เอาคืนมานะ",
    46070: "ดูเหมือนเป็นหนังสือพิมพ์เก่า",
    46100: "@หนูตามหาเท่าไหร่ก็หาไม่เจอ",
    48010: "โน้ตเก่าๆเขียนไว้ว่า",
}

COMBINING_MARKS = set(
    "\u0e31\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a"
    "\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e"
)


def to_pua(text: str, mapping: dict, max_len: int) -> str:
    out = []
    i = 0
    n = len(text)
    while i < n:
        for L in range(min(max_len, n - i), 0, -1):
            sub = text[i : i + L]
            if sub in mapping:
                out.append(mapping[sub])
                i += L
                break
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def main():
    with open(MAPPING_PATH, encoding="utf-8-sig") as f:
        mapping = {str(k): str(v) for k, v in json.load(f).items() if k and v}
    max_len = max(len(k) for k in mapping)

    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
        fieldnames = list(rows[0].keys())

    applied = 0
    for r in rows:
        sid = int(r["StringID"])
        if sid in UPDATES:
            th = UPDATES[sid]
            pua = to_pua(th, mapping, max_len)
            r["TH_Standard"] = th
            r["TH_PUA"] = pua
            r["Status"] = "Translated"
            applied += 1
            print(f"  SID={sid}: TH_PUA={len(pua):2d} (Std={len(th):2d}) | {th}")

    assert applied == len(UPDATES), f"Expected {len(UPDATES)}, got {applied}"

    unmapped = sum(1 for r in rows for c in r["TH_PUA"] if c in COMBINING_MARKS)
    en_at = sum(r["EN"].count("@") for r in rows)
    th_at = sum(r["TH_Standard"].count("@") for r in rows)
    assert unmapped == 0, f"Unmapped marks: {unmapped}"
    assert en_at == th_at, f"@ parity mismatch: EN={en_at}, TH={th_at}"

    with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    gt20 = [r for r in rows if r["Category"] == "Item_Description" and len(r["TH_PUA"]) > 20]
    print(f"Updated {applied} rows cleanly. Unmapped marks={unmapped}, @ parity={en_at}=={th_at}")
    print(f"Remaining Item_Description with TH_PUA > 20: {len(gt20)}")
    print("Overall CSV Status:", dict(collections.Counter(r["Status"] for r in rows)))


if __name__ == "__main__":
    main()
