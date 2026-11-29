#!/usr/bin/env python3
"""
patch_exe_kerning.py
Add a read-only/executable `.thai` PE section to `yomawari-steam.exe` containing
proportional Thai & PUA advance-width tables for both `font` (Lora-Medium, 56x56)
and `tegaki` (iannnnn-DUCK-Regular, 64x64), and hook the 4 width-lookup sites.
Reads original EXE from `bak25691129_200300` and writes to `mod_data/yomawari-steam.exe`.
"""

import json
import os
import struct
import capstone

ORIG_EXE = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\bak25691129_200300\yomawari-steam.exe"
WIDTHS_JSON = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\mod_data\thai_widths.json"
OUT_EXE = r"C:\Users\Administrator\Downloads\Compressed\Yomawari Night Alone\mod_data\yomawari-steam.exe"

THAI_RVA = 0x9F4000
THAI_RAW = 0x143800
THAI_SIZE = 0x4000
IMAGE_BASE = 0x00400000
THAI_VA = IMAGE_BASE + THAI_RVA  # 0x00DF4000

FN_WIDTH_OFF = 0x0000
FN_UTF8_OFF = 0x0100
TBL_MAIN_BASE_OFF = 0x0200
TBL_MAIN_PUA_OFF = 0x0300
TBL_TEGAKI_BASE_OFF = 0x1C00
TBL_TEGAKI_PUA_OFF = 0x1D00


class X86Asm:
    """Minimal deterministic 32-bit x86 encoder with label resolution."""

    def __init__(self, base_va: int):
        self.base_va = base_va
        self.buf = bytearray()
        self.labels = {}
        self.fixups = []  # (pos, target_label, kind)

    def here(self) -> int:
        return self.base_va + len(self.buf)

    def label(self, name: str):
        self.labels[name] = self.here()

    def emit(self, bs: bytes):
        self.buf += bs

    def jcc8(self, opcode: int, target: str):
        self.emit(bytes([opcode, 0]))
        self.fixups.append((len(self.buf) - 1, target, "rel8"))

    def jmp32(self, target: str):
        self.emit(b"\xE9\x00\x00\x00\x00")
        self.fixups.append((len(self.buf) - 4, target, "rel32"))

    def jcc32(self, op2: int, target: str):
        self.emit(bytes([0x0F, op2, 0, 0, 0, 0]))
        self.fixups.append((len(self.buf) - 4, target, "rel32"))

    def call32(self, target: str):
        self.emit(b"\xE8\x00\x00\x00\x00")
        self.fixups.append((len(self.buf) - 4, target, "rel32"))

    def finalize(self) -> bytes:
        for pos, target, kind in self.fixups:
            t_va = self.labels[target]
            if kind == "rel8":
                next_va = self.base_va + pos + 1
                diff = t_va - next_va
                assert -128 <= diff <= 127, f"rel8 overflow to {target}: {diff}"
                self.buf[pos] = diff & 0xFF
            else:
                next_va = self.base_va + pos + 4
                struct.pack_into("<i", self.buf, pos, t_va - next_va)
        return bytes(self.buf)


