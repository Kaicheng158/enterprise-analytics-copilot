// Decorative Studio assets. Each inline illustration owns its SVG paint servers.
const svg = 'xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"';
const line = 'fill="none" stroke-linecap="round" stroke-linejoin="round"';

export const mark = `<svg ${svg} width="30" height="30" viewBox="0 0 100 100" ${line} stroke-width="10">
  <path stroke="#718ecd" d="M47 8A42 42 0 1 0 92 54"/>
  <path stroke="#86b8e4" d="M47 23A27 27 0 1 0 77 56"/>
  <path stroke="#f2aa7d" d="M47 38A12.3 12.3 0 1 0 59 59"/>
  <circle fill="#f2aa7d" cx="79" cy="18" r="8"/>
</svg>`;

let sequence = 0;
const accents = [
  ["#e1edff", "#a9c8f6", "#6794d4"],
  ["#ffecde", "#ffc6a2", "#ea9766"],
  ["#eaeafe", "#c4c8f6", "#8a95ce"]
];
const glass = [
  ["#d3e8ff", "#79a4d8", "#5781b0", "#bfdcff"],
  ["#ffddbd", "#f4a577", "#cf7955", "#ffdbbd"],
  ["#d4e1ff", "#8097cf", "#5d73ab", "#d2deff"]
];

function glow(id, color, opacity) {
  return `<radialGradient id="${id}">
    <stop stop-color="${color}" stop-opacity="${opacity}"/>
    <stop offset="1" stop-color="${color}" stop-opacity="0"/>
  </radialGradient>`;
}

function ballPaint(id, k) {
  const [light, mid, dark, rim] = glass[k];
  return `<radialGradient id="${id}-ball${k}" cx=".3" cy=".21" r=".8">
    <stop stop-color="#fff"/><stop offset=".085" stop-color="#fff" stop-opacity=".83"/>
    <stop offset=".29" stop-color="${light}"/><stop offset=".69" stop-color="${mid}"/>
    <stop offset=".9" stop-color="${dark}"/><stop offset="1" stop-color="${rim}"/>
  </radialGradient>`;
}

function ball(id, x, y, radius, k) {
  // Keep the hairline border constant while scaling the glass and its reflection.
  return `<g transform="translate(${x} ${y}) scale(${radius})">
    <circle cy=".7" r="1.55" fill="url(#${id}-${k === 1 ? "peach" : "shadow"})" opacity=".5"/>
    <circle r="1" fill="url(#${id}-ball${k})" stroke="#fff" stroke-opacity=".69" stroke-width="${1/radius}"/>
    <path d="M-.76 .48Q-.25 1.22 .56 .62" ${line} stroke="#fff" stroke-width=".043" opacity=".61"/>
    <circle cx="-.33" cy="-.4" r=".38" fill="url(#${id}-pearl)"/>
  </g>`;
}

// Axis radii, tilt in degrees, then the three satellites (angle, radius, tint).
const rings = [
  [245, 83, -23, [[.3, 13, 1], [3.35, 18, 2], [5.36, 7, 0]]],
  [209, 95, 26, [[3.66, 7, 1], [2.15, 9, 0], [.44, 12, 2]]],
  [173, 104, -53, [[1.05, 7, 1], [3.42, 6, 0], [5.91, 12, 1]]],
  [118, 80, 6, [[1, 6, 2], [2.7, 5, 0], [4.25, 5, 2]]]
];

