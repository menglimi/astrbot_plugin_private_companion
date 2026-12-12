// The city streets are several floors below the roof. The near blocks have
// balconies and rooftop equipment; the outer rings only need a silhouette.
export const streetLevel = -10.5;

export function buildCity(w, noise, lightBloom) {
  const steel = "#354053", copper = "#b97548", trim = "#65728a";
  const deck = -.39;
  w.box(0, (streetLevel + deck) / 2, .6, 16.22, deck - streetLevel, 14.18, "#584751");
  w.box(0, deck - .15, .6, 16.6, .3, 14.54, steel);
  for (let i = 0; i < 26; i++) {
    const x = (i - 12.5) * .63;
    w.box(x, deck + .034, .6, .615, .069, 14.25, i % 3 ? "#626074" : "#716876");
    for (let row = 0; row < 4; row++) {
      const y = -1.52 - row * 1.48;
      w.box(x, y, 7.705, .53, 1.04, .06, steel);
      const night = noise(i, row, 6) > .48 ? (i % 4 ? "#c37748" : "#749bb9") : "#303d62";
      w.glowBox(x, y, 7.75, .41, .76, .048, night, i % 3 ? "#567e9d" : "#7198ab");
    }
  }
  for (let i = 0; i < 19; i++) {
    const z = (i - 9) * .731 + .6;
    for (let row = 0; row < 4; row++) {
      const y = -1.52 - row * 1.48;
      w.box(8.132, y, z, .06, 1.04, .618, steel);
      const night = noise(i, row, 6) < .47 ? "#323c61" : i % 3 ? "#b47449" : "#7598b2";
      w.glowBox(8.169, y, z, .03, .78, .49, night, "#5b799b");
    }
  }
  for (const y of [-.7, -2.21, -3.69, -5.17]) {
    w.box(0, y, 7.8, 16.38, .112, .29, trim);
    w.box(8.16, y, .6, .27, .112, 14.51, trim);
  }
  // Brick parapet, iron rail and copper-capped posts.
  for (const side of [-1, 1]) {
    w.box(0, -.204, .6 + side * 7.08, 16.4, .32, .26, "#8c5344", 0, true);
    w.box(side * 8.06, -.204, .6, .26, .32, 14.18, "#8c5344", 0, true);
    for (const y of [.036, .36]) {
      w.box(0, y, .6 + side * 7.08, 16.38, .074, .101, steel);
      w.box(side * 8.06, y, .6, .101, .074, 14.2, steel);
    }
  }
  function post(x, z) {
    w.box(x, .12, z, .083, .83, .083, steel);
    w.box(x, .542, z, .107, .068, .107, copper);
  }
  for (let i = -10; i <= 10; i++) for (const side of [-1, 1]) {
    post(i * .806, .6 + side * 7.08);
    if (Math.abs(i) < 10) post(side * 8.06, .6 + i * .708);
  }
  // Festoon lights hanging between the railing uprights.
  const poles = [[-8.06, 7.68], [0, 7.68], [8.06, 7.68], [8.06, .6], [8.06, -6.48]];
  for (const [x, z] of poles) {
    w.box(x, .5, z, .113, 1.56, .113, steel);
    w.box(x, 1.29, z, .174, .095, .174, copper);
  }
  for (let i = 1; i < poles.length; i++) {
    const [ax, az] = poles[i - 1], [bx, bz] = poles[i];
    for (let j = 0; j < 48; j++) {
      const u = (j + .5) / 48, x = ax + (bx - ax) * u, z = az + (bz - az) * u;
      const y = 1.21 - 1.37 * u * (1 - u);
      w.box(x, y, z, ax === bx ? .035 : .17, .034, az === bz ? .035 : .15, "#202234");
      if (j % 8 !== 4) continue;
      w.box(x, y - .045, z, .069, .115, .069, copper);
      w.glowBox(x, y - .175, z, .128, .152, .128, "#ffd382");
      w.lanterns.push([x, y - .175, z]);
    }
  }
  // Raised beds and some trailing leaves over the exposed front wall.
  for (const [x, z] of [[-7.2, .6], [-7.2, 4.3], [7.04, 4.7], [7.04, -2.68], [-5.72, 6.74], [-3.36, 6.74], [.7, 6.74], [3.04, 6.74], [5.4, 6.74]]) {
    w.box(x, -.052, z, 1.98, .54, .75, "#8b4731");
    for (const y of [-.21, .2]) w.box(x, y, z, 2.08, .094, .81, y > 0 ? copper : steel, 0, true);
    for (let j = -2; j <= 2; j++) {
      const px = x + .4 * j, s = .53 + noise(x, j) * .33;
      w.shrub(px, z, s, j + 5, .26, ["#18343d", "#296053", "#388775", "#90a956"]);
      if (j % 2 === 0) w.flowerCluster(px, z, .76, j + 8, ["#ffc454", "#ff6a50", "#eca39c"], .24 + s * .28);
      if (z < 6 || j % 2) continue;
      w.box(px, .27, 7.39, .26, .15, .86, "#326e56");
      for (let k = 0; k < 3 + noise(j, x) * 6; k++) {
        w.box(px + (k % 2) * .092, .25 - k * .148, 7.884, .205, .205, .185, k % 3 ? "#44956a" : "#8eb951");
      }
    }
  }
  w.windowBox(-3.6, -4.78, steel, trim, "#597b58", "#74926c", "#e49d6a", "#eed29d");

  const beacons = [], neon = [];
  // One facade faces the viewer head-on, the other recedes into the block.
  // Windows reflect sky in daylight, with a subset lighting up at twilight.
  function tower(x, z, width, top, seed, close) {
    const palette = ["#51597a", "#3e526d", "#756378", "#4f677f", "#635c79"];
    const wall = palette[seed % palette.length], band = seed % 2 ? "#2c374f" : "#44506e";
    const glass = seed % 3 === 1, depth = width * .86;
    const floors = Math.floor((top - streetLevel - .28) / .99);
    w.box(x, (top + streetLevel) / 2, z, width, top - streetLevel, depth, wall);
    w.box(x, top, z, width + .12, .18, depth + .12, band, 0, true);
    w.box(x, top + .115, z, width - .21, .085, depth - .21, "#697690", 0, true);
    for (const front of [true, false]) {
      const span = front ? width : depth;
      const cols = Math.floor(span / (glass ? .61 : .76));
      const sign = !front && x > 0 ? -1 : 1;
      const facade = (fn, along, y, offset, size, h, d, ...colors) => {
        if (front) fn(x + along, y, z + sign * (depth / 2 + offset), size, h, d, ...colors);
        else fn(x + sign * (width / 2 + offset), y, z + along, d, h, size, ...colors);
      };
      for (let r = 0; r < floors; r++) {
        const y = top - .59 - r * .99;
        facade(w.box, 0, y, .018, span - .2, glass ? .73 : .54, .055, band);
        if (close && !glass && r % 2 === 0) facade(w.box, -.07, y - .319, .115, span * .84, .096, .34, "#8b8291");
        for (let c = 0; c < cols; c++) {
          const n = noise(c + seed * 19, r, front ? 3 : 8);
          if (!close && n < .4) continue;
          const along = ((c + .5) / cols - .5) * (span - .22);
          const size = (span - .22) / cols * (glass ? .86 : .68);
          const day = n > .65 ? "#91bed5" : n > .3 ? "#638baa" : "#475d82";
          const warm = n > .9 ? "#ffe5a3" : "#ffab64";
          const cool = n > .9 ? "#afeaf7" : "#61a2cf";
          const illuminated = n > (glass ? .68 : .51);
          const lit = glass || (seed + c + r) % 5 === 0 ? cool : warm;
          facade(w.glowBox, along, y, .058, size, glass ? .55 : .405, .038, illuminated ? lit : "#343962", day);
        }
      }
      if (close && glass) {
        for (const end of [-1, 1]) facade(w.glowBox, end * (span / 2 - .1), top - 2.35, .09, .04, 4.62, .03, "#4fe6ff", trim);
      }
    }
    if (seed % 7 === 0 || seed === 5) {
      // Stepped crowns with a luminous band and aircraft warning light.
      for (let i = 0; i < 3; i++) {
        const s = width * (.83 - .195 * i);
        w.box(x, top + .45 + i * .58, z, s, .61, s * .81, band, 0, true);
        w.glowBox(x, top + .583 + i * .58, z, s + .04, .088, s * .81 + .04, "#73defd", "#a2c8db");
      }
      w.box(x, top + 2.49, z, .091, 1.32, .091, trim);
      w.glowBox(x, top + 3.2, z, .172, .17, .172, "#ff475a");
    } else {
      w.box(x - .45, top + .51, z - .13, width * .44, .74, depth * .48, "#626c85", 0, true);
      if (seed % 3 === 0) {
        w.glowBox(x, top - .13, z, width + .06, .085, depth + .065, "#ff6389", trim);
        if (close) neon.push([x, top - .13, z + depth / 2]);
      }
      if (close) for (const dz of [-.58, .35]) {
        w.box(x + .77, top + .41, z + dz, .63, .5, .63, "#9395a0");
        w.box(x + .77, top + .674, z + dz, .46, .042, .46, steel);
      }
    }
  }

  // Roads stay below the roof cornice so even a low camera sees the skyline.
  for (const dx of [-9.43, 9.43]) {
    w.box(dx, streetLevel + .02, 0, 2.4, .04, 42, "#262b43");
    for (let i = -14; i <= 14; i++) {
      w.box(dx, streetLevel + .05, i * 1.4, .055, .02, .7, "#f7b264");
      const side = i % 2 ? 1 : -1;
      w.glowBox(dx + side * .64, streetLevel + .24, i * 1.4, .143, .116, .44, side > 0 ? "#ff4757" : "#ffde92");
    }
  }
  let seed = 0;
  for (const offset of [12.72, 17.68, 23.5]) {
    const close = offset < 13;
    for (let i = -2; i <= 2; i++) {
      const delta = i * 4.9;
      const height = close ? [-1.7, -3.1, .76, -2.36, -1.6][i + 2] : noise(i, offset, 7) * 8.4 - 2.8;
      tower(-offset, delta, 3.8, height, seed++, close);
      const backX = close && i === -2 ? -8.72 : delta;
      tower(backX, -offset + 1.55, 3.51, close ? [-2.7, -.5, 1.29, -2.7, 1.24][i + 2] : height + 1.5, seed++, close);
    }
  }
  for (let i = -2; i <= 2; i++) tower(14, i * 4.7, 3.84, -3 + noise(i, 8) * 2.85, seed++, true);
  // A thin relay tower above the eastern corner. The bands of the observation
  // deck catch the sunset, and the trusses leave gaps to the skyline behind.
  const tx = 6.98, tz = -7.94;
  w.box(tx, -5.17, tz, 2.46, 10.66, 2.06, "#435470");
  w.box(tx, .19, tz, 2.74, .27, 2.39, trim, 0, true);
  for (let i = 0; i < 16; i++) {
    const width = .81 - .035 * i, y = .43 + i * .206;
    const paint = Math.floor(i / 4) % 2 ? "#ebd1bb" : "#da5e49";
    for (const dx of [-width, width]) for (const dz of [-width, width]) {
      w.glowBox(tx + dx, y, tz + dz, .135, .212, .135, "#d14735", paint);
    }
    if (i % 4 === 2) w.box(tx, y, tz, 2 * width + .21, .093, 2 * width + .21, trim);
    // Subdivide along the diagonals so each truss connects to both legs.
    for (let j = 0; j < 4; j++) {
      const brace = width * (1 - ((i % 4) * 4 + j) / 8);
      const height = y - .077 + j * .052;
      for (const sign of [-1, 1]) {
        w.glowBox(tx + brace * sign, height, tz + width, .115, .067, .069, "#ad4933", paint);
        w.glowBox(tx + width, height, tz + brace * sign, .069, .067, .115, "#ad4933", paint);
      }
    }
  }
  w.box(tx, 3.94, tz, 1.37, .65, 1.37, steel);
  for (const y of [3.67, 4.21]) w.glowBox(tx, y, tz, 1.55, .115, 1.55, "#ff8768", "#de5e3d");
  w.glowBox(tx, 3.94, tz, 1.405, .224, 1.405, "#ffdf8e", "#658fa2");
  for (let i = 0; i < 7; i++) {
    const width = .5 - i * .062;
    w.glowBox(tx, 4.39 + i * .271, tz, width, .274, width, i % 2 ? "#ffe3c0" : "#ff6145", i % 2 ? "#ecd2c0" : "#ce3637");
  }
  beacons.push([tx, 6.02, tz]);

  // A cedar water tank on the neighbouring roof, clear of the open sides.
  const wx = -12.72, wz = .07;
  for (const dx of [-.64, .64]) for (const dz of [-.64, .64]) w.box(wx + dx, 1.46, wz + dz, .143, 1.34, .143, steel);
  w.box(wx, 2.17, wz, 2.24, .175, 2.24, steel);
  for (let i = -2; i <= 2; i++) {
    const depth = Math.abs(i) === 2 ? 1.06 : Math.abs(i) === 1 ? 1.82 : 2.02;
    w.box(wx + i * .396, 3.18, wz, .396, 1.89, depth, i % 2 ? "#ac6a44" : "#c28756");
    for (const y of [2.49, 3.2, 3.92]) w.box(wx + i * .396, y, wz, .428, .092, depth + .053, steel);
  }
  for (let i = 0; i < 4; i++) w.box(wx, 4.22 + i * .15, wz, 2.2 - i * .53, .16, 2.2 - i * .53, trim, 0, true);
  w.glowBox(wx, 4.88, wz, .15, .15, .15, "#ff6c43");
  beacons.push([wx, 4.88, wz]);
  // Keep the far skyline in the fog. Only the nearest beacons have halos.
  lightBloom?.(w.group, beacons, 3.6, "#ff4460");
  lightBloom?.(w.group, neon, 5.3, "#ff4783");
}
