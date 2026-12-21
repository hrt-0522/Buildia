// Buildia #292. 64角の印は全てこの作品用に描いたもの。外部参照なし。
const names = {
  cat: "ねこ",
  dog: "いぬ",
  fox: "きつね",
  rabbit: "うさぎ",
  bear: "くま",
  pine: "もみの木",
  sunflower: "ひまわり",
  palm: "ヤシ",
  rose: "バラ",
  cactus: "サボテン",
};
const ink = "#382939",
  cream = "#fff5d5",
  green = "#409959",
  leaf = "#abe35a";
function path(d, fill = "none", stroke = ink, width = 2.6) {
  return `<path d="${d}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`;
}
function oval(x, y, rx, ry, color, line = ink, w = 2.5) {
  return `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="${color}" stroke="${line}" stroke-width="${w}"/>`;
}
const dot = (x, y, r, color) => oval(x, y, r, r, color, "none");
const twins = (shape) => shape + `<g transform="translate(64 0) scale(-1 1)">${shape}</g>`;
function picture(body, box = "0 0 64 64") {
  return `<svg aria-hidden="true" viewBox="${box}" stroke-linejoin="round" stroke-linecap="round">${body}</svg>`;
}
const faces = {
  rabbit:
    twins(oval(21, 22, 8, 19, "white") + oval(21, 21, 3, 12, "#ff9f99", "none")) +
    oval(32, 40, 24, 19, "white"),
  bear:
    twins(dot(14, 16, 11, ink) + dot(14, 16, 8.5, "#ac663f") + dot(14, 16, 5, "#ffb070")) +
    oval(32, 35, 26, 23, "#b87647") +
    oval(32, 46, 13, 10, cream, "none"),
  fox:
    path("M6 5L24 17Q32 14 40 17L58 5L55 31L61 42L36 57Q32 59 28 57L3 42L9 31Z", "#ff7329") +
    twins(path("M7 42Q15 31 32 48L32 57Z", cream, "none") + path("M12 14L20 19L12 23Z", ink, "none")),
  dog:
    oval(32, 35, 23, 23, cream) +
    twins(path("M22 15Q11 5 4 28Q-1 45 12 41Q17 39 22 15Z", "#ae6337")) +
    oval(42, 33, 9, 10, "#ec9953", "none") +
    path("M27 45V51Q32 60 37 51V45", "#ff7c82"),
  cat:
    path("M8 29L8 7L25 17Q32 15 39 17L56 7V29Q66 58 32 58Q-2 58 8 29Z", "#ffc447") +
    twins(path("M13 15L20 20L13 24Z", "#f17968", "none") + path("M47 42L61 39M48 46L60 49")) +
    path("M25 20L27 25M32 19V26M39 20L37 25", "none", "#b35a28", 3),
};
function eyes(y) {
  return twins(
    oval(21, y, 3, 4, ink, "none") + dot(20, y - 1, 1, "white") + oval(16, y + 6, 4, 2, "#ff9384", "none"),
  );
}
const smile = path("M26 44Q29 48 32 44Q35 48 38 44M32 44V41", "none", ink, 2) + path("M29 40H35L32 43Z", ink);
const sprout = path("M32 57V30", "none", "#215841", 5) + twins(path("M31 56Q15 57 9 40Q27 39 31 56Z", leaf));
const plants = {
  rose:
    sprout +
    path("M12 25Q4 13 18 11Q24 -2 39 6Q55 4 53 21Q61 38 36 43Q13 45 12 25Z", "#f33c5e") +
    path("M13 19Q28 8 38 23Q19 18 25 31Q38 40 48 19M19 11Q32 4 45 17", "none", "#8d233e", 3) +
    path("M17 17Q23 13 28 16", "none", "#ffabb8", 3),
  sunflower:
    sprout +
    Array.from(
      { length: 10 },
      (_, i) => `<g transform="rotate(${36 * i} 32 27)">${oval(32, 12, 7, 11, "#ffcb29", "#864120", 2)}</g>`,
    ).join("") +
    dot(32, 27, 15, ink) +
    dot(32, 27, 12, "#ad4f24") +
    twins(dot(27, 25, 2, cream)) +
    path("M29 31Q32 34 35 31", "none", cream, 2),
  pine:
    path("M27 45H37V60H27Z", "#a75f40") +
    path("M32 18L5 51Q32 57 59 51Z", "#19815c") +
    path("M32 10L10 37Q32 44 54 37Z", green) +
    path("M32 3L16 24Q32 28 48 24Z", leaf) +
    twins(dot(23, 32, 2.4, "#ffdb61")) +
    dot(32, 46, 3, "#ff8461"),
  cactus:
    path(
      "M20 59V45Q3 44 3 29V25A6 6 0 0 1 15 25V30Q15 34 20 34V21A12 12 0 0 1 44 21V39Q49 39 49 33V30A6 6 0 0 1 61 30V36Q61 49 44 50V59Z",
      "#62c65a",
    ) +
    path("M27 23V53M37 23V53", "none", "#339659", 3) +
    path("M32 14Q15 6 28 5Q32 -1 36 6Q49 6 32 14Z", "#ff6485") +
    twins(dot(27, 32, 2.3, ink)) +
    path("M29 38Q32 42 35 38"),
  palm:
    path("M25 59Q36 43 31 21H37Q44 42 37 59Z", "#cc7f41") +
    path("M32 46L38 48M34 37L38 38") +
    twins(
      path("M32 22Q10 25 4 33Q3 14 24 16Q11 12 11 10Q20 -3 32 14Z", green) +
        path("M33 21Q16 14 14 44Q25 30 33 27Z", leaf),
    ) +
    twins(oval(27, 26, 5, 5, "#95502b")),
};
function icon(name) {
  return picture(faces[name] ? faces[name] + eyes(35) + smile : plants[name]);
}
const coast = picture(
  oval(70, 54, 68, 36, "#4cc9c2", "#b5fff0", 2) +
    path(
      "M7 55Q7 42 24 38Q37 15 72 27Q112 11 121 40Q139 45 131 64Q128 77 96 77Q76 90 47 79Q11 79 7 55Z",
      "#e8a55a",
      "#075775",
      2,
    ) +
    path(
      "M8 51Q11 35 36 32Q69 22 107 30Q117 31 122 42Q151 66 94 72Q65 82 42 73Q10 71 8 51Z",
      "#ffe4a0",
      "#fff2c4",
      2,
    ) +
    path("M15 50Q20 36 31 31Q53 15 80 23Q114 14 125 47Q113 62 76 59Q28 66 15 50Z", "#8dd85c", "#439d62", 2) +
    dot(21, 62, 2, "#ca7b40") +
    dot(27, 66, 1.5, "#ca7b40") +
    dot(114, 62, 2, "#ca7b40"),
  "0 0 140 94",
);
const sea = picture(
  `<defs><pattern id="ripples" width="44" height="32" patternUnits="userSpaceOnUse">${path("M1 6q4 4 8 0q4 4 8 0M28 24h9", "none", "#fff", 1.5)}</pattern></defs><rect width="360" height="300" fill="url(#ripples)" opacity=".22"/>` +
    path("M80 51Q180 15 280 51Q322 100 180 150Q45 185 80 249Q180 282 280 249", "none", "#fff8c9", 2).replace(
      "<path",
      '<path stroke-dasharray="5 8"',
    ) +
    `<g transform="translate(38 150)">${oval(0, 0, 21, 21, "#096384", "#adeee1", 2)}${path("M-24 0L-6 -6L0 -25L6 -6L24 0L6 6L0 25L-6 6Z", "#ffe496", "#116782", 1)}${path("M0 -24V0L6 -6Z", "#ff785f", "none")}${dot(0, 0, 3, "#085372")}</g>` +
    path("M308 163H346L337 174H317Z", "#ff9d46", "#13567b") +
    path("M326 160V127L306 157Z", cream, "#134969") +
    path("M331 138V158H344Z", "#ff6d53", "#134969") +
    path("M305 178q6 5 12 0t12 0t12 0", "none", "#fff", 2),
  "0 0 360 300",
);