export function planet() {
  const id = "studio-orbit-" + ++sequence;
  const tracks = rings.map(([a, b, tilt, dots], i) => {
    const angle = tilt * Math.PI / 180;
    const satellites = dots.map(([t, r, k]) => {
      const x = a * Math.cos(t), y = b * Math.sin(t);
      return ball(id, x * Math.cos(angle) - y * Math.sin(angle),
        x * Math.sin(angle) + y * Math.cos(angle), r, k);
    }).join("");
    return `<ellipse rx="${a}" ry="${b}" transform="rotate(${tilt})" fill="none"
      stroke="url(#${id}-track)" stroke-width="${i ? 1.1 : 1.5}" stroke-opacity=".77"
      ${i % 2 ? 'stroke-dasharray="2 5"' : ""}/>${satellites}`;
  }).join("");
  return `<svg ${svg} width="450" height="306" viewBox="-250 -170 500 340" overflow="visible">
    <defs>
      ${glow(id+"-blue", "#a7ceff", .66)}
      ${glow(id+"-peach", "#ffbea1", .44)}
      ${glow(id+"-shadow", "#5d86c1", .32)}
      ${glow(id+"-pearl", "#fff", .96)}
      ${glass.map((_, k) => ballPaint(id, k)).join("")}
      <linearGradient id="${id}-track" x2="1" y2="1"><stop stop-color="#8fb1de"/>
        <stop offset=".5" stop-color="#7497d2"/><stop offset="1" stop-color="#e89d72"/>
      </linearGradient>
    </defs>
    <circle cx="16" cy="-1" r="229" fill="url(#${id}-blue)"/>
    <circle cx="-65" cy="38" r="169" fill="url(#${id}-peach)"/>
    ${tracks}${ball(id, 0, -3, 53, 0)}${ball(id, 38, 22, 21, 1)}
  </svg>`;
}

export function folder(index = 0) {
  const k = Number.isSafeInteger(index) ? Math.abs(index) % accents.length : 0;
  const [light, mid, dark] = accents[k], id = "studio-folder-" + ++sequence;
  const shadow = k === 1 ? glow(id+"-peach", "#ffbea1", .44) : glow(id+"-shadow", "#5d86c1", .32);
  return `<svg ${svg} width="45" height="41" viewBox="0 0 60 55" overflow="visible">
    <defs>
      <linearGradient id="${id}-front" x2="1" y2="1"><stop stop-color="${light}"/><stop offset="1" stop-color="${mid}"/></linearGradient>
      <linearGradient id="${id}-back" x2="1" y2="1"><stop stop-color="${mid}"/><stop offset="1" stop-color="${dark}"/></linearGradient>
      <filter id="${id}-soft" x="-50%" y="-80%" width="210%" height="270%"><feGaussianBlur stdDeviation="5"/></filter>
      ${ballPaint(id, k)}${shadow}${glow(id+"-pearl", "#fff", .96)}
    </defs>
    <rect x="3" y="31" width="52" height="16" rx="5" fill="${dark}" opacity=".18" filter="url(#${id}-soft)"/>
    <path d="M2 12Q2 5 9 5H21Q24 5 27 9L30 12H51Q57 12 57 18V43Q57 48 52 48H7Q2 48 2 43Z" stroke="${dark}" stroke-width=".9" fill="url(#${id}-back)"/>
    <rect x="8" y="12" width="42" height="29" rx="4" fill="${light}" stroke="#fff"/>
    <rect x="9" y="16" width="41" height="28" rx="3" fill="#fff"/>
    <path d="M3 24Q2 20 7 20H56Q60 20 59 25L56 44Q55 49 50 49H10Q6 49 5 44Z" stroke="${mid}" fill="url(#${id}-front)"/>
    <path d="M5 21H57" ${line} stroke="#fff" stroke-width="1.4"/>
    <ellipse cx="32" cy="35" rx="11" ry="3.5" transform="rotate(-18,32,35)" fill="none" stroke="${dark}" stroke-width="1.1"/>
    ${ball(id, 32, 35, 5, k)}
  </svg>`;
}

export function glyph(name, size = 18) {
  if (!Object.hasOwn(icons, name)) return "";
  const n = Number.isFinite(size) && size > 0 ? size : 18;
  return `<svg ${svg} width="${n}" height="${n}" viewBox="0 0 24 24" ${line} stroke="currentColor" stroke-width="1.76">${icons[name]}</svg>`;
}