def build_thai_section(wdata: dict) -> bytes:
    sec = bytearray(THAI_SIZE)

    # 1. Populate uint8 lookup tables
    for prefix_base, prefix_pua, key in [
        (TBL_MAIN_BASE_OFF, TBL_MAIN_PUA_OFF, "font"),
        (TBL_TEGAKI_BASE_OFF, TBL_TEGAKI_PUA_OFF, "tegaki"),
    ]:
        tbl = wdata[key]
        for cp_str, w in tbl.items():
            cp = int(cp_str)
            val = max(1, min(255, int(w)))
            if 0x0E01 <= cp <= 0x0E5B:
                sec[prefix_base + (cp - 0x0E01)] = val
            elif 0xE000 <= cp <= 0xF8FF:
                sec[prefix_pua + (cp - 0xE000)] = val

    # 2. Assemble FN_WIDTH(uint32 cp, void* nmf_struct, void* font_obj) at +0x0000
    a1 = X86Asm(THAI_VA + FN_WIDTH_OFF)
    a1.emit(b"\x53\x51\x52\x56\x55")              # push ebx, ecx, edx, esi, ebp
    a1.emit(b"\xE8\x00\x00\x00\x00")              # call +0
    a1.emit(b"\x5D")                              # pop ebp  (runtime addr = THAI_BASE + 10)
    a1.emit(b"\x83\xED\x0A")                      # sub ebp, 10 -> ebp = runtime .thai base
    a1.emit(b"\x8B\x4C\x24\x18")                  # mov ecx, [esp+0x18] (cp)
    a1.emit(b"\x8B\x54\x24\x1C")                  # mov edx, [esp+0x1C] (nmf_struct)
    a1.emit(b"\x8B\x74\x24\x20")                  # mov esi, [esp+0x20] (font_obj)
    a1.emit(b"\x8B\x02")                          # mov eax, [edx]      (.nmf+0x20 header)
    a1.emit(b"\x0F\xB6\x58\x01")                  # movzx ebx, byte ptr [eax+1] (cw: 56 or 64)

    # ASCII check: 0x20..0x7A
    a1.emit(b"\x8D\x41\xE0")                      # lea eax, [ecx - 0x20]
    a1.emit(b"\x83\xF8\x5A")                      # cmp eax, 0x5A
    a1.jcc8(0x77, "not_ascii")                    # ja not_ascii
    a1.emit(b"\x80\xFB\x40")                      # cmp bl, 64
    a1.jcc8(0x74, "tegaki_ascii")                 # je tegaki_ascii
    a1.emit(b"\x8B\x84\x8E\x1C\x01\x00\x00")      # mov eax, [esi + ecx*4 + 0x11C]
    a1.jmp32("done")
    a1.label("tegaki_ascii")
    a1.emit(b"\x8B\x44\x8E\xB0")                  # mov eax, [esi + ecx*4 - 0x50]
    a1.jmp32("done")

    a1.label("not_ascii")
    a1.emit(b"\x80\xFB\x40")                      # cmp bl, 64
    a1.jcc8(0x75, "sel_ok")                       # jne sel_ok
    a1.emit(b"\x81\xC5\x00\x1A\x00\x00")          # add ebp, 0x1A00 (switch to tegaki tables)
    a1.label("sel_ok")

    # Thai Base: 0x0E01..0x0E5B
    a1.emit(b"\x8D\x81" + struct.pack("<i", -0x0E01))  # lea eax, [ecx - 0x0E01]
    a1.emit(b"\x83\xF8\x5A")                           # cmp eax, 0x5A
    a1.jcc8(0x77, "check_pua")                         # ja check_pua
    a1.emit(b"\x0F\xB6\x84\x05" + struct.pack("<I", TBL_MAIN_BASE_OFF))  # movzx eax, [ebp+eax+0x200]
    a1.emit(b"\x85\xC0")                               # test eax, eax
    a1.jcc32(0x85, "done")                             # jnz done
    a1.jcc8(0xEB, "fallback")                          # jmp fallback

    a1.label("check_pua")
    a1.emit(b"\x8D\x81" + struct.pack("<i", -0xE000))  # lea eax, [ecx - 0xE000]
    a1.emit(b"\x3D\xFF\x18\x00\x00")                   # cmp eax, 0x18FF
    a1.jcc8(0x77, "fallback")                          # ja fallback
    a1.emit(b"\x0F\xB6\x84\x05" + struct.pack("<I", TBL_MAIN_PUA_OFF))   # movzx eax, [ebp+eax+0x300]
    a1.emit(b"\x85\xC0")                               # test eax, eax
    a1.jcc32(0x85, "done")                             # jnz done

    a1.label("fallback")
    a1.emit(b"\x89\xD8")                               # mov eax, ebx
    a1.emit(b"\xD1\xE8")                               # shr eax, 1

    a1.label("done")
    a1.emit(b"\x5D\x5E\x5A\x59\x5B")                   # pop ebp, esi, edx, ecx, ebx
    a1.emit(b"\xC2\x0C\x00")                           # ret 12
    fn1_bytes = a1.finalize()
    assert len(fn1_bytes) <= FN_UTF8_OFF
    sec[FN_WIDTH_OFF : FN_WIDTH_OFF + len(fn1_bytes)] = fn1_bytes

    # 3. Assemble FN_UTF8(const char* ptr, void* nmf_struct, void* font_obj) at +0x0100
    a2 = X86Asm(THAI_VA + FN_UTF8_OFF)
    a2.labels["FN_WIDTH"] = THAI_VA + FN_WIDTH_OFF
    a2.emit(b"\x53\x56\x57\x55")                       # push ebx, esi, edi, ebp
    a2.emit(b"\x8B\x74\x24\x14")                       # mov esi, [esp+0x14] (utf8_ptr)
    a2.emit(b"\x0F\xB6\x3E")                           # movzx edi, byte ptr [esi] (b0)
    a2.emit(b"\x89\xF8")                               # mov eax, edi
    a2.emit(b"\x3C\x80")                               # cmp al, 0x80
    a2.jcc8(0x72, "utf8_done")                         # jb utf8_done
    a2.emit(b"\x3C\xE0")                               # cmp al, 0xE0
    a2.jcc8(0x73, "check_3b")                          # jae check_3b
    # 2-byte UTF-8
    a2.emit(b"\x83\xE0\x1F")                           # and eax, 0x1F
    a2.emit(b"\xC1\xE0\x06")                           # shl eax, 6
    a2.emit(b"\x0F\xB6\x56\x01")                       # movzx edx, byte ptr [esi+1]
    a2.emit(b"\x83\xE2\x3F")                           # and edx, 0x3F
    a2.emit(b"\x09\xD0")                               # or eax, edx
    a2.jcc8(0xEB, "utf8_done")

    a2.label("check_3b")
    a2.emit(b"\x3C\xF0")                               # cmp al, 0xF0
    a2.jcc8(0x73, "bad_4b")                            # jae bad_4b
    # 3-byte UTF-8
    a2.emit(b"\x83\xE0\x0F")                           # and eax, 0x0F
    a2.emit(b"\xC1\xE0\x0C")                           # shl eax, 12
    a2.emit(b"\x0F\xB6\x56\x01")                       # movzx edx, byte ptr [esi+1]
    a2.emit(b"\x83\xE2\x3F")                           # and edx, 0x3F
    a2.emit(b"\xC1\xE2\x06")                           # shl edx, 6
    a2.emit(b"\x09\xD0")                               # or eax, edx
    a2.emit(b"\x0F\xB6\x56\x02")                       # movzx edx, byte ptr [esi+2]
    a2.emit(b"\x83\xE2\x3F")                           # and edx, 0x3F
    a2.emit(b"\x09\xD0")                               # or eax, edx
    a2.jcc8(0xEB, "utf8_done")

    a2.label("bad_4b")
    a2.emit(b"\xB8\xFD\xFF\x00\x00")                   # mov eax, 0xFFFD

    a2.label("utf8_done")
    a2.emit(b"\xFF\x74\x24\x1C")                       # push dword ptr [esp+0x1C] (font_obj)
    a2.emit(b"\xFF\x74\x24\x1C")                       # push dword ptr [esp+0x1C] (nmf_struct)
    a2.emit(b"\x50")                                   # push eax (cp)
    a2.call32("FN_WIDTH")
    a2.emit(b"\x89\xC2")                               # mov edx, eax (width)
    a2.emit(b"\x89\xF9")                               # mov ecx, edi (raw b0 in cl)
    a2.emit(b"\x5D\x5F\x5E\x5B")                       # pop ebp, edi, esi, ebx
    a2.emit(b"\xC2\x0C\x00")                           # ret 12
    fn2_bytes = a2.finalize()
    assert len(fn2_bytes) <= TBL_MAIN_BASE_OFF - FN_UTF8_OFF
    sec[FN_UTF8_OFF : FN_UTF8_OFF + len(fn2_bytes)] = fn2_bytes

    return bytes(sec)


