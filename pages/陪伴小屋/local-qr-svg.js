/* Zero-dependency local ISO/IEC 18004 QR Code (Versions 1-15, EC Level M) SVG renderer. */
"use strict";
window.CompanionLocalQr = (() => {
  /* GF(256) with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D). */
  const EXP = new Uint8Array(512);
  const LOG = new Uint8Array(256);
  (() => {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      EXP[i] = x;
      LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
  })();

  const gfMul = (a, b) => (a === 0 || b === 0 ? 0 : EXP[LOG[a] + LOG[b]]);

  function rsGenerator(degree) {
    let poly = [1];
    for (let i = 0; i < degree; i++) {
      const next = new Array(poly.length + 1).fill(0);
      const factor = EXP[i];
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsRemainder(data, ecCount) {
    const gen = rsGenerator(ecCount);
    const rem = new Uint8Array(ecCount);
    for (let i = 0; i < data.length; i++) {
      const factor = data[i] ^ rem[0];
      for (let j = 0; j < ecCount - 1; j++) rem[j] = rem[j + 1];
      rem[ecCount - 1] = 0;
      if (factor !== 0) {
        for (let j = 0; j < ecCount; j++) rem[j] ^= gfMul(gen[j + 1], factor);
      }
    }
    return rem;
  }

  /* ISO/IEC 18004 Table 9 — EC Level M (Versions 1..15, up to 412 UTF-8 bytes).
     [version, totalCW, ecPerBlock, g1Blocks, g1DataCW, g2Blocks, g2DataCW, alignCenters] */
  const VERSIONS_M = [
    null,
    [1,  26,  10, 1, 16, 0, 0,  []],
    [2,  44,  16, 1, 28, 0, 0,  [6, 18]],
    [3,  70,  26, 1, 44, 0, 0,  [6, 22]],
    [4,  100, 18, 2, 32, 0, 0,  [6, 26]],
    [5,  134, 24, 2, 43, 0, 0,  [6, 30]],
    [6,  172, 16, 4, 27, 0, 0,  [6, 34]],
    [7,  196, 18, 4, 31, 0, 0,  [6, 22, 38]],
    [8,  242, 22, 2, 38, 2, 39, [6, 24, 42]],
    [9,  292, 22, 3, 36, 2, 37, [6, 26, 46]],
    [10, 346, 26, 4, 43, 1, 44, [6, 28, 50]],
    [11, 404, 30, 1, 50, 4, 51, [6, 30, 54]],
    [12, 466, 22, 6, 36, 2, 37, [6, 32, 58]],
    [13, 532, 22, 8, 37, 1, 38, [6, 34, 62]],
    [14, 581, 24, 4, 40, 5, 41, [6, 26, 46, 66]],
    [15, 655, 24, 5, 41, 5, 42, [6, 26, 48, 70]],
  ];

  function toUtf8Bytes(text) {
    const str = String(text ?? "");
    if (typeof TextEncoder === "function") return new TextEncoder().encode(str);
    const out = [];
    for (let i = 0; i < str.length; i++) {
      let c = str.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < str.length) {
        const next = str.charCodeAt(++i);
        c = 0x10000 + ((c - 0xd800) << 10) + (next - 0xdc00);
      }
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 0x3f));
      else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
      else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 0x3f), 0x80 | ((c >> 6) & 0x3f), 0x80 | (c & 0x3f));
    }
    return new Uint8Array(out);
  }

  function selectVersion(byteLen) {
    for (let v = 1; v < VERSIONS_M.length; v++) {
      const spec = VERSIONS_M[v];
      const dataCW = spec[3] * spec[4] + spec[5] * spec[6];
      const countBits = v <= 9 ? 8 : 16;
      const maxBytes = Math.floor((dataCW * 8 - 4 - countBits) / 8);
      if (byteLen <= maxBytes) return spec;
    }
    throw new RangeError("QR payload exceeds maximum local encoder capacity (412 bytes)");
  }

  function buildCodewords(bytes, spec) {
    const [version, , ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data] = spec;
    const totalDataCW = g1Blocks * g1Data + g2Blocks * g2Data;
    const countBits = version <= 9 ? 8 : 16;
    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
    };
    pushBits(0b0100, 4); // Byte mode indicator
    pushBits(bytes.length, countBits);
    for (let i = 0; i < bytes.length; i++) pushBits(bytes[i], 8);
    const maxBits = totalDataCW * 8;
    const term = Math.min(4, maxBits - bits.length);
    for (let i = 0; i < term; i++) bits.push(0);
    while (bits.length % 8 !== 0) bits.push(0);
    const data = new Uint8Array(totalDataCW);
    let idx = 0;
    for (let i = 0; i < bits.length; i += 8) {
      let b = 0;
      for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
      data[idx++] = b;
    }
    const padBytes = [0xec, 0x11];
    for (let p = 0; idx < totalDataCW; p++) data[idx++] = padBytes[p & 1];

    const dataBlocks = [];
    const ecBlocks = [];
    let offset = 0;
    for (let b = 0; b < g1Blocks; b++) {
      const slice = data.subarray(offset, offset + g1Data);
      offset += g1Data;
      dataBlocks.push(slice);
      ecBlocks.push(rsRemainder(slice, ecPerBlock));
    }
    for (let b = 0; b < g2Blocks; b++) {
      const slice = data.subarray(offset, offset + g2Data);
      offset += g2Data;
      dataBlocks.push(slice);
      ecBlocks.push(rsRemainder(slice, ecPerBlock));
    }
    const out = [];
    const maxDataLen = Math.max(g1Data, g2Data);
    for (let i = 0; i < maxDataLen; i++) {
      for (const blk of dataBlocks) if (i < blk.length) out.push(blk[i]);
    }
    for (let i = 0; i < ecPerBlock; i++) {
      for (const blk of ecBlocks) out.push(blk[i]);
    }
    return new Uint8Array(out);
  }

  function formatBitsM(mask) {
    const data = (0b00 << 3) | (mask & 7); // EC Level M = 00
    let rem = data << 10;
    for (let i = 14; i >= 10; i--) {
      if (rem & (1 << i)) rem ^= 0x537 << (i - 10);
    }
    return ((data << 10) | rem) ^ 0x5412;
  }

  function versionBits(version) {
    let rem = version << 12;
    for (let i = 17; i >= 12; i--) {
      if (rem & (1 << i)) rem ^= 0x1f25 << (i - 12);
    }
    return (version << 12) | rem;
  }

  function placeFunctions(size, version, centers) {
    const grid = Array.from({ length: size }, () => new Uint8Array(size));
    const reserved = Array.from({ length: size }, () => new Uint8Array(size));
    const set = (r, c, dark) => {
      if (r >= 0 && r < size && c >= 0 && c < size) {
        grid[r][c] = dark ? 1 : 0;
        reserved[r][c] = 1;
      }
    };
    const drawFinder = (top, left) => {
      for (let dr = -1; dr <= 7; dr++) {
        for (let dc = -1; dc <= 7; dc++) {
          const inBox = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
          const dark = inBox && (
            dr === 0 || dr === 6 || dc === 0 || dc === 6 ||
            (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4)
          );
          set(top + dr, left + dc, dark);
        }
      }
    };
    drawFinder(0, 0);
    drawFinder(0, size - 7);
    drawFinder(size - 7, 0);

    for (let i = 8; i < size - 8; i++) {
      set(6, i, (i & 1) === 0);
      set(i, 6, (i & 1) === 0);
    }

    const lastCenter = centers.length - 1;
    for (let i = 0; i < centers.length; i++) {
      for (let j = 0; j < centers.length; j++) {
        // Only skip the 3 corners occupied by Finder Patterns; timing-strip overlaps are valid!
        if ((i === 0 && j === 0) || (i === 0 && j === lastCenter) || (i === lastCenter && j === 0)) continue;
        const cr = centers[i], cc = centers[j];
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const dist = Math.max(Math.abs(dr), Math.abs(dc));
            set(cr + dr, cc + dc, dist !== 1);
          }
        }
      }
    }

    // Reserve format information strips + mandatory dark module.
    for (let i = 0; i <= 8; i++) {
      if (i !== 6) {
        reserved[8][i] = 1;
        reserved[i][8] = 1;
      }
    }
    for (let i = 0; i < 8; i++) reserved[8][size - 1 - i] = 1;
    for (let i = 0; i < 7; i++) reserved[size - 1 - i][8] = 1;
    set(size - 8, 8, true);

    // Version information blocks for Version >= 7.
    if (version >= 7) {
      const vbits = versionBits(version);
      for (let i = 0; i < 18; i++) {
        const bit = (vbits >>> i) & 1;
        const a = Math.floor(i / 3), b = size - 11 + (i % 3);
        set(a, b, bit === 1);
        set(b, a, bit === 1);
      }
    }
    return { grid, reserved };
  }

  function placeData(grid, reserved, codewords) {
    const size = grid.length;
    let bitIndex = 0;
    const totalBits = codewords.length * 8;
    let upward = true;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let step = 0; step < size; step++) {
        const row = upward ? size - 1 - step : step;
        for (let dx = 0; dx < 2; dx++) {
          const col = right - dx;
          if (reserved[row][col]) continue;
          let dark = 0;
          if (bitIndex < totalBits) {
            dark = (codewords[bitIndex >>> 3] >>> (7 - (bitIndex & 7))) & 1;
            bitIndex++;
          }
          grid[row][col] = dark;
        }
      }
      upward = !upward;
    }
  }

  const MASKS = [
    (r, c) => ((r + c) & 1) === 0,
    (r, _c) => (r & 1) === 0,
    (_r, c) => c % 3 === 0,
    (r, c) => (r + c) % 3 === 0,
    (r, c) => ((Math.floor(r / 2) + Math.floor(c / 3)) & 1) === 0,
    (r, c) => ((r * c) & 1) + ((r * c) % 3) === 0,
    (r, c) => ((((r * c) & 1) + ((r * c) % 3)) & 1) === 0,
    (r, c) => ((((r + c) & 1) + ((r * c) % 3)) & 1) === 0,
  ];

  function applyFormat(matrix, mask) {
    const size = matrix.length;
    const fbits = formatBitsM(mask);
    const bit = i => (fbits >>> i) & 1;
    // Around top-left finder
    for (let i = 0; i <= 5; i++) matrix[8][i] = bit(14 - i);
    matrix[8][7] = bit(8);
    matrix[8][8] = bit(7);
    matrix[7][8] = bit(6);
    for (let i = 0; i <= 5; i++) matrix[5 - i][8] = bit(5 - i);
    // Bottom-left & top-right strips
    for (let i = 0; i < 7; i++) matrix[size - 1 - i][8] = bit(14 - i);
    for (let i = 0; i < 8; i++) matrix[8][size - 8 + i] = bit(7 - i);
  }

  function penaltyScore(m) {
    const n = m.length;
    let score = 0;
    // N1: adjacent same-color runs >= 5
    for (let r = 0; r < n; r++) {
      let runRow = 1, runCol = 1;
      for (let c = 1; c < n; c++) {
        if (m[r][c] === m[r][c - 1]) runRow++;
        else { if (runRow >= 5) score += 3 + (runRow - 5); runRow = 1; }
        if (m[c][r] === m[c - 1][r]) runCol++;
        else { if (runCol >= 5) score += 3 + (runCol - 5); runCol = 1; }
      }
      if (runRow >= 5) score += 3 + (runRow - 5);
      if (runCol >= 5) score += 3 + (runCol - 5);
    }
    // N2: 2x2 blocks
    for (let r = 0; r < n - 1; r++) {
      for (let c = 0; c < n - 1; c++) {
        const v = m[r][c];
        if (v === m[r][c + 1] && v === m[r + 1][c] && v === m[r + 1][c + 1]) score += 3;
      }
    }
    // N3: 1:1:3:1:1 finder-like patterns with 4-module light quiet band
    const patA = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0];
    const patB = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1];
    for (let r = 0; r < n; r++) {
      for (let c = 0; c <= n - 11; c++) {
        let ra = true, rb = true, ca = true, cb = true;
        for (let k = 0; k < 11; k++) {
          if (m[r][c + k] !== patA[k]) ra = false;
          if (m[r][c + k] !== patB[k]) rb = false;
          if (m[c + k][r] !== patA[k]) ca = false;
          if (m[c + k][r] !== patB[k]) cb = false;
        }
        if (ra || rb) score += 40;
        if (ca || cb) score += 40;
      }
    }
    // N4: dark/light balance
    let dark = 0;
    for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) dark += m[r][c];
    const pct = (dark * 100) / (n * n);
    score += Math.floor(Math.abs(pct - 50) / 5) * 10;
    return score;
  }

  function encodeMatrix(text) {
    const bytes = toUtf8Bytes(text);
    const spec = selectVersion(bytes.length);
    const version = spec[0];
    const size = 17 + version * 4;
    const codewords = buildCodewords(bytes, spec);
    const { grid, reserved } = placeFunctions(size, version, spec[7]);
    placeData(grid, reserved, codewords);

    let bestMatrix = null;
    let bestMask = 0;
    let bestPenalty = Infinity;
    for (let mask = 0; mask < 8; mask++) {
      const fn = MASKS[mask];
      const candidate = grid.map((row, r) => {
        const copy = new Uint8Array(row);
        for (let c = 0; c < size; c++) {
          if (!reserved[r][c] && fn(r, c)) copy[c] ^= 1;
        }
        return copy;
      });
      applyFormat(candidate, mask);
      const p = penaltyScore(candidate);
      if (p < bestPenalty) {
        bestPenalty = p;
        bestMask = mask;
        bestMatrix = candidate;
      }
    }
    return { version, size, mask: bestMask, modules: bestMatrix };
  }

  function renderSvg(text, options = {}) {
    const encoded = encodeMatrix(text);
    const margin = Number.isInteger(options.margin) && options.margin >= 2 ? options.margin : 4;
    const total = encoded.size + margin * 2;
    const fg = typeof options.foreground === "string" && options.foreground ? options.foreground : "#1d2620";
    const bg = typeof options.background === "string" && options.background ? options.background : "#ffffff";
    const ariaLabel = String(options.ariaLabel || "手机扫码配对二维码")
      .replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
    const parts = [];
    for (let r = 0; r < encoded.size; r++) {
      const row = encoded.modules[r];
      let c = 0;
      while (c < encoded.size) {
        if (!row[c]) { c++; continue; }
        let run = 1;
        while (c + run < encoded.size && row[c + run]) run++;
        parts.push(`M${c + margin} ${r + margin}h${run}v1h-${run}z`);
        c += run;
      }
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" role="img" aria-label="${ariaLabel}" shape-rendering="crispEdges" class="mobile-qr-svg"><rect width="${total}" height="${total}" fill="${bg}"/><path fill="${fg}" d="${parts.join("")}"/></svg>`;
  }

  return { encodeMatrix, renderSvg };
})();