/*
Selected Lucide v0.468.0 icons, inlined for offline use.
ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT). All other copyright (c) for Lucide are held by Lucide Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
*/
const icons = {
  coins: '<ellipse cx="9" cy="6" rx="6.5" ry="3"/><path d="M2.5 6v10c0 1.6 2.9 3 6.5 3m-6.5-8c0 1.6 2.9 3 6.5 3m6.5-8v2"/><circle cx="16.5" cy="15.5" r="5"/>',
  refund: '<path d="M4 8h12a5.5 5.5 0 0 1 0 11h-5M8 3.5 3.5 8 8 12.5"/>',
  bell: '<path d="M5.5 10a6.5 6.5 0 1 1 13 0c0 3 .8 4.5 2 6a.9.9 0 0 1-.8 1.5H4.3a.9.9 0 0 1-.8-1.5c1.2-1.5 2-3 2-6ZM10 20.5a2.6 2.6 0 0 0 4 0"/>',
  analyze: '<circle cx="10" cy="10" r="7"/><path d="m15.5 15.5 5.5 5.5M7 11l2-3 2 3 2-3"/>',
  grid: '<rect x="3" y="3" width="7" height="8" rx="1.2"/><rect x="14" y="3" width="7" height="5" rx="1.2"/><rect x="3" y="15" width="7" height="6" rx="1.2"/><rect x="14" y="12" width="7" height="9" rx="1.2"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
  edit: '<path d="M13 4H5q-2 0-2 2v13q0 2 2 2h13q2 0 2-2v-8"/><path d="m10 11 9-9 3 3-9 9-4 1zM17 4l3 3"/>',
  home: '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  projects: '<path d="M20 17a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3.9a2 2 0 0 1-1.69-.9l-.81-1.2a2 2 0 0 0-1.67-.9H8a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2Z"/><path d="M2 8v11a2 2 0 0 0 2 2h14"/>',
  library: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
  checks: '<path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/>',
  studio: '<path d="M12 16v5"/><path d="M16 14v7"/><path d="M20 10v11"/><path d="m22 3-8.646 8.646a.5.5 0 0 1-.708 0L9.354 8.354a.5.5 0 0 0-.707 0L2 15"/><path d="M4 18v3"/><path d="M8 14v7"/>',
  reports: '<path d="M20 7h-3a2 2 0 0 1-2-2V2"/><path d="M9 18a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h7l4 4v10a2 2 0 0 1-2 2Z"/><path d="M3 7.6v12.8A1.6 1.6 0 0 0 4.6 22h9.8"/>',
  mail: '<rect x="2.5" y="4.5" width="19" height="15" rx="3"/><path d="m3.5 6 7 5.5a2.4 2.4 0 0 0 3 0l7-5.5"/>',
  history: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
  settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
  account: '<circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/>',
  signout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
  switch: '<path d="m7 15 5 5 5-5"/><path d="m7 9 5-5 5 5"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  arrow: '<path d="M7 7h10v10"/><path d="M7 17 17 7"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M8 13h2"/><path d="M14 13h2"/><path d="M8 17h2"/><path d="M14 17h2"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/>',
  eye: '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>',
  layers: '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"/><path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"/><path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  menu: '<line x1="4" x2="20" y1="12" y2="12"/><line x1="4" x2="20" y1="6" y2="6"/><line x1="4" x2="20" y1="18" y2="18"/>',
  close: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  chart: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M7 16c.5-2 1.5-7 4-7 2 0 2 3 4 3 2.5 0 4.5-5 5-7"/>',
  pin: '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
  back: '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
  follow: '<line x1="6" x2="6" y1="3" y2="15"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>',
  new: '<path d="M4 22h14a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v4"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M3 15h6"/><path d="M6 12v6"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
  sliders: '<line x1="21" x2="14" y1="4" y2="4"/><line x1="10" x2="3" y1="4" y2="4"/><line x1="21" x2="12" y1="12" y2="12"/><line x1="8" x2="3" y1="12" y2="12"/><line x1="21" x2="16" y1="20" y2="20"/><line x1="12" x2="3" y1="20" y2="20"/><line x1="14" x2="14" y1="2" y2="6"/><line x1="8" x2="8" y1="10" y2="14"/><line x1="16" x2="16" y1="18" y2="22"/>',
  hash: '<line x1="4" x2="20" y1="9" y2="9"/><line x1="4" x2="20" y1="15" y2="15"/><line x1="10" x2="8" y1="3" y2="21"/><line x1="16" x2="14" y1="3" y2="21"/>',
  table: '<path d="M9 3H5a2 2 0 0 0-2 2v4m6-6h10a2 2 0 0 1 2 2v4M9 3v18m0 0h10a2 2 0 0 0 2-2V9M9 21H5a2 2 0 0 1-2-2V9m0 0h18"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  left: '<path d="m15 18-6-6 6-6"/>',
  right: '<path d="m9 18 6-6-6-6"/>',
};