def patch_trampolines(pe: bytearray):
    def va_to_raw(va: int) -> int:
        return 0x400 + (va - 0x00401000)

    def write_hook(start_va: int, end_va: int, code: bytes):
        span = end_va - start_va
        assert len(code) <= span, f"Hook overflow at 0x{start_va:X}: {len(code)} > {span}"
        raw = va_to_raw(start_va)
        pe[raw : raw + span] = code + b"\x90" * (span - len(code))

    # Site 1: 0x0042D959 .. 0x0042D986 (Function A placement: ebx=cp, ecx=nmf, edx=font_obj)
    h1 = X86Asm(0x0042D959)
    h1.labels["FN_WIDTH"] = THAI_VA + FN_WIDTH_OFF
    h1.labels["CONT1"] = 0x0042D986
    h1.emit(b"\x52\x51\x53")        # push edx, ecx, ebx
    h1.call32("FN_WIDTH")
    h1.jmp32("CONT1")
    write_hook(0x0042D959, 0x0042D986, h1.finalize())

    # Site 2: 0x00431679 .. 0x004316A6 (Function B placement: ecx=cp, edx=nmf, ebx=font_obj)
    h2 = X86Asm(0x00431679)
    h2.labels["FN_WIDTH"] = THAI_VA + FN_WIDTH_OFF
    h2.labels["CONT2"] = 0x004316A6
    h2.emit(b"\x53\x52\x51")        # push ebx, edx, ecx
    h2.call32("FN_WIDTH")
    h2.jmp32("CONT2")
    write_hook(0x00431679, 0x004316A6, h2.finalize())

    # Site 3: 0x00431F40 .. 0x00431F72 (GetTextWidth: ebp+edi-0x204, [ebx+4]=nmf_struct, ebx=font_obj)
    h3 = X86Asm(0x00431F40)
    h3.labels["FN_UTF8"] = THAI_VA + FN_UTF8_OFF
    h3.labels["CONT3"] = 0x00431F72
    h3.emit(b"\x8D\x84\x3D\xFC\xFD\xFF\xFF")  # lea eax, [ebp + edi - 0x204]
    h3.emit(b"\x53")                          # push ebx (font_obj)
    h3.emit(b"\xFF\x73\x04")                  # push dword ptr [ebx + 4] (nmf_struct)
    h3.emit(b"\x50")                          # push eax (utf8_ptr)
    h3.call32("FN_UTF8")
    h3.jmp32("CONT3")
    write_hook(0x00431F40, 0x00431F72, h3.finalize())

    # Site 4: 0x004320AE .. 0x004320E3 (DrawString: ecx=cp, eax=nmf, edi=font_obj)
    h4 = X86Asm(0x004320AE)
    h4.labels["FN_WIDTH"] = THAI_VA + FN_WIDTH_OFF
    h4.labels["CONT4"] = 0x004320E3
    h4.emit(b"\x57\x50\x51")        # push edi, eax, ecx
    h4.call32("FN_WIDTH")
    h4.emit(b"\x89\xC2")            # mov edx, eax
    h4.jmp32("CONT4")
    write_hook(0x004320AE, 0x004320E3, h4.finalize())


