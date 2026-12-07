(function (global) {
  "use strict";

  const CRC32_TABLE = (() => {
    const table = new Uint32Array(256);
    for (let i = 0; i < 256; i++) {
      let c = i;
      for (let k = 0; k < 8; k++) {
        c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
      }
      table[i] = c >>> 0;
    }
    return table;
  })();

  function crc32(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) {
      crc = CRC32_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
    }
    return (crc ^ 0xffffffff) >>> 0;
  }

  function readUint32LE(bytes, offset) {
    return (
      (bytes[offset]) |
      (bytes[offset + 1] << 8) |
      (bytes[offset + 2] << 16) |
      (bytes[offset + 3] << 24)
    ) >>> 0;
  }

  function formatHex32(val) {
    return (val >>> 0).toString(16).toUpperCase().padStart(8, "0");
  }

  async function sha256Hex(bytes) {
    const hashBuffer = await crypto.subtle.digest("SHA-256", bytes);
    const hashArray = new Uint8Array(hashBuffer);
    let hex = "";
    for (let i = 0; i < hashArray.length; i++) {
      hex += hashArray[i].toString(16).padStart(2, "0");
    }
    return hex.toUpperCase();
  }

  function applyBps(sourceBytes, patchBytes) {
    if (patchBytes.length < 19) {
      throw new Error("ไฟล์แพตช์ .bps ไม่สมบูรณ์ (ขนาดเล็กเกินไป)");
    }
    if (
      patchBytes[0] !== 0x42 || // B
      patchBytes[1] !== 0x50 || // P
      patchBytes[2] !== 0x53 || // S
      patchBytes[3] !== 0x31    // 1
    ) {
      throw new Error("ไฟล์แพตช์ไม่ใช่รูปแบบ BPS1 ที่ถูกต้อง");
    }

    const expectedPatchCrc = readUint32LE(patchBytes, patchBytes.length - 4);
    const actualPatchCrc = crc32(patchBytes.subarray(0, patchBytes.length - 4));
    if (actualPatchCrc !== expectedPatchCrc) {
      throw new Error("ไฟล์แพตช์เสียหาย (Patch CRC32 mismatch)");
    }

    const expectedSourceCrc = readUint32LE(patchBytes, patchBytes.length - 12);
    const expectedTargetCrc = readUint32LE(patchBytes, patchBytes.length - 8);
    const actualSourceCrc = crc32(sourceBytes);
    if (actualSourceCrc !== expectedSourceCrc) {
      throw new Error(
        `ไฟล์ต้นฉบับไม่ตรงรุ่น (CRC32: ${formatHex32(actualSourceCrc)} != ${formatHex32(expectedSourceCrc)})`
      );
    }

    let pos = 4;
    const endPos = patchBytes.length - 12;

    function readVli() {
      let data = 0;
      let shift = 1;
      while (true) {
        if (pos >= endPos) {
          throw new Error("ข้อมูลในไฟล์ .bps เสียหาย (Unexpected EOF)");
        }
        const x = patchBytes[pos++];
        data += (x & 0x7f) * shift;
        if (x & 0x80) {
          return data;
        }
        shift *= 128;
        data += shift;
      }
    }

    const sourceSize = readVli();
    const targetSize = readVli();
    const metadataSize = readVli();
    pos += metadataSize;

    if (sourceBytes.length !== sourceSize) {
      throw new Error(
        `ขนาดไฟล์ต้นฉบับไม่ตรง (${sourceBytes.length} != ${sourceSize} bytes)`
      );
    }

    const target = new Uint8Array(targetSize);
    let outOffset = 0;
    let sourceRelOffset = 0;
    let targetRelOffset = 0;

    while (pos < endPos) {
      const cmd = readVli();
      const mode = cmd & 3;
      const length = Math.floor(cmd / 4) + 1;

      if (mode === 0) {
        // SourceRead
        target.set(sourceBytes.subarray(outOffset, outOffset + length), outOffset);
        outOffset += length;
      } else if (mode === 1) {
        // TargetRead
        target.set(patchBytes.subarray(pos, pos + length), outOffset);
        pos += length;
        outOffset += length;
      } else if (mode === 2) {
        // SourceCopy
        const d = readVli();
        sourceRelOffset += (d & 1) ? -Math.floor(d / 2) : Math.floor(d / 2);
        target.set(
          sourceBytes.subarray(sourceRelOffset, sourceRelOffset + length),
          outOffset
        );
        sourceRelOffset += length;
        outOffset += length;
      } else if (mode === 3) {
        // TargetCopy
        const d = readVli();
        targetRelOffset += (d & 1) ? -Math.floor(d / 2) : Math.floor(d / 2);
        for (let i = 0; i < length; i++) {
          target[outOffset++] = target[targetRelOffset++];
        }
      }
    }

    if (outOffset !== targetSize) {
      throw new Error(`ขนาดไฟล์หลังแพตช์ไม่ตรง (${outOffset} != ${targetSize})`);
    }

    const actualTargetCrc = crc32(target);
    if (actualTargetCrc !== expectedTargetCrc) {
      throw new Error(
        `ไฟล์ผลลัพธ์ตรวจสอบ CRC32 ไม่ผ่าน (${formatHex32(actualTargetCrc)} != ${formatHex32(expectedTargetCrc)})`
      );
    }

    return target;
  }

  const api = { crc32, formatHex32, sha256Hex, applyBps };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    global.BpsPatcher = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
