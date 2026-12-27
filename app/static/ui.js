export const $ = id => document.getElementById(id);
const symbols = {
  add:'<path d="M12 5v14M5 12h14"/>',
  people:'<circle cx="9" cy="7" r="3.4"/><path d="M2 20v-1.5a5.3 5.3 0 0 1 5.3-5.3h3.4a5.3 5.3 0 0 1 5.3 5.3V20M16 4a3.4 3.4 0 0 1 0 6.5M18 13.7a5.4 5.4 0 0 1 4 5.1V20"/>',
  bed:'<path d="M3 5v15m0-4h18v4M3 12h18v4m-10-4V7h7a3 3 0 0 1 3 3v2"/><circle cx="7" cy="9" r="2"/>',
  chart:'<path d="M3 4v16h18M6 15l5-6 4 3 6-7"/><circle cx="11" cy="9" r="1"/><circle cx="15" cy="12" r="1"/>',
  trend:'<path d="m3 17 7-7 4 4 7-8M15 6h6v6"/>',
  fall:'<path d="m3 7 7 7 4-4 7 8M15 18h6v-6"/>',
  forecast:'<path d="M3 19V5m0 14h18M6 14l4-4 4 3"/><path stroke-dasharray="2 3" d="m14 13 7-9"/><circle cx="20" cy="5" r="1.45"/>',
  chat:'<path d="M5 17.3C3.2 16.1 2.5 14 2.5 11V9a5.5 5.5 0 0 1 5.5-5.5h8A5.5 5.5 0 0 1 21.5 9v3a5.5 5.5 0 0 1-5.5 5.5h-6L5 21Z"/><path d="M8 9h8m-8 4h5"/>',
  source:'<ellipse cx="12" cy="5" rx="8.3" ry="3.1"/><path d="M3.7 5v14c0 4 16.6 4 16.6 0V5M3.7 12c0 4 16.6 4 16.6 0"/>',
  globe:'<circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4.2" ry="9.5"/><path d="M2.5 12h19"/>',
  moon:'<path d="M20.6 14A9.2 9.2 0 0 1 10 3.3 9 9 0 1 0 20.6 14Z"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  sidebar:'<rect x="2.5" y="4" width="19" height="16" rx="3"/><path d="M15 4v16"/>',
  table:'<rect x="2.5" y="4" width="19" height="16" rx="2"/><path d="M3 9h18M3 14.5h18M9 9v11"/>',
  file:'<path d="M6.5 2.5h7L19.5 8v11.5a2 2 0 0 1-2 2h-11a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2Z"/><path d="M13 3v5h6m-11 5h8m-8 4h6"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>',
  bulb:'<path d="M9 17c0-2-4-4.2-4-8a7 7 0 1 1 14 0c0 3.8-4 6-4 8zM10 21h4"/>',
  send:'<path d="M3 3.7 21.2 12 3 20.3l2.5-8.3ZM5.5 12h9"/>',
  close:'<path d="m6 6 12 12M6 18 18 6"/>',
  lines:'<path d="M4 6h16M4 12h16M4 18h16"/>'
};
export function icon(name) {
  return `<svg aria-hidden="true" class="svg-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round">${symbols[name]}</svg>`;
}
export const mark = '<span class="avatar"><svg aria-hidden="true"><use href="#emblem"/></svg></span>';
export const fmt = value => new Intl.NumberFormat('en-US',{maximumFractionDigits:0}).format(value);
export const number = value => `<bdi dir="ltr">${value}</bdi>`;
export const escapeHTML = text => String(text).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const t = (ar, en) => document.documentElement.lang === 'ar' ? ar : en;
export const loc = pair => t(...pair);