def add_pe_section(pe: bytearray, sec_bytes: bytes):
    assert len(pe) == THAI_RAW, f"Unexpected EXE size {hex(len(pe))} != {hex(THAI_RAW)}"
    e_lfanew = struct.unpack_from("<I", pe, 0x3C)[0]
    num_sec = struct.unpack_from("<H", pe, e_lfanew + 6)[0]
    opt_sz = struct.unpack_from("<H", pe, e_lfanew + 20)[0]
    assert num_sec == 8

    # Increment NumberOfSections and SizeOfImage
    struct.pack_into("<H", pe, e_lfanew + 6, num_sec + 1)
    struct.pack_into("<I", pe, e_lfanew + 24 + 0x38, THAI_RVA + THAI_SIZE)

    sec_hdr_off = e_lfanew + 24 + opt_sz + num_sec * 40
    # Ensure 40 bytes in header are all zero before writing new section header
    assert pe[sec_hdr_off : sec_hdr_off + 40] == b"\x00" * 40
    sec_hdr = struct.pack(
        "<8sIIIIIIHHI",
        b".thai\x00\x00\x00",
        THAI_SIZE,       # VirtualSize
        THAI_RVA,        # VirtualAddress
        THAI_SIZE,       # SizeOfRawData
        THAI_RAW,        # PointerToRawData
        0, 0, 0, 0,
        0x60000020,      # CNT_CODE | MEM_EXECUTE | MEM_READ
    )
    pe[sec_hdr_off : sec_hdr_off + 40] = sec_hdr
    pe += sec_bytes


def verify_disasm(pe: bytes):
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    print("=== Disasm verification ===")
    for lbl, va, sz, raw_base in [
        ("Site1", 0x0042D959, 0x20, 0x400 + (0x0042D959 - 0x401000)),
        ("Site2", 0x00431679, 0x20, 0x400 + (0x00431679 - 0x401000)),
        ("Site3", 0x00431F40, 0x24, 0x400 + (0x00431F40 - 0x401000)),
        ("Site4", 0x004320AE, 0x18, 0x400 + (0x004320AE - 0x401000)),
        (".thai FN_WIDTH", THAI_VA + FN_WIDTH_OFF, 0x90, THAI_RAW + FN_WIDTH_OFF),
        (".thai FN_UTF8", THAI_VA + FN_UTF8_OFF, 0x70, THAI_RAW + FN_UTF8_OFF),
    ]:
        print(f"--- {lbl} ---")
        for ins in md.disasm(pe[raw_base : raw_base + sz], va):
            print(f"  0x{ins.address:08X}: {ins.mnemonic:8s} {ins.op_str}")


def main():
    wdata = json.load(open(WIDTHS_JSON, encoding="utf-8"))
    pe = bytearray(open(ORIG_EXE, "rb").read())
    sec_bytes = build_thai_section(wdata)
    add_pe_section(pe, sec_bytes)
    patch_trampolines(pe)
    os.makedirs(os.path.dirname(OUT_EXE), exist_ok=True)
    with open(OUT_EXE, "wb") as f:
        f.write(pe)
    print(f"Patched EXE saved: {OUT_EXE} ({len(pe):,} bytes)")
    verify_disasm(bytes(pe))


if __name__ == "__main__":
    main()
