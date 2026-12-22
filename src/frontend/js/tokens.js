// Design/canvas colour tokens and alpha helper (no DOM dependency).
export const SCHEMES = { tv: 'TV', bn: 'Binance', bo: 'B/O' };
export const TYPES = { candle: 'Candles', hollow: 'Hollow', line: 'Line', area: 'Area' };
export const EMA_PALETTE = ['#38bdf8','#fbbf24','#fb7185','#a78bfa','#22d3ee','#f472b6','#a3e635','#fb923c'];
export const LIGHT_COLOR_MAP = { '#fbbf24': '#d97706', '#22d3ee': '#0891b2', '#a3e635': '#4d7c0f', '#38bdf8': '#0284c7' };

export function withAlpha(color, alpha) {
    const a = Number(alpha);
    const txt = String(color == null ? '' : color).trim();
    if (!Number.isFinite(a)) return txt;
    const al = Math.round(Math.max(0, Math.min(1, a)) * 1000) / 1000;
    const h3 = /^#([0-9a-f]{3})$/i.exec(txt);
    if (h3) {
      const r = parseInt(h3[1][0] + h3[1][0], 16), g = parseInt(h3[1][1] + h3[1][1], 16), b = parseInt(h3[1][2] + h3[1][2], 16);
      return `rgba(${r},${g},${b},${al})`;
    }
    const h6 = /^#([0-9a-f]{6})$/i.exec(txt);
    if (h6) {
      const n = parseInt(h6[1], 16);
      return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${al})`;
    }
    const rgb = /^rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*[0-9.]+)?\s*\)$/i.exec(txt);
    if (rgb) return `rgba(${rgb[1]},${rgb[2]},${rgb[3]},${al})`;
    return txt || `rgba(125,133,151,${al})`;
  }
