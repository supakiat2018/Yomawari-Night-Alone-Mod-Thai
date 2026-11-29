#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
csv_to_pua_gui.py
โปรแกรม GUI สำหรับแปลงข้อความภาษาไทยในไฟล์ CSV ให้เป็นรหัส PUA (Private Use Area)
ตาม Mapping.json (เช่น สำหรับใช้กับฟอนต์ Garuda-PUA)

วิธีรัน:
    python csv_to_pua_gui.py
"""

import csv
import json
import os
import sys
import threading
import time
import traceback

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


# ---------------------------------------------------------------------------
# Logic การแปลง (Thai -> PUA)
# ---------------------------------------------------------------------------

def find_default_mapping(csv_path: str = "") -> str:
    """ค้นหาไฟล์ Mapping.json อัตโนมัติจากโฟลเดอร์ของไฟล์ CSV หรือโฟลเดอร์ของสคริปต์"""
    candidates = []
    if csv_path:
        csv_dir = os.path.dirname(os.path.abspath(csv_path))
        candidates.extend([
            os.path.join(csv_dir, "Mapping.json"),
            os.path.join(csv_dir, "mapping.json"),
        ])
    script_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.extend([
        os.path.join(script_dir, "Mapping.json"),
        os.path.join(script_dir, "mapping.json"),
        "Mapping.json",
        "mapping.json",
    ])
    for p in candidates:
        if os.path.isfile(p):
            return os.path.abspath(p)
    return ""


def load_mapping(mapping_path: str) -> dict:
    """โหลดไฟล์ Mapping.json (คีย์ = ข้อความไทย, ค่า = รหัส PUA)"""
    if not os.path.isfile(mapping_path):
        raise FileNotFoundError(f"ไม่พบไฟล์ Mapping: {mapping_path}")
    with open(mapping_path, encoding="utf-8-sig") as f:
        mapping = json.load(f)
    mapping = {str(k): str(v) for k, v in mapping.items() if k and v}
    if not mapping:
        raise ValueError("ไฟล์ Mapping.json ไม่มีข้อมูล mapping ที่ถูกต้อง")
    return mapping


def convert_text_to_pua(text: str, mapping: dict, max_len: int) -> str:
    """
    แปลงข้อความ 1 ข้อความจากไทยปกติ -> PUA
    ใช้วิธี Longest Match First เพื่อความถูกต้องของกลุ่มอักขระสระและวรรณยุกต์
    """
    if not text:
        return text

    result = []
    i = 0
    n = len(text)
    while i < n:
        matched = False
        for length in range(min(max_len, n - i), 0, -1):
            substr = text[i : i + length]
            if substr in mapping:
                result.append(mapping[substr])
                i += length
                matched = True
                break
        if not matched:
            result.append(text[i])
            i += 1
    return "".join(result)


def is_thai_text(text: str) -> bool:
    """ตรวจสอบว่าข้อความมีตัวอักษรไทยหรือไม่"""
    return any("\u0e00" <= c <= "\u0e7f" for c in text)


def pick_thai_columns(header: list, sample_rows: list = None) -> list:
    """หาคอลัมน์ที่น่าจะเป็นภาษาไทยจากชื่อหัวตารางหรือเนื้อหาตัวอย่าง"""
    cols = []
    for idx, name in enumerate(header):
        name_lower = str(name).lower()
        if "th" in name_lower or "thai" in name_lower:
            cols.append(idx)
        elif sample_rows:
            for row in sample_rows:
                if idx < len(row) and is_thai_text(str(row[idx])):
                    cols.append(idx)
                    break
    return sorted(list(set(cols)))


def read_csv_preview(path: str, max_rows: int = 50):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if header is None:
            return [], []
        sample_rows = []
        for _ in range(max_rows):
            try:
                row = next(reader)
                sample_rows.append(row)
            except StopIteration:
                break
        return header, sample_rows


def parse_csv_preserving_quotes(text: str):
    """
    อ่าน CSV โดยจำสถานะว่าแต่ละช่องเดิมมีเครื่องหมายคำพูด (quotes) หรือไม่
    คืนค่าเป็น list ของ row โดยแต่ละ row คือ list ของ [value, was_quoted]
    """
    rows = []
    current_row = []
    current_field = []
    in_quotes = False
    was_quoted = False
    i = 0
    n = len(text)

    while i < n:
        c = text[i]
        if not in_quotes:
            if c == '"':
                in_quotes = True
                was_quoted = True
                i += 1
            elif c == ',':
                current_row.append([''.join(current_field), was_quoted])
                current_field = []
                was_quoted = False
                i += 1
            elif c == '\r':
                if i + 1 < n and text[i + 1] == '\n':
                    i += 1
                current_row.append([''.join(current_field), was_quoted])
                rows.append(current_row)
                current_row = []
                current_field = []
                was_quoted = False
                i += 1
            elif c == '\n':
                current_row.append([''.join(current_field), was_quoted])
                rows.append(current_row)
                current_row = []
                current_field = []
                was_quoted = False
                i += 1
            else:
                current_field.append(c)
                i += 1
        else:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    current_field.append('"')
                    i += 2
                else:
                    in_quotes = False
                    i += 1
            else:
                current_field.append(c)
                i += 1

    if current_field or current_row or was_quoted:
        current_row.append([''.join(current_field), was_quoted])
        rows.append(current_row)

    return rows


def format_csv_cell(val: str, was_quoted: bool) -> str:
    """
    เขียนค่าเซลล์กลับเป็น CSV:
    - ถ้าเดิมมีเครื่องหมายคำพูด หรือข้อความใหม่มีคอมม่า/ขึ้นบรรทัดใหม่/เครื่องหมายคำพูด ให้ครอบด้วย " "
    - ถ้าเดิมไม่มีเครื่องหมายคำพูด และไม่มีตัวอักษรพิเศษ ก็คงไว้แบบไม่มีเครื่องหมายคำพูดเหมือนเดิม
    """
    needs_quote = was_quoted or (',' in val) or ('\n' in val) or ('\r' in val) or ('"' in val)
    if needs_quote:
        escaped = val.replace('"', '""')
        return f'"{escaped}"'
    return val


def format_csv_row(row_cells) -> str:
    return ','.join(format_csv_cell(cell[0], cell[1]) for cell in row_cells)


def process_csv(input_path, mapping_path, output_path, selected_columns, log_cb, progress_cb):
    t_start = time.time()
    log_cb(f"กำลังโหลด Mapping จาก: {mapping_path}")
    mapping = load_mapping(mapping_path)
    max_len = max(len(k) for k in mapping)
    log_cb(f"โหลด Mapping สำเร็จ ({len(mapping):,} รายการ, ความยาวสูงสุด {max_len} ตัวอักษร)")

    log_cb(f"กำลังอ่านไฟล์ CSV: {input_path}")
    with open(input_path, "r", encoding="utf-8-sig", errors="ignore") as f_in:
        content = f_in.read()

    newline_char = "\r\n" if "\r\n" in content else "\n"
    parsed_rows = parse_csv_preserving_quotes(content)

    if not parsed_rows:
        raise ValueError("ไฟล์ CSV ว่างเปล่า")

    header_cells = parsed_rows[0]
    header = [cell[0] for cell in header_cells]
    data_rows = parsed_rows[1:]

    if selected_columns:
        target_cols = [header.index(c) for c in selected_columns if c in header]
    else:
        sample_values = [[cell[0] for cell in r] for r in data_rows[:50]]
        target_cols = pick_thai_columns(header, sample_values)

    if not target_cols:
        raise ValueError("ไม่พบคอลัมน์ภาษาไทย กรุณาเลือกคอลัมน์ในหน้าโปรแกรม")

    log_cb(f"คอลัมน์ที่จะแปลง: {[header[i] for i in target_cols]}")
    log_cb(f"จำนวนแถวข้อมูล: {len(data_rows):,} แถว")

    total = len(data_rows)
    for n, row in enumerate(data_rows, start=1):
        for idx in target_cols:
            if idx < len(row) and row[idx][0]:
                row[idx][0] = convert_text_to_pua(row[idx][0], mapping, max_len)
        if n % 200 == 0 or n == total:
            pct = (n * 100) / total if total > 0 else 100
            progress_cb(pct)
            if n % 1000 == 0 or n == total:
                log_cb(f"แปลงแล้ว {n:,}/{total:,} แถว ({pct:.1f}%)")

    out_dir = os.path.dirname(output_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8-sig", newline="") as f_out:
        f_out.write(format_csv_row(header_cells) + newline_char)
        for r in data_rows:
            f_out.write(format_csv_row(r) + newline_char)

    elapsed = time.time() - t_start
    log_cb(f"เสร็จสิ้นใน {elapsed:.2f} วินาที! บันทึกไฟล์ที่: {output_path}")


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class PuaConverterApp:
    def __init__(self, root):
        self.root = root
        root.title("แปลง CSV ภาษาไทย เป็น PUA (Garuda / Unity)")
        root.geometry("680x600")
        root.minsize(620, 520)

        self.csv_path = tk.StringVar()
        self.mapping_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.header_columns = []
        self.column_vars = {}  # name -> BooleanVar

        # ตรวจหา Mapping.json เริ่มต้น
        default_map = find_default_mapping()
        if default_map:
            self.mapping_path.set(default_map)

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 4}

        # --- CSV input ---
        frm1 = ttk.LabelFrame(self.root, text="1. เลือกไฟล์ CSV ต้นฉบับ (ภาษาไทย)")
        frm1.pack(fill="x", **pad)
        ttk.Entry(frm1, textvariable=self.csv_path).pack(
            side="left", padx=8, pady=8, fill="x", expand=True
        )
        ttk.Button(frm1, text="เลือกไฟล์...", command=self.browse_csv).pack(
            side="left", padx=8, pady=8
        )

        # --- Mapping input ---
        frm2 = ttk.LabelFrame(self.root, text="2. เลือกไฟล์ Mapping.json")
        frm2.pack(fill="x", **pad)
        ttk.Entry(frm2, textvariable=self.mapping_path).pack(
            side="left", padx=8, pady=8, fill="x", expand=True
        )
        ttk.Button(frm2, text="เลือกไฟล์...", command=self.browse_mapping).pack(
            side="left", padx=8, pady=8
        )

        # --- Column selection ---
        frm3 = ttk.LabelFrame(
            self.root, text="3. เลือกคอลัมน์ที่ต้องการแปลง (เลือกคอลัมน์ภาษาไทย)"
        )
        frm3.pack(fill="both", **pad, expand=True)

        # Header controls for columns (Select All / Clear All)
        btn_bar = ttk.Frame(frm3)
        btn_bar.pack(fill="x", padx=8, pady=(4, 2))
        ttk.Button(btn_bar, text="✓ เลือกทั้งหมด", width=14, command=self.select_all_cols).pack(side="left", padx=2)
        ttk.Button(btn_bar, text="✗ ยกเลิกทั้งหมด", width=14, command=self.clear_all_cols).pack(side="left", padx=2)

        # Scrollable container for checkboxes
        canvas_container = ttk.Frame(frm3)
        canvas_container.pack(fill="both", expand=True, padx=8, pady=4)

        self.canvas = tk.Canvas(canvas_container, highlightthickness=0, height=110)
        self.scrollbar = ttk.Scrollbar(canvas_container, orient="vertical", command=self.canvas.yview)
        self.columns_frame = ttk.Frame(self.canvas)

        self.columns_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas_window = self.canvas.create_window((0, 0), window=self.columns_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.columns_hint = ttk.Label(
            self.columns_frame, text="(เลือกไฟล์ CSV เพื่อแสดงรายชื่อคอลัมน์)", foreground="gray"
        )
        self.columns_hint.pack(anchor="w", padx=4, pady=4)

        # --- Output ---
        frm4 = ttk.LabelFrame(self.root, text="4. ตำแหน่งบันทึกไฟล์ผลลัพธ์ (_PUA.csv)")
        frm4.pack(fill="x", **pad)
        ttk.Entry(frm4, textvariable=self.output_path).pack(
            side="left", padx=8, pady=8, fill="x", expand=True
        )
        ttk.Button(frm4, text="เลือกตำแหน่ง...", command=self.browse_output).pack(
            side="left", padx=8, pady=8
        )

        # --- Progress Bar & Action ---
        action_frm = ttk.Frame(self.root)
        action_frm.pack(fill="x", padx=10, pady=6)

        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(action_frm, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.run_btn = ttk.Button(action_frm, text="▶ เริ่มแปลงไฟล์", command=self.start_conversion)
        self.run_btn.pack(side="right")

        # --- Log box ---
        frm5 = ttk.LabelFrame(self.root, text="สถานะการทำงาน")
        frm5.pack(fill="both", expand=True, **pad)
        self.log_text = tk.Text(frm5, height=6, state="disabled", wrap="word")
        self.log_text.pack(fill="both", expand=True, padx=8, pady=6)

    def select_all_cols(self):
        for var in self.column_vars.values():
            var.set(True)

    def clear_all_cols(self):
        for var in self.column_vars.values():
            var.set(False)

    def browse_csv(self):
        path = filedialog.askopenfilename(
            title="เลือกไฟล์ CSV", filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if not path:
            return
        self.csv_path.set(path)
        base, ext = os.path.splitext(path)
        self.output_path.set(f"{base}_PUA{ext}")

        # ถ้ายังไม่มี mapping ให้ลองหาข้างๆ CSV
        if not self.mapping_path.get() or not os.path.isfile(self.mapping_path.get()):
            found = find_default_mapping(path)
            if found:
                self.mapping_path.set(found)

        self.load_columns(path)

    def browse_mapping(self):
        path = filedialog.askopenfilename(
            title="เลือกไฟล์ Mapping.json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if path:
            self.mapping_path.set(path)

    def browse_output(self):
        path = filedialog.asksaveasfilename(
            title="บันทึกไฟล์ผลลัพธ์เป็น",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if path:
            self.output_path.set(path)

    def load_columns(self, csv_path):
        for widget in self.columns_frame.winfo_children():
            widget.destroy()
        self.column_vars = {}
        try:
            header, sample_rows = read_csv_preview(csv_path)
            if not header:
                ttk.Label(self.columns_frame, text="ไฟล์ CSV ไม่มีข้อมูล").pack(anchor="w")
                return
        except Exception as e:
            ttk.Label(self.columns_frame, text=f"อ่านหัวตารางไม่ได้: {e}").pack(anchor="w")
            return

        self.header_columns = header
        guessed = set(pick_thai_columns(header, sample_rows))

        for idx, name in enumerate(header):
            is_checked = (idx in guessed)
            var = tk.BooleanVar(value=is_checked)
            label_text = f"[{idx+1}] {name}" + ("  (ภาษาไทย)" if is_checked else "")
            chk = ttk.Checkbutton(self.columns_frame, text=label_text, variable=var)
            chk.pack(anchor="w", padx=4, pady=2)
            self.column_vars[name] = var

        self.columns_frame.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def log(self, message):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def set_progress(self, pct):
        self.progress_var.set(pct)

    def start_conversion(self):
        csv_path = self.csv_path.get().strip()
        mapping_path = self.mapping_path.get().strip()
        output_path = self.output_path.get().strip()

        if not csv_path or not os.path.isfile(csv_path):
            messagebox.showerror("ผิดพลาด", "กรุณาเลือกไฟล์ CSV ต้นฉบับให้ถูกต้อง")
            return
        if not mapping_path or not os.path.isfile(mapping_path):
            messagebox.showerror("ผิดพลาด", "กรุณาเลือกไฟล์ Mapping.json ให้ถูกต้อง")
            return
        if not output_path:
            messagebox.showerror("ผิดพลาด", "กรุณาระบุตำแหน่งไฟล์ผลลัพธ์")
            return

        selected_columns = [
            name for name, var in self.column_vars.items() if var.get()
        ]

        self.run_btn.configure(state="disabled")
        self.progress_var.set(0)
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

        def worker():
            try:
                process_csv(
                    csv_path,
                    mapping_path,
                    output_path,
                    selected_columns,
                    lambda msg: self.root.after(0, lambda: self.log(msg)),
                    lambda pct: self.root.after(0, lambda: self.set_progress(pct)),
                )
                self.root.after(
                    0,
                    lambda: messagebox.showinfo(
                        "สำเร็จ", f"แปลงไฟล์เสร็จสมบูรณ์แล้ว!\n\nบันทึกที่:\n{output_path}"
                    ),
                )
            except Exception as e:
                tb = traceback.format_exc()
                self.root.after(0, lambda: self.log(f"เกิดข้อผิดพลาด: {e}"))
                self.root.after(
                    0, lambda: messagebox.showerror("ผิดพลาด", f"{e}\n\n{tb}")
                )
            finally:
                self.root.after(0, lambda: self.run_btn.configure(state="normal"))

        threading.Thread(target=worker, daemon=True).start()


def main():
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass
    app = PuaConverterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
