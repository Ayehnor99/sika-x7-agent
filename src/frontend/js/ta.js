// TA drawing toolkit (canvas overlays, hit-testing, palette, bookings UI).
import { ICONS, setIcon } from './icons.js';
import { errTextFromBody } from './errors.js';


export const SikaDrawings = (() => {
  "use strict";

  const GROUPS = [
    { id: "cursor", icon: "crosshair", title: "Cursors", type: "tool", defaultTool: "crosshair", items: [
      { id: "crosshair", label: "Crosshair", sym: "┼", key: "Esc" }, { id: "dot", label: "Dot", sym: "•" },
      { id: "arrowCursor", label: "Arrow", sym: "↖" }, { id: "eraser", label: "Eraser", sym: "⌫" },
    ]},
    { id: "trend", icon: "trendline", title: "Trend & S/R", type: "tool", defaultTool: "trendline", items: [
      { id: "trendline", label: "Trend Line", sym: "╱", key: "Alt+T" }, { id: "ray", label: "Ray", sym: "↗" },
      { id: "hline", label: "Horizontal Line", sym: "─", key: "Alt+H" }, { id: "hray", label: "Horizontal Ray", sym: "→" },
      { id: "vline", label: "Vertical Line", sym: "│", key: "Alt+V" }, { id: "channel", label: "Parallel Channel", sym: "⫽" },
    ]},
    { id: "fib", icon: "fib", title: "Fibonacci", type: "tool", defaultTool: "fibRetrace", items: [
      { id: "fibRetrace", label: "Fib Retrace (GP)", sym: "≡", key: "Alt+F" },
      { id: "fibExt", label: "Trend Fib Ext", sym: "⇶" }, { id: "rangeEQ", label: "Range EQ 0.5", sym: "⊟" },
    ]},
    { id: "pattern", icon: "pattern", title: "Patterns", type: "tool", defaultTool: "xabcd", items: [
      { id: "xabcd", label: "XABCD Harmonic", sym: "⋈" }, { id: "abcd", label: "ABCD Pattern", sym: "⚡" },
      { id: "hs", label: "Head & Shoulders", sym: "⏶" }, { id: "elliott", label: "Elliott (1-5)", sym: "⑤" },
    ]},
    { id: "position", icon: "position", title: "Positions", type: "tool", defaultTool: "longPos", items: [
      { id: "longPos", label: "Long (R:R)", sym: "L", key: "Alt+L" }, { id: "shortPos", label: "Short (R:R)", sym: "S", key: "Alt+S" },
      { id: "priceRange", label: "Price Range", sym: "↕" }, { id: "datePriceRange", label: "Date+Price Range", sym: "⤢" },
    ]},
    { id: "forecast", icon: "forecast", title: "Zones & Payoff", type: "tool", defaultTool: "orderBlock", items: [
      { id: "orderBlock", label: "Order Block / S&D", sym: "▭" }, { id: "fvg", label: "FVG (50% CE)", sym: "▤" },
      { id: "payoff", label: "Breakout / Payoff", sym: "⟋" }, { id: "dateRange", label: "Date Range", sym: "↔" },
    ]},
    { id: "brush", icon: "brush", title: "Brush & Shapes", type: "tool", defaultTool: "brush", items: [
      { id: "brush", label: "Brush", sym: "✎" }, { id: "highlighter", label: "Highlighter", sym: "🖍" },
      { id: "path", label: "Wave Path", sym: "〰" }, { id: "arrow", label: "Arrow", sym: "➜" },
      { id: "rect", label: "Rectangle", sym: "□", key: "Alt+R" }, { id: "circle", label: "Circle", sym: "○" },
    ]},
    { id: "text", icon: "text", title: "Annotations", type: "tool", defaultTool: "text", items: [
      { id: "text", label: "Text Label", sym: "T" }, { id: "callout", label: "Callout", sym: "💬" }, { id: "priceNote", label: "Price Note", sym: "🏷" },
    ]},
    { id: "palette", icon: "palette", title: "Color Palette", type: "palette" },
    { id: "markers", icon: "icons", title: "Crypto Markers", type: "emoji", defaultTool: "marker", emojis: [
      { sym: "▲", label: "BOS" }, { sym: "▼", label: "CHoCH" }, { sym: "💧", label: "Sweep" },
      { sym: "🐋", label: "Whale" }, { sym: "🎯", label: "TP" }, { sym: "🛑", label: "SL" },
      { sym: "🚀", label: "Break" }, { sym: "⚠️", label: "Risk" }, { sym: "🔥", label: "Vol" },
    ]},
    { divider: true },
    { id: "smart", icon: "smart", title: "Auto TA (BSL/SSL, GP, FVGs)", type: "action", items: [
      { id: "smartToggle", label: "Toggle Auto-Mark View", sym: "✦" },
      { id: "smartRescan", label: "Re-Scan View", sym: "↻" }, { id: "smartClear", label: "Clear Auto Only", sym: "×" },
    ]},
    { id: "measure", icon: "measure", title: "Measure (Alt+M)", type: "tool", defaultTool: "measure" },
    { id: "zoom", icon: "zoom", title: "Zoom Box", type: "tool", defaultTool: "zoom", items: [
      { id: "zoom", label: "Box Zoom", sym: "⊕" }, { id: "zoomReset", label: "Reset View", sym: "↺", key: "Alt+0" },
    ]},
    { divider: true },
    { id: "magnet", icon: "magnet", title: "Magnet", type: "toggle" },
    { id: "stay", icon: "stay", title: "Stay in Mode", type: "toggle" },
    { id: "lockAll", icon: "unlocked", title: "Lock All", type: "toggle" },
    { id: "hideAll", icon: "eyeOpen", title: "Hide All", type: "toggle" },
    { divider: true },
    { id: "trash", icon: "trash", title: "Manage / Clear", type: "action", items: [
      { id: "bookOpen", label: "Booking Codes (Share/Load)", sym: "🔗", key: "Alt+B" },
      { id: "delSelected", label: "Delete Selected", sym: "⌫", key: "Del", danger: true },
      { id: "delAuto", label: "Clear Auto Marks", sym: "✦", danger: true },
      { id: "delAll", label: "Clear All", sym: "🗑", danger: true },
    ]},
  ];

  const TOOL_PTS = {
    trendline:2, ray:2, hline:1, hray:1, vline:1, channel:3, fibRetrace:2, fibExt:3, rangeEQ:2,
    xabcd:5, abcd:4, hs:7, elliott:5, longPos:1, shortPos:1, priceRange:2, datePriceRange:2,
    payoff:2, orderBlock:2, fvg:2, dateRange:2, arrow:2, rect:2, circle:2, text:1, callout:1, priceNote:1, marker:1,
  };
  const BOX4 = new Set(["rect","orderBlock","fvg","rangeEQ","priceRange","datePriceRange"]);
  const EXTENDABLE = new Set(["trendline","channel","fibRetrace","fibExt","orderBlock","fvg","rect"]);
  const PALETTE_DARK = ["#5b9bff","#22c7dd","#2fbb88","#e8585f","#f0b54a","#b0a4f5","#e2e8f0"];
  const PALETTE_LIGHT = ["#2563eb","#0891b2","#059669","#dc2626","#d97706","#7c3aed","#0f172a"];
  const TEXT_TYPES = new Set(["text","callout","priceNote"]);
  const TYPE_COLORS = { orderBlock:"#b0a4f5", fvg:"#22c7dd", payoff:"#2fbb88", highlighter:"#f0b54a", rangeEQ:"#d3d6dd", hline:"#f0b54a", hray:"#22c7dd", vline:"#868c9b", fibRetrace:"#5b9bff", fibExt:"#b0a4f5", xabcd:"#22c7dd", abcd:"#22c7dd", hs:"#f0b54a", elliott:"#22c7dd" };
  const LBLS = { trendline:"Trend", ray:"Ray", hline:"HLine", hray:"HRay", vline:"VLine", channel:"Channel", fibRetrace:"Fib", fibExt:"FibExt", rangeEQ:"EQ", xabcd:"XABCD", abcd:"ABCD", hs:"H&S", elliott:"Elliott", longPos:"Long", shortPos:"Short", priceRange:"PxRng", datePriceRange:"DtPx", payoff:"Payoff", orderBlock:"OB", fvg:"FVG", dateRange:"DtRng", brush:"Brush", highlighter:"HiLite", path:"Path", arrow:"Arrow", rect:"Rect", circle:"Circle", text:"Text", callout:"Callout", priceNote:"Pin", marker:"Marker" };

  let host, railEl, flyoutEl, styleBar, swatchRow, inlineInput, hintEl, countBadge, bkModal;
  let openGid = null, drag = null, lastG = null, lastGenerated = null, pendingBk = null, urlChecked = false;

  const st = {
    tool:"crosshair", activeMarker:{sym:"▲",label:"BOS"}, groupChoice:{},
    magnet:0, stayInMode:false, lockAll:false, hideAll:false,
    drawings:[], selectedId:null, hoveredId:null, draft:null, measure:null, zoomBox:null,
    undoStack:[], redoStack:[], userColor:null, defaultColor:"#22c7dd", defaultWidth:1.6, fontSize:14,
    lastForkCode:"", activeSym:"BTCUSDT", activeTf:"1m",
  };
  GROUPS.forEach(g => { if (g.defaultTool) st.groupChoice[g.id] = g.defaultTool; });

  const clamp = (v,a,b) => Math.max(a, Math.min(b, v));
  const isCursor = t => t === "crosshair" || t === "dot" || t === "arrowCursor";
  const say = m => host?.toast?.(m);
  const sKey = () => `sika_ta_v2_${st.activeSym}`;
  const fmtP = p => host ? host.formatPrice(p) : Number(p).toFixed(2);
  const fmtDelta = (a,b) => `${b-a>=0?"+":""}${fmtP(b-a)} (${a?((b-a)/a*100>=0?"+":"")+((b-a)/a*100).toFixed(2):"0"}%)`;
  const fmtDate = t => { const d=new Date(t), p=n=>String(n).padStart(2,"0"); return `${p(d.getMonth()+1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  const fmtDur = (a,b) => { const m=Math.max(0,Math.round(Math.abs(b-a)/6e4)), d=m/1440|0, h=(m%1440)/60|0; return d>0?`${d}d ${h}h`:h>0?`${h}h ${m%60}m`:`${m}m`; };
  const hexA = (hx,a) => hx?.[0]==="#"&&hx.length>=7 ? `rgba(${parseInt(hx.slice(1,3),16)},${parseInt(hx.slice(3,5),16)},${parseInt(hx.slice(5,7),16)},${a})` : `rgba(34,199,221,${a})`;
  const isLightTheme = () => (document.documentElement.getAttribute("data-theme") || document.documentElement.dataset.theme) === "light";
  const themePalette = () => isLightTheme() ? PALETTE_LIGHT : PALETTE_DARK;
  const inkDefault = () => isLightTheme() ? "#0f172a" : "#e2e8f0";
  function isNearWhite(hex) {
    const m = /^#([0-9a-f]{6})$/i.exec(String(hex || "").trim());
    if (!m) return false;
    const n = parseInt(m[1], 16);
    const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) > 190;
  }
  function colorFor(type) {
    if (st.userColor) return st.userColor;
    if (TEXT_TYPES.has(type)) return inkDefault();
    return TYPE_COLORS[type] || (isLightTheme() ? "#2563eb" : "#22c7dd");
  }

  const getApiKey = () => { try { return sessionStorage.getItem(["sika_x7","api","key"].join("_")) || ""; } catch { return ""; } };
  async function taFetch(path, opts = {}) {
    const headers = new Headers(opts.headers || {});
    const k = getApiKey();
    if (k) headers.set("X-API-Key", k);
    const res = await fetch(path, { ...opts, headers, cache: "no-store" });
    if (res.status === 401) say("API key required — set it in Key");
    return res;
  }

  function syncTabControls() {
    if (countBadge) countBadge.textContent = String(st.drawings.length);
    const mag = document.getElementById("taBtnMag");
    if (mag) { mag.textContent = `Mag: ${["Off","Weak","OHLC"][st.magnet]}`; mag.classList.toggle("on", st.magnet > 0); }
    document.getElementById("taBtnSmart")?.classList.toggle("on", st.drawings.some(d => d.auto));
    document.getElementById("taBtnStay")?.classList.toggle("on", st.stayInMode);
    document.getElementById("taBtnLock")?.classList.toggle("on", st.lockAll);
    document.getElementById("taBtnHide")?.classList.toggle("on", st.hideAll);
  }
  function saveLocal() { try { localStorage.setItem(sKey(), JSON.stringify(st.drawings)); } catch {} syncTabControls(); }
  function loadLocal() {
    try { const a = JSON.parse(localStorage.getItem(sKey()) || "[]"); st.drawings = Array.isArray(a) ? a.filter(d => d?.type && d.points?.length) : []; } catch { st.drawings = []; }
    st.selectedId = null; st.draft = null; st.undoStack = []; st.redoStack = []; syncTabControls();
  }
  function pushHist() { st.undoStack.push(JSON.stringify(st.drawings)); if (st.undoStack.length > 60) st.undoStack.shift(); st.redoStack = []; }
  function undo() { if (!st.undoStack.length) return say("Nothing to undo"); st.redoStack.push(JSON.stringify(st.drawings)); st.drawings = JSON.parse(st.undoStack.pop()); st.selectedId = null; saveLocal(); updateStyleBar(); host.requestPaint(true); say("Undo"); }
  function redo() { if (!st.redoStack.length) return say("Nothing to redo"); st.undoStack.push(JSON.stringify(st.drawings)); st.drawings = JSON.parse(st.redoStack.pop()); st.selectedId = null; saveLocal(); updateStyleBar(); host.requestPaint(true); say("Redo"); }

  function getCtx() { const bars = host?.getBars(); return bars?.length ? { bars, tfMs: Math.max(1000, host.getTfSec()*1000), bounds: host.getBounds(), g: host.getLayout() } : null; }
  function tToIdx(t, bars, tfMs) {
    const n = bars.length; if (t <= bars[0].t) return (t - bars[0].t)/tfMs; if (t >= bars[n-1].t) return (n-1) + (t - bars[n-1].t)/tfMs;
    let lo=0, hi=n-1; while (hi-lo>1) { const m=(lo+hi)>>1; if (bars[m].t<=t) lo=m; else hi=m; }
    return lo + (t - bars[lo].t) / Math.max(1, bars[hi].t - bars[lo].t);
  }
  function idxToT(fi, bars, tfMs) {
    const n = bars.length; if (fi<=0) return bars[0].t + fi*tfMs; if (fi>=n-1) return bars[n-1].t + (fi-(n-1))*tfMs;
    const lo = Math.floor(fi); return bars[lo].t + (bars[lo+1].t - bars[lo].t)*(fi-lo);
  }
  const ptToXY = (pt, cd) => ({ x: host.idxToX(tToIdx(pt.t, cd.bars, cd.tfMs), cd.g), y: host.priceToY(pt.p, cd.g, cd.bounds), t: pt.t, p: pt.p });
  function xyToPt(x, y, cd, noMag=false) {
    const fi = host.xToIdx(x, cd.g), rt = idxToT(fi, cd.bars, cd.tfMs), rp = Math.max(1e-10, host.yToPrice(y, cd.g, cd.bounds));
    if (noMag || st.magnet === 0) return { t: Math.round(rt), p: rp };
    const c = cd.bars[clamp(Math.round(fi), 0, cd.bars.length-1)];
    let bp = rp, bd = Infinity; for (const v of [c.o,c.h,c.l,c.c]) { const d = Math.abs(host.priceToY(v, cd.g, cd.bounds) - y); if (d < bd) { bd = d; bp = v; } }
    return (st.magnet === 2 || bd <= 22) ? { t: c.t, p: bp } : { t: Math.round(rt), p: rp };
  }

  function clipLine(x0,y0,dx,dy,t0,t1,L,T,R,B) {
    for (const [p,q] of [[-dx,x0-L],[dx,R-x0],[-dy,y0-T],[dy,B-y0]]) {
      if (Math.abs(p)<1e-9) { if (q<0) return null; }
      else { const r=q/p; if (p<0) { if (r>t1) return null; if (r>t0) t0=r; } else { if (r<t0) return null; if (r<t1) t1=r; } }
    }
    return [x0+t0*dx, y0+t0*dy, x0+t1*dx, y0+t1*dy];
  }
  function chanOffP(pts) {
    if (pts.length < 3 || Math.abs(pts[1].t - pts[0].t) < 1) return 0;
    const f = clamp((pts[2].t - pts[0].t)/(pts[1].t - pts[0].t), -2, 3);
    return pts[2].p - (pts[0].p + (pts[1].p - pts[0].p)*f);
  }
  const distSeg = (px,py,x1,y1,x2,y2) => { const dx=x2-x1, dy=y2-y1, l=dx*dx+dy*dy, t=l?clamp(((px-x1)*dx+(py-y1)*dy)/l,0,1):0; return Math.hypot(px-(x1+t*dx),py-(y1+t*dy)); };
  const rrPath = (ctx,x,y,w,h,r) => { ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(x,y,w,h,Math.min(r,Math.abs(w)/2,Math.abs(h)/2)); else ctx.rect(x,y,w,h); };
  function pill(ctx,txt,x,y,bg,fg,bd,font="600 11px Inter,sans-serif",al="left") {
    ctx.save(); ctx.font=font; const tw=ctx.measureText(txt).width;
    const fm=/^(?:\d{3}\s+)?(\d+(?:\.\d+)?)px/.exec(font); const h=Math.max(17, Math.round((fm ? parseFloat(fm[1]) : 10) + 7));
    const bx = Math.round(al==="center"?x-(tw+12)/2:(al==="right"?x-tw-12:x)), by = Math.round(y-h/2);
    ctx.fillStyle=bg; rrPath(ctx,bx,by,tw+12,h,4); ctx.fill();
    if (bd) { ctx.strokeStyle=bd; ctx.lineWidth=1; ctx.stroke(); }
    ctx.fillStyle=fg; ctx.textAlign="left"; ctx.textBaseline="middle"; ctx.fillText(txt,bx+6,by+h/2+0.5); ctx.restore();
  }
  function arrowHd(ctx,x1,y1,x2,y2,col,sz=9) {
    const a=Math.atan2(y2-y1,x2-x1); ctx.save(); ctx.fillStyle=col; ctx.beginPath();
    ctx.moveTo(x2,y2); ctx.lineTo(x2-sz*Math.cos(a-.42),y2-sz*Math.sin(a-.42)); ctx.lineTo(x2-sz*Math.cos(a+.42),y2-sz*Math.sin(a+.42));
    ctx.closePath(); ctx.fill(); ctx.restore();
  }

  const fontSizeOf = d => {
    const fs = Number(d && d.fontSize);
    return Number.isFinite(fs) && fs >= 8 ? clamp(fs, 8, 96) : 14;
  };
  function mkDrawing(type, pts, ex={}) {
    const d = { id:"d_"+Math.random().toString(36).slice(2,10), type, points:pts.map(p=>({t:Math.round(p.t),p:Number(p.p)})), color:ex.color||colorFor(type), lineWidth:ex.lineWidth||(type==="highlighter"?14:st.defaultWidth), lineStyle:ex.lineStyle||"solid", extend:ex.extend||"none", locked:false, auto:!!ex.auto, text:ex.text||"", label:ex.label||"", sym:ex.sym||"" };
    if (TEXT_TYPES.has(type)) d.fontSize = clamp(Number(ex.fontSize ?? st.fontSize) || 14, 8, 96);
    return d;
  }

  function getHandles(d, cd) {
    const p=d.points; if (!p.length || d.type==="brush" || d.type==="highlighter" || d.type==="hline") return [];
    if (BOX4.has(d.type) && p.length>=2) {
      const t0=Math.min(p[0].t,p[1].t), t1=Math.max(p[0].t,p[1].t), lo=Math.min(p[0].p,p[1].p), hi=Math.max(p[0].p,p[1].p);
      return [{idx:0,...ptToXY({t:t0,p:hi},cd)},{idx:1,...ptToXY({t:t1,p:hi},cd)},{idx:2,...ptToXY({t:t1,p:lo},cd)},{idx:3,...ptToXY({t:t0,p:lo},cd)}];
    }
    if (d.type==="channel" && p.length>=3) {
      const off=chanOffP(p); return [{idx:0,...ptToXY(p[0],cd)},{idx:1,...ptToXY(p[1],cd)},{idx:2,...ptToXY({t:(p[0].t+p[1].t)/2,p:(p[0].p+p[1].p)/2+off},cd)}];
    }
    if ((d.type==="longPos"||d.type==="shortPos") && p.length>=3) return [{idx:0,...ptToXY(p[0],cd)},{idx:1,...ptToXY(p[1],cd)},{idx:2,...ptToXY(p[2],cd)},{idx:3,...ptToXY({t:p[1].t,p:p[0].p},cd)}];
    if (TEXT_TYPES.has(d.type) && p.length) {
      const anchor = ptToXY(p[0], cd), fs = fontSizeOf(d);
      const txt = d.type === "priceNote" ? `${fmtP(p[0].p)}${d.text ? " · " + d.text : ""}` : (d.text || (d.type === "callout" ? "Callout" : "Note"));
      const tw = Math.max(18, txt.length * fs * 0.56);
      return [{ idx: 0, ...anchor }, { idx: 4, x: anchor.x + tw + 12, y: anchor.y - fs / 2, fontHandle: true }];
    }
    return p.map((pt,idx)=>({idx,...ptToXY(pt,cd)}));
  }

  function renderOne(ctx, d, cd, isSel, isHov, axisTags) {
    if (isLightTheme() && TEXT_TYPES.has(d.type) && isNearWhite(d.color)) d = { ...d, color: inkDefault() };
    const g=cd.g, pts=d.points.map(p=>ptToXY(p,cd)); if (!pts.length) return;
    const extR=d.extend==="right"||d.extend==="both", extL=d.extend==="both";
    ctx.save(); ctx.strokeStyle=d.color; ctx.fillStyle=d.color; ctx.lineWidth=d.lineWidth||1.6;
    ctx.setLineDash(d.lineStyle==="dashed"?[6,4]:d.lineStyle==="dotted"?[2,3]:[]);

    switch (d.type) {
      case "trendline": case "ray": {
        if (pts.length<2) break;
        const s=clipLine(pts[0].x,pts[0].y,pts[1].x-pts[0].x,pts[1].y-pts[0].y,extL?-1e5:0,(d.type==="ray"||extR)?1e5:1,g.L,g.T,g.pr,g.pB);
        if (s) { ctx.beginPath(); ctx.moveTo(s[0],s[1]); ctx.lineTo(s[2],s[3]); ctx.stroke(); } break;
      }
      case "hline":
        if (pts[0].y<g.T-2||pts[0].y>g.pB+2) break;
        ctx.beginPath(); ctx.moveTo(g.L,pts[0].y); ctx.lineTo(g.pr,pts[0].y); ctx.stroke(); ctx.setLineDash([]);
        if (d.label) pill(ctx,d.label,g.L+8,pts[0].y-10,hexA(d.color,.22),"#f4f5f8",hexA(d.color,.55));
        axisTags.push({y:pts[0].y,text:fmtP(pts[0].p),color:d.color}); break;
      case "hray":
        if (pts[0].y<g.T-2||pts[0].y>g.pB+2) break;
        ctx.beginPath(); ctx.moveTo(clamp(pts[0].x,g.L,g.pr),pts[0].y); ctx.lineTo(g.pr,pts[0].y); ctx.stroke(); ctx.setLineDash([]);
        if (d.label) pill(ctx,`${d.label} · ${fmtP(pts[0].p)}`,clamp(pts[0].x+6,g.L+8,g.pr-145),pts[0].y-10,"rgba(14,16,19,.88)","#f4f5f8",hexA(d.color,.6),"600 11px Inter,sans-serif");
        else axisTags.push({y:pts[0].y,text:fmtP(pts[0].p),color:d.color}); break;
      case "vline":
        ctx.beginPath(); ctx.moveTo(pts[0].x,g.T); ctx.lineTo(pts[0].x,g.pB); ctx.stroke();
        pill(ctx,fmtDate(pts[0].t),clamp(pts[0].x+4,g.L+4,g.pr-92),g.T+14,hexA(d.color,.28),"#f4f5f8",d.color); break;
      case "channel": {
        if (pts.length<2) break;
        const p0=pts[0], p1=pts[1], dx=p1.x-p0.x, dy=p1.y-p0.y, t0=extL?-1e5:0, t1=extR?1e5:1;
        if (pts.length<3) { const s=clipLine(p0.x,p0.y,dx,dy,t0,t1,g.L,g.T,g.pr,g.pB); if (s){ctx.beginPath();ctx.moveTo(s[0],s[1]);ctx.lineTo(s[2],s[3]);ctx.stroke();} break; }
        let q0, q1;
        if (Math.abs(d.points[1].t-d.points[0].t)<1||Math.abs(dx)<6) { const ox=pts[2].x-p0.x; q0={x:p0.x+ox,y:p0.y}; q1={x:p1.x+ox,y:p1.y}; }
        else { const off=chanOffP(d.points); q0=ptToXY({t:d.points[0].t,p:d.points[0].p+off},cd); q1=ptToXY({t:d.points[1].t,p:d.points[1].p+off},cd); }
        const sA=clipLine(p0.x,p0.y,dx,dy,t0,t1,g.L,g.T,g.pr,g.pB), sB=clipLine(q0.x,q0.y,q1.x-q0.x,q1.y-q0.y,t0,t1,g.L,g.T,g.pr,g.pB);
        const sM=clipLine((p0.x+q0.x)/2,(p0.y+q0.y)/2,dx,dy,t0,t1,g.L,g.T,g.pr,g.pB);
        if (sA&&sB) { ctx.fillStyle=hexA(d.color,.11); ctx.beginPath(); ctx.moveTo(sA[0],sA[1]); ctx.lineTo(sA[2],sA[3]); ctx.lineTo(sB[2],sB[3]); ctx.lineTo(sB[0],sB[1]); ctx.closePath(); ctx.fill(); }
        if (sA) { ctx.beginPath(); ctx.moveTo(sA[0],sA[1]); ctx.lineTo(sA[2],sA[3]); ctx.stroke(); }
        if (sB) { ctx.beginPath(); ctx.moveTo(sB[0],sB[1]); ctx.lineTo(sB[2],sB[3]); ctx.stroke(); }
        if (sM) { ctx.save(); ctx.setLineDash([4,4]); ctx.strokeStyle=hexA(d.color,.65); ctx.lineWidth=1; ctx.beginPath(); ctx.moveTo(sM[0],sM[1]); ctx.lineTo(sM[2],sM[3]); ctx.stroke(); ctx.restore(); }
        break;
      }
      case "fibRetrace": {
        if (pts.length<2) break;
        const x1=Math.min(pts[0].x,pts[1].x), x2=extR?g.pr:Math.max(x1+72,Math.max(pts[0].x,pts[1].x)), pA=pts[0].p, pB=pts[1].p;
        const y618=host.priceToY(pB+(pA-pB)*0.618,g,cd.bounds), y65=host.priceToY(pB+(pA-pB)*0.65,g,cd.bounds);
        ctx.fillStyle="rgba(240,181,74,0.16)"; ctx.fillRect(x1,Math.min(y618,y65),x2-x1,Math.abs(y65-y618));
        ctx.save(); ctx.strokeStyle="rgba(148,163,184,0.45)"; ctx.lineWidth=1; ctx.setLineDash([4,4]); ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); ctx.lineTo(pts[1].x,pts[1].y); ctx.stroke(); ctx.restore();
        ctx.setLineDash([]); ctx.font="600 11px ui-monospace,monospace"; ctx.textAlign="left"; ctx.textBaseline="bottom";
        for (const [r,c] of [[0,"#868c9b"],[0.236,"#e8585f"],[0.382,"#f0b54a"],[0.5,"#2fbb88"],[0.618,"#f0b54a"],[0.65,"#f0b54a"],[0.786,"#22c7dd"],[1,"#868c9b"],[1.618,"#b0a4f5"]]) {
          const lp=pB+(pA-pB)*r, ly=host.priceToY(lp,g,cd.bounds); if (ly<g.T-8||ly>g.pB+8) continue;
          ctx.strokeStyle=c; ctx.lineWidth=(r===0.5||r===0.618)?1.5:1; ctx.beginPath(); ctx.moveTo(x1,ly); ctx.lineTo(x2,ly); ctx.stroke();
          ctx.fillStyle=c; ctx.fillText(r===0.618?`0.618 GP (${fmtP(lp)})`:`${r} (${fmtP(lp)})`,Math.max(g.L+4,x1+4),ly-2);
        } break;
      }
      case "fibExt": {
        if (pts.length<2) break;
        ctx.save(); ctx.strokeStyle=hexA(d.color,.55); ctx.setLineDash([4,4]); ctx.lineWidth=1; ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); pts.slice(1).forEach(p=>ctx.lineTo(p.x,p.y)); ctx.stroke(); ctx.restore();
        if (pts.length>=3) {
          const ab=pts[1].p-pts[0].p, x1=pts[2].x, x2=extR?g.pr:Math.min(g.pr,x1+Math.max(115,Math.abs(pts[1].x-pts[0].x)));
          ctx.setLineDash([]); ctx.font="600 11px ui-monospace,monospace"; ctx.textAlign="left"; ctx.textBaseline="bottom";
          for (const r of [0,0.618,1,1.272,1.618,2.618]) {
            const lp=pts[2].p+ab*r, ly=host.priceToY(lp,g,cd.bounds); if (ly<g.T-8||ly>g.pB+8) continue;
            ctx.strokeStyle=r===1.618?"#b0a4f5":d.color; ctx.lineWidth=(r===1||r===1.618)?1.5:1;
            ctx.beginPath(); ctx.moveTo(x1,ly); ctx.lineTo(x2,ly); ctx.stroke(); ctx.fillStyle="#e2e8f0"; ctx.fillText(`${r} (${fmtP(lp)})`,x1+4,ly-2);
          }
        } break;
      }
      case "rangeEQ": case "orderBlock": case "fvg": case "rect": {
        if (pts.length<2) break;
        const x1=Math.min(pts[0].x,pts[1].x), x2=extR?g.pr:Math.max(pts[0].x,pts[1].x), y=Math.min(pts[0].y,pts[1].y), w=Math.max(2,x2-x1), h=Math.max(2,Math.abs(pts[1].y-pts[0].y));
        ctx.fillStyle=hexA(d.color,d.type==="orderBlock"?0.18:d.type==="fvg"?0.16:0.11); ctx.fillRect(x1,y,w,h); ctx.strokeRect(x1,y,w,h);
        if (d.type!=="rect") {
          ctx.save(); ctx.setLineDash([4,4]); ctx.lineWidth=1; ctx.beginPath(); ctx.moveTo(x1,y+h/2); ctx.lineTo(x1+w,y+h/2); ctx.stroke(); ctx.restore();
          const lb=d.label||(d.type==="fvg"?"FVG · 50% CE":d.type==="orderBlock"?"OB / S&D":"EQ 0.5");
          pill(ctx,lb,w>=65?x1+5:x1,w>=65&&h>=18?(d.type==="rangeEQ"?y+h/2-10:y+10):y-10,"rgba(14,16,19,.78)",d.color,null,"700 11px Inter,sans-serif");
        } break;
      }
      case "circle":
        if (pts.length<2) break;
        ctx.fillStyle=hexA(d.color,.12); ctx.beginPath(); ctx.arc(pts[0].x,pts[0].y,Math.max(4,Math.hypot(pts[1].x-pts[0].x,pts[1].y-pts[0].y)),0,Math.PI*2); ctx.fill(); ctx.stroke(); break;
      case "xabcd": case "abcd": case "hs": case "elliott": {
        const lbs = d.type==="xabcd"?["X","A","B","C","D"]:d.type==="abcd"?["A","B","C","D"]:d.type==="hs"?["LS","N1","H","N2","RS","BRK","TGT"]:["1","2","3","4","5"];
        if (d.type==="xabcd"&&pts.length>=3) {
          ctx.fillStyle=hexA(d.color,.1); ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); ctx.lineTo(pts[1].x,pts[1].y); ctx.lineTo(pts[2].x,pts[2].y); ctx.closePath(); ctx.fill();
          if (pts.length>=5) { ctx.beginPath(); ctx.moveTo(pts[2].x,pts[2].y); ctx.lineTo(pts[3].x,pts[3].y); ctx.lineTo(pts[4].x,pts[4].y); ctx.closePath(); ctx.fill(); }
        }
        ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); pts.slice(1).forEach(p=>ctx.lineTo(p.x,p.y)); ctx.stroke();
        if (d.type==="xabcd"||d.type==="abcd") {
          const rat=(a,b,r)=>{ const len=Math.hypot(b.x-a.x,b.y-a.y)||1; pill(ctx,r.toFixed(3),(a.x+b.x)/2-(b.y-a.y)/len*16,(a.y+b.y)/2+(b.x-a.x)/len*16,"rgba(14,16,19,.86)","#f1f3f7",hexA(d.color,.45),"600 11px ui-monospace,monospace","center"); };
          const o=d.type==="xabcd"?0:-1;
          if (o===0&&pts.length>=3) rat(pts[0],pts[2],Math.abs(pts[2].p-pts[1].p)/(Math.abs(pts[1].p-pts[0].p)||1e-9));
          if (pts.length>=4+o) rat(pts[1+o],pts[3+o],Math.abs(pts[3+o].p-pts[2+o].p)/(Math.abs(pts[2+o].p-pts[1+o].p)||1e-9));
          if (pts.length>=5+o) rat(pts[2+o],pts[4+o],Math.abs(pts[4+o].p-pts[3+o].p)/(Math.abs(pts[3+o].p-pts[2+o].p)||1e-9));
        }
        pts.forEach((p,i)=>{ ctx.setLineDash([]); ctx.beginPath(); ctx.arc(p.x,p.y,3.5,0,Math.PI*2); ctx.fillStyle=d.color; ctx.fill(); pill(ctx,lbs[i]||String(i+1),p.x,p.y-16,"#14171c","#f1f3f7",d.color,"700 11px Inter,sans-serif","center"); });
        break;
      }
      case "longPos": case "shortPos": {
        if (pts.length<3) break;
        const isL=d.type==="longPos", x1=pts[0].x, x2=Math.max(x1+24,pts[1].x), w=x2-x1, yE=pts[0].y, yTP=pts[1].y, ySL=pts[2].y;
        ctx.fillStyle="rgba(47,187,136,.21)"; ctx.fillRect(x1,Math.min(yE,yTP),w,Math.abs(yTP-yE));
        ctx.strokeStyle="rgba(47,187,136,.72)"; ctx.lineWidth=1; ctx.strokeRect(x1,Math.min(yE,yTP),w,Math.abs(yTP-yE));
        ctx.fillStyle="rgba(232,88,95,.21)"; ctx.fillRect(x1,Math.min(yE,ySL),w,Math.abs(ySL-yE));
        ctx.strokeStyle="rgba(232,88,95,.72)"; ctx.strokeRect(x1,Math.min(yE,ySL),w,Math.abs(ySL-yE));
        ctx.strokeStyle="#f1f3f7"; ctx.lineWidth=1.2; ctx.beginPath(); ctx.moveTo(x1,yE); ctx.lineTo(x2,yE); ctx.stroke();
        const rw=Math.abs(pts[1].p-pts[0].p), rk=Math.abs(pts[0].p-pts[2].p)||1e-9;
        pill(ctx,`${isL?"LONG":"SHORT"} · R:R ${(rw/rk).toFixed(2)}`,x1+6,yE,"rgba(14,16,19,.9)","#f4f5f8","#64748b","700 11px Inter,sans-serif");
        if (Math.abs(yTP-yE)>=22) pill(ctx,`TP ${fmtP(pts[1].p)} (+${(rw/pts[0].p*100).toFixed(2)}%)`,x1+6,(yE+yTP)/2,"rgba(47,187,136,.28)","#a7f3d0",null,"600 11px ui-monospace,monospace");
        if (Math.abs(ySL-yE)>=22) pill(ctx,`SL ${fmtP(pts[2].p)} (-${(rk/pts[0].p*100).toFixed(2)}%)`,x1+6,(yE+ySL)/2,"rgba(232,88,95,.28)","#fecdd3",null,"600 11px ui-monospace,monospace");
        break;
      }
      case "priceRange": case "datePriceRange": case "dateRange": {
        if (pts.length<2) break;
        const x1=Math.min(pts[0].x,pts[1].x), x2=Math.max(pts[0].x,pts[1].x), y1=d.type==="dateRange"?g.T+14:Math.min(pts[0].y,pts[1].y), y2=d.type==="dateRange"?g.pB-14:Math.max(pts[0].y,pts[1].y);
        const up=pts[1].p>=pts[0].p, col=d.type==="dateRange"?"#5b9bff":(up?"#2fbb88":"#e8585f");
        ctx.fillStyle=hexA(col,.13); ctx.fillRect(x1,y1,Math.max(24,x2-x1),y2-y1); ctx.strokeStyle=col; ctx.strokeRect(x1,y1,Math.max(24,x2-x1),y2-y1);
        const bs=Math.round(Math.abs(tToIdx(pts[1].t,cd.bars,cd.tfMs)-tToIdx(pts[0].t,cd.bars,cd.tfMs)));
        pill(ctx,d.type==="priceRange"?fmtDelta(pts[0].p,pts[1].p):d.type==="dateRange"?`${bs} bars · ${fmtDur(pts[0].t,pts[1].t)}`:`${fmtDelta(pts[0].p,pts[1].p)} | ${bs}b (${fmtDur(pts[0].t,pts[1].t)})`,x1+4,up?y1-12:y2+12,"rgba(14,16,19,.9)","#f4f5f8",col,"600 11px ui-monospace,monospace");
        break;
      }
      case "payoff": {
        if (pts.length<2) break;
        const beY=pts[0].y, up=pts[1].p>=pts[0].p, col=up?"#2fbb88":"#e8585f";
        ctx.save(); ctx.setLineDash([4,4]); ctx.strokeStyle="#868c9b"; ctx.beginPath(); ctx.moveTo(pts[0].x-28,beY); ctx.lineTo(pts[1].x,beY); ctx.stroke(); ctx.restore();
        ctx.strokeStyle=col; ctx.lineWidth=2.2; ctx.beginPath(); ctx.moveTo(pts[0].x-28,beY+(up?16:-16)); ctx.lineTo(pts[0].x,beY+(up?16:-16)); ctx.lineTo(pts[1].x,pts[1].y); ctx.stroke();
        pill(ctx,`BE ${fmtP(pts[0].p)} → ${fmtDelta(pts[0].p,pts[1].p)}`,pts[0].x+4,pts[1].y-12,"rgba(14,16,19,.9)","#f4f5f8",col,"600 11px ui-monospace,monospace"); break;
      }
      case "brush": case "highlighter":
        if (pts.length<2) break;
        ctx.lineCap=ctx.lineJoin="round"; ctx.strokeStyle=d.type==="highlighter"?hexA(d.color,.34):d.color;
        ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); for (let i=1;i<pts.length;i++) ctx.lineTo(pts[i].x,pts[i].y); ctx.stroke(); break;
      case "path":
        if (pts.length<2) break; ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); for (let i=1;i<pts.length;i++) ctx.lineTo(pts[i].x,pts[i].y); ctx.stroke();
        arrowHd(ctx,pts[pts.length-2].x,pts[pts.length-2].y,pts[pts.length-1].x,pts[pts.length-1].y,d.color,8); break;
      case "arrow":
        if (pts.length<2) break; ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); ctx.lineTo(pts[1].x,pts[1].y); ctx.stroke();
        arrowHd(ctx,pts[0].x,pts[0].y,pts[1].x,pts[1].y,d.color,10); break;
      case "text":
        ctx.setLineDash([]); ctx.font=`600 ${fontSizeOf(d)}px Inter,sans-serif`; ctx.fillStyle=d.color; ctx.textAlign="left"; ctx.textBaseline="middle"; ctx.fillText(d.text||"Note",pts[0].x,pts[0].y); break;
      case "callout": {
        const fs = fontSizeOf(d);
        ctx.setLineDash([]); ctx.beginPath(); ctx.moveTo(pts[0].x,pts[0].y); ctx.lineTo(pts[0].x+14,pts[0].y-11); ctx.stroke();
        ctx.beginPath(); ctx.arc(pts[0].x,pts[0].y,3,0,Math.PI*2); ctx.fill(); pill(ctx,d.text||"Callout",pts[0].x+10,pts[0].y-18,"rgba(20,23,28,.95)","#f1f3f7",d.color,`600 ${fs}px Inter,sans-serif`); break;
      }
      case "priceNote": {
        const fs = fontSizeOf(d);
        ctx.setLineDash([]); ctx.beginPath(); ctx.arc(pts[0].x,pts[0].y,3.5,0,Math.PI*2); ctx.fill(); pill(ctx,`${fmtP(pts[0].p)}${d.text?" · "+d.text:""}`,pts[0].x+8,pts[0].y,"rgba(14,16,19,.9)","#f4f5f8",d.color,`600 ${Math.max(10, fs*0.85)}px ui-monospace,monospace`); break;
      }
      case "marker":
        ctx.setLineDash([]); ctx.font="18px system-ui"; ctx.textAlign="center"; ctx.textBaseline="middle"; ctx.fillText(d.sym||"▲",pts[0].x,pts[0].y);
        if (d.label) pill(ctx,d.label,pts[0].x,pts[0].y+18,"rgba(14,16,19,.9)","#f4f5f8","#475569","700 11px Inter,sans-serif","center"); break;
    }

    if (isSel || isHov) {
      ctx.setLineDash([]);
      for (const h of getHandles(d, cd)) {
        ctx.beginPath(); ctx.arc(h.x, h.y, isSel?5.2:4, 0, Math.PI*2); ctx.fillStyle="#0e1013"; ctx.fill();
        ctx.lineWidth=2; ctx.strokeStyle = d.locked?"#e8585f":(h.fontHandle?"#5b9bff":(h.idx===3&&(d.type==="longPos"||d.type==="shortPos")?"#f0b54a":"#ffffff")); ctx.stroke();
        if (h.fontHandle && isSel) { ctx.font="700 11px Inter,sans-serif"; ctx.fillStyle="#5b9bff"; ctx.textAlign="center"; ctx.fillText("↕", h.x, h.y - 8); }
      }
    }
    ctx.restore();
  }

  function hitTest(d, x, y, cd, tol=9) {
    const g=cd.g, pts=d.points.map(p=>ptToXY(p,cd)); if (!pts.length) return {hit:false,handle:-1};
    for (const h of getHandles(d,cd)) if (Math.hypot(x-h.x,y-h.y)<=tol+1) return {hit:true,handle:h.idx};
    const extR=d.extend==="right"||d.extend==="both", extL=d.extend==="both";
    switch (d.type) {
      case "hline": return {hit:Math.abs(y-pts[0].y)<=tol,handle:-1};
      case "hray": return {hit:x>=pts[0].x-6&&Math.abs(y-pts[0].y)<=tol,handle:-1};
      case "vline": return {hit:Math.abs(x-pts[0].x)<=tol,handle:-1};
      case "trendline": case "ray": { const s=pts.length>=2&&clipLine(pts[0].x,pts[0].y,pts[1].x-pts[0].x,pts[1].y-pts[0].y,extL?-1e5:0,(d.type==="ray"||extR)?1e5:1,g.L,g.T,g.pr,g.pB); return {hit:!!s&&distSeg(x,y,s[0],s[1],s[2],s[3])<=tol,handle:-1}; }
      case "arrow": case "payoff": return {hit:pts.length>=2&&distSeg(x,y,pts[0].x,pts[0].y,pts[1].x,pts[1].y)<=tol,handle:-1};
      case "channel": {
        if (pts.length<2) return {hit:false,handle:-1};
        const sA=clipLine(pts[0].x,pts[0].y,pts[1].x-pts[0].x,pts[1].y-pts[0].y,extL?-1e5:0,extR?1e5:1,g.L,g.T,g.pr,g.pB);
        if (sA&&distSeg(x,y,sA[0],sA[1],sA[2],sA[3])<=tol) return {hit:true,handle:-1};
        if (pts.length>=3) {
          const off=chanOffP(d.points), q0=ptToXY({t:d.points[0].t,p:d.points[0].p+off},cd), q1=ptToXY({t:d.points[1].t,p:d.points[1].p+off},cd);
          const sB=clipLine(q0.x,q0.y,q1.x-q0.x,q1.y-q0.y,extL?-1e5:0,extR?1e5:1,g.L,g.T,g.pr,g.pB);
          if (sB&&distSeg(x,y,sB[0],sB[1],sB[2],sB[3])<=tol) return {hit:true,handle:-1};
          if (sA&&sB) {
            const f=clamp((x-pts[0].x)/(pts[1].x-pts[0].x||1),0,1), bY=pts[0].y+(pts[1].y-pts[0].y)*f, rY=q0.y+(q1.y-q0.y)*f;
            if (x>=Math.min(sA[0],sA[2],sB[0],sB[2])&&x<=Math.max(sA[0],sA[2],sB[0],sB[2])&&y>=Math.min(bY,rY)-tol&&y<=Math.max(bY,rY)+tol) return {hit:true,handle:-1};
          }
        } return {hit:false,handle:-1};
      }
      case "fibRetrace": case "rect": case "rangeEQ": case "orderBlock": case "fvg": case "priceRange": case "datePriceRange":
        return {hit:pts.length>=2&&x>=Math.min(pts[0].x,pts[1].x)-6&&x<=(extR?g.pr:Math.max(pts[0].x,pts[1].x))+6&&y>=Math.min(pts[0].y,pts[1].y)-6&&y<=Math.max(pts[0].y,pts[1].y)+6,handle:-1};
      case "dateRange": return {hit:pts.length>=2&&x>=Math.min(pts[0].x,pts[1].x)-5&&x<=Math.max(pts[0].x,pts[1].x)+5&&y>=g.T&&y<=g.pB,handle:-1};
      case "longPos": case "shortPos":
        return {hit:pts.length>=3&&x>=pts[0].x-5&&x<=Math.max(pts[0].x+24,pts[1].x)+5&&y>=Math.min(pts[0].y,pts[1].y,pts[2].y)-5&&y<=Math.max(pts[0].y,pts[1].y,pts[2].y)+5,handle:-1};
      case "circle": return {hit:pts.length>=2&&Math.hypot(x-pts[0].x,y-pts[0].y)<=Math.max(6,Math.hypot(pts[1].x-pts[0].x,pts[1].y-pts[0].y))+tol,handle:-1};
      case "brush": case "highlighter": case "path": case "xabcd": case "abcd": case "hs": case "elliott": case "fibExt":
        for (let i=1;i<pts.length;i++) if (distSeg(x,y,pts[i-1].x,pts[i-1].y,pts[i].x,pts[i].y)<=tol+2) return {hit:true,handle:-1}; return {hit:false,handle:-1};
      default: return {hit:Math.hypot(x-pts[0].x,y-pts[0].y)<=28,handle:-1};
    }
  }

  function runSmartAutoTA() {
    const cd = getCtx(); if (!cd) return;
    const { bars, tfMs, g } = cd;
    const i0 = Math.max(2, Math.floor(host.xToIdx(g.L, g))), i1 = Math.min(bars.length-1, Math.ceil(host.xToIdx(g.pr, g)));
    if (i1 - i0 < 8) return say("Zoom out to scan view");
    let hiI=i0, hiP=-Infinity, loI=i0, loP=Infinity;
    for (let i=i0; i<=i1; i++) { if (bars[i].h>hiP){hiP=bars[i].h;hiI=i;} if (bars[i].l<loP){loP=bars[i].l;loI=i;} }
    pushHist(); st.drawings = st.drawings.filter(d => !d.auto);
    const add = [
      mkDrawing("hray",[{t:bars[hiI].t,p:hiP}],{color:"#e8585f",lineStyle:"dashed",label:"BSL High",auto:true}),
      mkDrawing("hray",[{t:bars[loI].t,p:loP}],{color:"#2fbb88",lineStyle:"dashed",label:"SSL Low",auto:true}),
      mkDrawing("hray",[{t:bars[Math.min(hiI,loI)].t,p:(hiP+loP)/2}],{color:"#94a3b8",lineStyle:"dotted",label:"EQ 0.50",auto:true}),
      mkDrawing("orderBlock",[{t:bars[Math.min(hiI,loI)].t,p:hiI>loI?hiP-(hiP-loP)*0.618:loP+(hiP-loP)*0.618},{t:bars[i1].t+tfMs*6,p:hiI>loI?hiP-(hiP-loP)*0.65:loP+(hiP-loP)*0.65}],{color:"#f0b54a",label:"GOLDEN POCKET",auto:true}),
    ];
    let fc = 0;
    for (let i=i1; i>=i0+2 && fc<3; i--) {
      if (bars[i].l > bars[i-2].h && (bars[i].l-bars[i-2].h)/bars[i].c > 0.0018) {
        let eT = bars[Math.min(i1, i+12)].t + tfMs*2;
        for (let j=i+1; j<=i1; j++) if (bars[j].l <= bars[i-2].h) { eT = bars[j].t; break; }
        add.push(mkDrawing("fvg",[{t:bars[i-2].t,p:bars[i].l},{t:eT,p:bars[i-2].h}],{color:"#2fbb88",label:"Bull FVG",auto:true})); fc++;
      } else if (bars[i].h < bars[i-2].l && (bars[i-2].l-bars[i].h)/bars[i].c > 0.0018) {
        let eT = bars[Math.min(i1, i+12)].t + tfMs*2;
        for (let j=i+1; j<=i1; j++) if (bars[j].h >= bars[i-2].l) { eT = bars[j].t; break; }
        add.push(mkDrawing("fvg",[{t:bars[i-2].t,p:bars[i-2].l},{t:eT,p:bars[i].h}],{color:"#e8585f",label:"Bear FVG",auto:true})); fc++;
      }
    }
    st.drawings.push(...add); saveLocal(); renderRail(); host.requestPaint(true);
    say(`Auto TA: ${add.length} levels (${fc} FVGs)`);
  }

  function renderOverlay(ctx, g) {
    lastG = g; const cd = getCtx(); if (!cd) return;
    const axisTags = [];
    ctx.save(); ctx.beginPath(); ctx.rect(g.L, g.T, g.pr - g.L, g.pB - g.T); ctx.clip();
    if (!st.hideAll) {
      for (const d of st.drawings) renderOne(ctx, d, cd, d.id===st.selectedId, d.id===st.hoveredId, axisTags);
      if (st.draft) renderOne(ctx, st.draft, cd, true, false, axisTags);
    }
    if (st.measure?.p1 && st.measure?.p2) {
      const a=ptToXY(st.measure.p1,cd), b=ptToXY(st.measure.p2,cd), up=st.measure.p2.p>=st.measure.p1.p, col=up?"#5b9bff":"#e8585f";
      ctx.fillStyle=hexA(col,.16); ctx.fillRect(Math.min(a.x,b.x),Math.min(a.y,b.y),Math.abs(b.x-a.x),Math.abs(b.y-a.y));
      ctx.strokeStyle=col; ctx.lineWidth=1.2; ctx.strokeRect(Math.min(a.x,b.x),Math.min(a.y,b.y),Math.abs(b.x-a.x),Math.abs(b.y-a.y));
      const bn=Math.round(Math.abs(tToIdx(st.measure.p2.t,cd.bars,cd.tfMs)-tToIdx(st.measure.p1.t,cd.bars,cd.tfMs)));
      pill(ctx,`${fmtDelta(st.measure.p1.p,st.measure.p2.p)} · ${bn}b (${fmtDur(st.measure.p1.t,st.measure.p2.t)})`,clamp((a.x+b.x)/2,g.L+105,g.pr-105),up?Math.min(a.y,b.y)-14:Math.max(a.y,b.y)+14,col,"#fff",null,"700 11px ui-monospace,monospace","center");
    }
    if (st.zoomBox) { const z=st.zoomBox; ctx.fillStyle="rgba(91,155,255,.18)"; ctx.strokeStyle="#5b9bff"; ctx.lineWidth=1; ctx.fillRect(Math.min(z.x1,z.x2),Math.min(z.y1,z.y2),Math.abs(z.x2-z.x1),Math.abs(z.y2-z.y1)); ctx.strokeRect(Math.min(z.x1,z.x2),Math.min(z.y1,z.y2),Math.abs(z.x2-z.x1),Math.abs(z.y2-z.y1)); }
    ctx.restore();
    for (const tg of axisTags) {
      const ty = clamp(tg.y, g.T+9, g.pB-9); ctx.fillStyle = tg.color;
      rrPath(ctx, g.pr+2, ty-8.5, g.R-5, 17, 5); ctx.fill();
      ctx.fillStyle="#080a0d"; ctx.font="700 11px ui-monospace,monospace"; ctx.textAlign="center"; ctx.textBaseline="middle"; ctx.fillText(tg.text, g.pr+g.R*0.5, ty+0.5);
    }
  }

  function finalizeDraft() {
    if (!st.draft) return; pushHist(); st.drawings.push(st.draft); st.selectedId = st.draft.id; st.draft = null;
    saveLocal(); updateStyleBar(); if (!st.stayInMode) setTool("crosshair"); host.requestPaint(true);
  }
  function openInlineText(type, pt, sx, sy) {
    const g = lastG || host.getLayout();
    inlineInput.style.display = "block"; inlineInput.style.left = clamp(sx,10,Math.max(10,g.pr-185))+"px"; inlineInput.style.top = clamp(sy-14,g.T+4,Math.max(g.T+4,g.pB-40))+"px";
    inlineInput.value = ""; inlineInput.placeholder = type==="priceNote"?"Optional note…":"Type note, Enter…"; setTimeout(()=>inlineInput.focus(),0);
    const done = ok => {
      inlineInput.onkeydown = inlineInput.onblur = null; inlineInput.style.display = "none"; if (!ok) return;
      const v = inlineInput.value.trim(); if (!v && type !== "priceNote") return;
      pushHist(); const d = mkDrawing(type,[pt],{text:v||"Key Level"}); st.drawings.push(d); st.selectedId=d.id;
      saveLocal(); updateStyleBar(); if (!st.stayInMode) setTool("crosshair"); host.requestPaint(true);
    };
    inlineInput.onkeydown = ev => { if (ev.key==="Enter"){ev.preventDefault();done(true);} if (ev.key==="Escape"){ev.preventDefault();done(false);} };
    inlineInput.onblur = () => done(true);
  }

  function handlePointerDown(e, x, y, g) {
    closeFlyout(); const cd = getCtx(); if (!cd || x>=g.pr || y<g.T || y>=g.pB) return false;
    const tol = (e.pointerType && e.pointerType !== "mouse") ? 15 : 9;
    if (st.tool==="zoom") { st.zoomBox={x1:x,y1:y,x2:x,y2:y}; drag={mode:"zoom"}; return true; }
    if (st.tool==="measure") { const p=xyToPt(x,y,cd); if (!st.measure||st.measure.done){st.measure={p1:p,p2:p,done:false};drag={mode:"measure",sx:x,sy:y};} else {st.measure.p2=p;st.measure.done=true;} host.requestPaint(true); return true; }
    if (st.tool==="eraser") {
      if (st.lockAll) { say("Drawings locked"); return true; }
      for (let i=st.drawings.length-1;i>=0;i--) if (!st.drawings[i].locked && hitTest(st.drawings[i],x,y,cd,tol).hit) { pushHist(); if (st.selectedId===st.drawings[i].id) st.selectedId=null; st.drawings.splice(i,1); saveLocal(); updateStyleBar(); host.requestPaint(true); return true; }
      return true;
    }
    if (isCursor(st.tool)) {
      if (!st.hideAll) for (let i=st.drawings.length-1;i>=0;i--) {
        const d=st.drawings[i], h=hitTest(d,x,y,cd,tol);
        if (h.hit) {
          st.selectedId=d.id; updateStyleBar();
          if (!st.lockAll && !d.locked) {
            pushHist();
            if (TEXT_TYPES.has(d.type) && h.handle===4) drag={mode:"font",d,startY:y,startSize:fontSizeOf(d)};
            else drag={mode:h.handle>=0?"handle":"move",d,handle:h.handle,startPt:xyToPt(x,y,cd,true),origPts:d.points.map(p=>({...p})),origOffP:d.type==="channel"?chanOffP(d.points):0};
          }
          else say("Item is locked");
          host.requestPaint(true); return true;
        }
      }
      if (st.selectedId) { st.selectedId=null; updateStyleBar(); host.requestPaint(true); }
      return false;
    }
    if (st.tool==="brush"||st.tool==="highlighter") { st.draft=mkDrawing(st.tool,[xyToPt(x,y,cd,true)]); drag={mode:"brush",lx:x,ly:y}; host.requestPaint(true); return true; }
    if (st.tool==="path") { const p=xyToPt(x,y,cd); if (!st.draft) st.draft=mkDrawing("path",[p,{...p}]); else { st.draft.points[st.draft.points.length-1]=p; st.draft.points.push({...p}); } host.requestPaint(true); return true; }
    if (st.tool==="text"||st.tool==="callout"||st.tool==="priceNote") { openInlineText(st.tool,xyToPt(x,y,cd),x,y); return true; }
    if (st.tool==="marker") { pushHist(); const d=mkDrawing("marker",[xyToPt(x,y,cd)],{sym:st.activeMarker.sym,label:st.activeMarker.label}); st.drawings.push(d); st.selectedId=d.id; saveLocal(); updateStyleBar(); if (!st.stayInMode) setTool("crosshair"); host.requestPaint(true); return true; }
    if (st.tool==="longPos"||st.tool==="shortPos") {
      const p=xyToPt(x,y,cd), isL=st.tool==="longPos", rk=Math.max((cd.bounds.hi-cd.bounds.lo)*0.09,host.getTickSize()*10);
      const tp=isL?p.p+rk*2.2:Math.max(host.getTickSize(),p.p-rk*2.2), sl=isL?Math.max(host.getTickSize(),p.p-rk):p.p+rk;
      pushHist(); const d=mkDrawing(st.tool,[{t:p.t,p:p.p},{t:p.t+cd.tfMs*14,p:tp},{t:p.t+cd.tfMs*14,p:sl}]);
      st.drawings.push(d); st.selectedId=d.id; saveLocal(); updateStyleBar(); if (!st.stayInMode) setTool("crosshair"); host.requestPaint(true); return true;
    }
    const need=TOOL_PTS[st.tool]||2, p=xyToPt(x,y,cd);
    if (!st.draft) { if (need===1) { st.draft=mkDrawing(st.tool,[p]); finalizeDraft(); } else { st.draft=mkDrawing(st.tool,[p,{...p}]); if (need===2) drag={mode:"placeDrag",sx:x,sy:y}; host.requestPaint(true); } }
    else { st.draft.points[st.draft.points.length-1]=p; if (st.draft.points.length>=need) finalizeDraft(); else { st.draft.points.push({...p}); host.requestPaint(true); } }
    return true;
  }

  function handlePointerMove(e, x, y, g) {
    const cd = getCtx(); if (!cd) return false;
    if (drag) {
      if (drag.mode==="brush"&&st.draft) { if (Math.hypot(x-drag.lx,y-drag.ly)>=3&&st.draft.points.length<450) { st.draft.points.push(xyToPt(x,y,cd,true)); drag.lx=x; drag.ly=y; } }
      else if (drag.mode==="zoom"&&st.zoomBox) { st.zoomBox.x2=clamp(x,g.L,g.pr); st.zoomBox.y2=clamp(y,g.T,g.pB); }
      else if (drag.mode==="measure"&&st.measure) st.measure.p2=xyToPt(x,y,cd);
      else if (drag.mode==="placeDrag"&&st.draft) st.draft.points[st.draft.points.length-1]=xyToPt(x,y,cd);
      else if (drag.mode==="font") {
        const fs = clamp(Math.round((drag.startSize + (drag.startY - y) * 0.35) * 2) / 2, 8, 96);
        drag.d.fontSize = fs;
        const fi = document.getElementById("taFontSize"); if (fi) fi.value = String(fs);
      }
      else if (drag.mode==="handle") {
        const d=drag.d, p=xyToPt(x,y,cd), mt=host.getTickSize()*2;
        if (BOX4.has(d.type)) {
          let t0=Math.min(drag.origPts[0].t,drag.origPts[1].t), t1=Math.max(drag.origPts[0].t,drag.origPts[1].t), hi=Math.max(drag.origPts[0].p,drag.origPts[1].p), lo=Math.min(drag.origPts[0].p,drag.origPts[1].p);
          if (drag.handle===0){t0=p.t;hi=p.p;} else if (drag.handle===1){t1=p.t;hi=p.p;} else if (drag.handle===2){t1=p.t;lo=p.p;} else {t0=p.t;lo=p.p;}
          d.points[0]={t:t0,p:hi}; d.points[1]={t:t1,p:lo};
        } else if (d.type==="channel") {
          if (drag.handle<2) { d.points[drag.handle]={t:p.t,p:p.p}; d.points[2]={t:(d.points[0].t+d.points[1].t)/2,p:Math.max(1e-10,(d.points[0].p+d.points[1].p)/2+drag.origOffP)}; }
          else { const mT=(d.points[0].t+d.points[1].t)/2, mP=(d.points[0].p+d.points[1].p)/2; d.points[2]={t:mT,p:Math.max(1e-10,mP+(p.p-mP))}; }
        } else if (d.type==="circle"&&drag.handle===0) {
          const dt=p.t-drag.origPts[0].t, dp=p.p-drag.origPts[0].p; d.points[0]={t:p.t,p:p.p}; d.points[1]={t:drag.origPts[1].t+dt,p:Math.max(1e-10,drag.origPts[1].p+dp)};
        } else if (d.type==="longPos"||d.type==="shortPos") {
          const isL=d.type==="longPos";
          if (drag.handle===0) { d.points[0].t=Math.min(d.points[1].t-cd.tfMs,p.t); d.points[0].p=isL?clamp(p.p,d.points[2].p+mt,d.points[1].p-mt):clamp(p.p,d.points[1].p+mt,d.points[2].p-mt); }
          else if (drag.handle===1) { const rt=Math.max(d.points[0].t+cd.tfMs*2,p.t); d.points[1].t=d.points[2].t=rt; d.points[1].p=isL?Math.max(d.points[0].p+mt,p.p):Math.min(d.points[0].p-mt,p.p); }
          else if (drag.handle===2) { const rt=Math.max(d.points[0].t+cd.tfMs*2,p.t); d.points[1].t=d.points[2].t=rt; d.points[2].p=isL?Math.min(d.points[0].p-mt,p.p):Math.max(d.points[0].p+mt,p.p); }
          else { d.points[1].t=d.points[2].t=Math.max(d.points[0].t+cd.tfMs*2,p.t); }
        } else d.points[drag.handle]={t:p.t,p:p.p};
      } else if (drag.mode==="move") {
        const cur=xyToPt(x,y,cd,true), dt=cur.t-drag.startPt.t, dp=cur.p-drag.startPt.p;
        drag.d.points=drag.origPts.map(op=>({t:Math.round(op.t+dt),p:Math.max(1e-10,op.p+dp)}));
      }
      host.requestPaint(true); return true;
    }
    if (st.draft) { st.draft.points[st.draft.points.length-1]=xyToPt(x,y,cd); host.requestPaint(true); return true; }
    if (st.measure&&!st.measure.done) { st.measure.p2=xyToPt(x,y,cd); host.requestPaint(true); return true; }
    if (!st.hideAll&&isCursor(st.tool)&&x<g.pr&&y>=g.T&&y<g.pB) {
      let hov=null; for (let i=st.drawings.length-1;i>=0;i--) if (hitTest(st.drawings[i],x,y,cd,9).hit){hov=st.drawings[i].id;break;}
      if (hov!==st.hoveredId) { st.hoveredId=hov; host.requestPaint(true); }
    }
    return false;
  }

  function handlePointerUp(e, x, y, g) {
    if (!drag) return false;
    const { mode, sx, sy, d } = drag; drag = null;
    if (mode==="brush") { st.draft?.points.length>=2 ? finalizeDraft() : (st.draft=null); }
    else if (mode==="placeDrag") { if (Math.hypot(x-sx,y-sy)>=8) finalizeDraft(); }
    else if (mode==="measure") { if (Math.hypot(x-sx,y-sy)>=8&&st.measure) st.measure.done=true; }
    else if (mode==="zoom"&&st.zoomBox) {
      const cd=getCtx(), x1=Math.min(st.zoomBox.x1,st.zoomBox.x2), x2=Math.max(st.zoomBox.x1,st.zoomBox.x2);
      if (cd&&x2-x1>16) host.focusTimeRange(idxToT(host.xToIdx(x1,g),cd.bars,cd.tfMs),idxToT(host.xToIdx(x2,g),cd.bars,cd.tfMs),null,null);
      st.zoomBox=null; if (!st.stayInMode) setTool("crosshair");
    } else if (mode==="font") {
      if (d) { saveLocal(); updateStyleBar(); say(`Font size: ${fontSizeOf(d)}px`); }
    } else if (mode==="handle"||mode==="move") {
      if (d&&BOX4.has(d.type)&&d.type!=="priceRange"&&d.type!=="datePriceRange") d.points=[{t:Math.min(d.points[0].t,d.points[1].t),p:Math.max(d.points[0].p,d.points[1].p)},{t:Math.max(d.points[0].t,d.points[1].t),p:Math.min(d.points[0].p,d.points[1].p)}];
      saveLocal();
    }
    host.requestPaint(true); return true;
  }

  function setTool(t) {
    st.tool=t; st.draft=null; if (t!=="measure") st.measure=null;
    if (isCursor(t)) hintEl.classList.remove("show");
    else { hintEl.textContent = t==="marker"?`Marker ${st.activeMarker.sym} ${st.activeMarker.label} · Tap chart`:`${LBLS[t]||t} · Drag or tap points (Esc exits)`; hintEl.classList.add("show"); }
    renderRail(); host?.requestPaint?.(true);
  }
  function renderRail() {
    if (!railEl) return; railEl.replaceChildren();
    for (const g of GROUPS) {
      if (g.divider) { const d=document.createElement("div"); d.className="ta-div"; railEl.appendChild(d); continue; }
      const b=document.createElement("button"); b.className="ta-btn"; b.dataset.gid=g.id; b.title=g.title;
      b.innerHTML=ICONS[g.id==="lockAll"?(st.lockAll?"locked":"unlocked"):g.id==="hideAll"?(st.hideAll?"eyeHidden":"eyeOpen"):g.icon];
      if ((g.type==="tool"||g.type==="emoji")&&(st.tool===st.groupChoice[g.id]||g.items?.some(i=>i.id===st.tool))) b.classList.add("active");
      else if (g.id==="magnet"&&st.magnet===1) b.classList.add("toggle-on");
      else if (g.id==="magnet"&&st.magnet===2) b.classList.add("toggle-strong");
      else if (g.id==="stay"&&st.stayInMode) b.classList.add("toggle-on");
      else if (g.id==="lockAll"&&st.lockAll) b.classList.add("toggle-warn");
      else if (g.id==="hideAll"&&st.hideAll) b.classList.add("toggle-warn");
      else if (g.id==="smart"&&st.drawings.some(d=>d.auto)) b.classList.add("toggle-on");
      const hasM=!!(g.items?.length||g.emojis?.length);
      if (hasM) { const c=document.createElement("span"); c.className="ta-caret"; c.onclick=ev=>{ev.stopPropagation();toggleFlyout(g,b);}; b.appendChild(c); }
      b.onclick=ev=>{
        ev.stopPropagation();
        if (g.id==="magnet"){st.magnet=(st.magnet+1)%3;syncTabControls();renderRail();return say(`Magnet: ${["Off","Weak","OHLC"][st.magnet]}`);}
        if (g.id==="stay"){st.stayInMode=!st.stayInMode;syncTabControls();renderRail();return say(`Stay: ${st.stayInMode?"ON":"OFF"}`);}
        if (g.id==="lockAll"){st.lockAll=!st.lockAll;syncTabControls();renderRail();return say(st.lockAll?"Locked":"Unlocked");}
        if (g.id==="hideAll"){st.hideAll=!st.hideAll;syncTabControls();renderRail();host.requestPaint(true);return say(st.hideAll?"Hidden":"Visible");}
        if (g.id==="smart"){if(st.drawings.some(d=>d.auto)){pushHist();st.drawings=st.drawings.filter(d=>!d.auto);saveLocal();renderRail();host.requestPaint(true);}else runSmartAutoTA();return;}
        if (g.id==="palette"||g.id==="trash"){toggleFlyout(g,b);return;}
        const act=g.items?g.items.some(i=>i.id===st.tool):st.tool===g.defaultTool;
        if (act&&hasM) toggleFlyout(g,b); else { closeFlyout(); setTool(st.groupChoice[g.id]||g.defaultTool); }
      };
      b.oncontextmenu=ev=>{ev.preventDefault();ev.stopPropagation();if(hasM)toggleFlyout(g,b);};
      railEl.appendChild(b);
    }
    syncTabControls();
  }
  function applyColorChoice(c, auto=false, keepOpen=false) {
    const sel = st.drawings.find(x => x.id === st.selectedId);
    if (sel && (st.lockAll || sel.locked)) { say("Item is locked"); return; }
    st.userColor = auto ? null : (c || null);
    st.defaultColor = st.userColor || "#22c7dd";
    if (sel) {
      pushHist();
      sel.color = auto ? colorFor(sel.type) : c;
      saveLocal(); host.requestPaint(true);
    }
    updateStyleBar();
    if (openGid === "palette") renderPaletteFlyout();
    if (!keepOpen) say(auto ? "Color: automatic (theme)" : `Color selected: ${c}`);
  }
  function renderPaletteFlyout() {
    if (!flyoutEl) return;
    flyoutEl.replaceChildren();
    const h=document.createElement("div"); h.className="ta-fly-hdr"; h.textContent="Color Palette"; flyoutEl.appendChild(h);
    const sel = st.drawings.find(x => x.id === st.selectedId);
    const note=document.createElement("div"); note.className="ta-pal-note";
    note.textContent = sel ? "Tap a color to apply to selected drawing + future drawings" : "Pick a default color for new drawings";
    flyoutEl.appendChild(note);
    const grid=document.createElement("div"); grid.className="ta-pal-grid";
    themePalette().forEach(c => {
      const b=document.createElement("button"); b.type="button"; b.className="ta-pal-item"; b.style.background=c; b.title=c;
      const active = sel ? String(sel.color).toLowerCase()===c.toLowerCase() : (st.userColor && st.userColor.toLowerCase()===c.toLowerCase());
      if (active) b.classList.add("active");
      b.onclick=ev=>{ ev.stopPropagation(); applyColorChoice(c,false); };
      grid.appendChild(b);
    });
    flyoutEl.appendChild(grid);
    const auto=document.createElement("button"); auto.type="button"; auto.className="ta-pal-auto"; auto.textContent="✓ Auto — use theme-aware defaults";
    auto.onclick=ev=>{ ev.stopPropagation(); applyColorChoice(null,true); };
    flyoutEl.appendChild(auto);
    const row=document.createElement("label"); row.className="ta-pal-custom"; row.textContent="Custom color ";
    const inp=document.createElement("input"); inp.type="color"; inp.value = (sel ? sel.color : (st.userColor || inkDefault()));
    inp.onclick=ev=>ev.stopPropagation();
    inp.onchange=ev=>{ ev.stopPropagation(); applyColorChoice(ev.target.value,false); };
    row.appendChild(inp); flyoutEl.appendChild(row);
  }
  function toggleFlyout(g, btn) {
    if (openGid===g.id) return closeFlyout(); openGid=g.id; flyoutEl.replaceChildren();
    const h=document.createElement("div"); h.className="ta-fly-hdr"; h.textContent=g.title; flyoutEl.appendChild(h);
    if (g.type==="palette") renderPaletteFlyout();
    else if (g.type==="emoji") {
      const grid=document.createElement("div"); grid.className="ta-emoji-grid";
      g.emojis.forEach(em=>{ const c=document.createElement("div"); c.className="ta-emoji-cell"+(st.tool==="marker"&&st.activeMarker.label===em.label?" selected":""); const a=document.createElement("span"),b=document.createElement("span"); a.textContent=em.sym; b.textContent=em.label; c.append(a,b); c.onclick=()=>{st.activeMarker=em;setTool("marker");closeFlyout();}; grid.appendChild(c); });
      flyoutEl.appendChild(grid);
    } else g.items.forEach(it=>{
      const r=document.createElement("div"); r.className="ta-fly-item"+(st.tool===it.id?" selected":"")+(it.danger?" danger":"");
      const s=document.createElement("span"); s.className="ta-fly-sym"; s.textContent=it.sym;
      const l=document.createElement("span"); l.textContent=it.label; r.append(s,l);
      if (it.key){const k=document.createElement("span");k.className="ta-fly-key";k.textContent=it.key;r.appendChild(k);}
      r.onclick=()=>{
        if(it.id==="bookOpen")openBookingModal("share");
        else if(it.id==="smartToggle"){st.drawings.some(d=>d.auto)?(pushHist(),st.drawings=st.drawings.filter(d=>!d.auto),saveLocal(),renderRail(),host.requestPaint(true)):runSmartAutoTA();}
        else if(it.id==="smartRescan")runSmartAutoTA();
        else if(it.id==="smartClear"||it.id==="delAuto"){pushHist();st.drawings=st.drawings.filter(d=>!d.auto);saveLocal();renderRail();host.requestPaint(true);}
        else if(it.id==="delSelected")delSel();
        else if(it.id==="delAll"){if(st.drawings.length){pushHist();st.drawings=[];st.selectedId=null;saveLocal();updateStyleBar();renderRail();host.requestPaint(true);say("Cleared");}}
        else if(it.id==="zoomReset")host.resetView();
        else{st.groupChoice[g.id]=it.id;setTool(it.id);}
        closeFlyout();
      };
      flyoutEl.appendChild(r);
    });
    flyoutEl.classList.add("open");
    if (window.innerWidth > 680) { const rc=btn.getBoundingClientRect(); flyoutEl.style.left=`${rc.right+8}px`; flyoutEl.style.top=`${clamp(rc.top,8,window.innerHeight-flyoutEl.offsetHeight-10)}px`; } else { flyoutEl.style.left=''; flyoutEl.style.top=''; }
    railEl.querySelectorAll(".ta-btn").forEach(x=>x.classList.toggle("menu-open",x.dataset.gid===g.id));
  }
  function closeFlyout() { openGid=null; flyoutEl?.classList.remove("open"); railEl?.querySelectorAll(".ta-btn").forEach(x=>x.classList.remove("menu-open")); }
  function delSel() { const i=st.drawings.findIndex(d=>d.id===st.selectedId); if(i<0)return say("Select a drawing first"); if(st.lockAll||st.drawings[i].locked)return say("Locked"); pushHist(); st.drawings.splice(i,1); st.selectedId=null; saveLocal(); updateStyleBar(); renderRail(); host.requestPaint(true); }

  function renderStyleSwatches() {
    if (!swatchRow) return;
    swatchRow.replaceChildren();
    const sel = st.drawings.find(x => x.id === st.selectedId);
    themePalette().forEach(c => {
      const s=document.createElement("div"); s.className="ta-swatch"; s.style.background=c; s.dataset.color=c;
      if (sel && String(sel.color).toLowerCase() === c.toLowerCase()) s.classList.add("active");
      else if (!sel && st.userColor && st.userColor.toLowerCase() === c.toLowerCase()) s.classList.add("active");
      s.onclick=()=>applyColorChoice(c,false);
      swatchRow.appendChild(s);
    });
  }
  function updateStyleBar() {
    const d=st.drawings.find(x=>x.id===st.selectedId); if (!d) return styleBar.classList.remove("show");
    styleBar.classList.add("show");
    renderStyleSwatches();
    swatchRow.querySelectorAll(".ta-swatch").forEach(s=>s.classList.toggle("active",s.dataset.color===d.color));
    styleBar.querySelectorAll("[data-lw]").forEach(b=>b.classList.toggle("active",Number(b.dataset.lw)===Math.round(d.lineWidth||1.5)));
    styleBar.querySelectorAll("[data-ls]").forEach(b=>b.classList.toggle("active",b.dataset.ls===(d.lineStyle||"solid")));
    const ex=EXTENDABLE.has(d.type), eb=document.getElementById("taExtBtn");
    document.getElementById("taExtSep").style.display=eb.style.display=ex?"":"none";
    eb.textContent=d.extend==="right"?"→":d.extend==="both"?"↔":"─"; eb.classList.toggle("active",d.extend&&d.extend!=="none");
    const isText = TEXT_TYPES.has(d.type);
    const fw = document.getElementById("taFontWrap"), fsep = document.getElementById("taFontSep"), fi = document.getElementById("taFontSize");
    if (fw) fw.style.display = isText ? "inline-flex" : "none";
    if (fsep) fsep.style.display = isText ? "" : "none";
    if (fi && isText) fi.value = String(Math.round(fontSizeOf(d) * 2) / 2);
    const lockBtn=document.getElementById("taLockBtn"); if (lockBtn) { const lbl=d.locked?"Unlock item":"Lock item"; lockBtn.title=lbl; setIcon(lockBtn,d.locked?"lock":"unlock",lbl); }
  }

  function setBkTab(tab) {
    document.querySelectorAll("#bkTabs button").forEach(b=>{const on=b.dataset.btab===tab;b.classList.toggle("on",on);b.setAttribute("aria-selected",String(on));});
    document.getElementById("bkPaneShare").style.display=tab==="share"?"flex":"none";
    document.getElementById("bkPaneLoad").style.display=tab==="load"?"flex":"none";
    document.getElementById("bkPaneRecent").style.display=tab==="recent"?"flex":"none";
    if (tab==="share") {
      const s=document.getElementById("bkShareSummary"); s.replaceChildren();
      [`${st.activeSym} · ${st.activeTf}`,`${st.drawings.length} drawings`,host.isFootprint()?"Footprint":"Candles+SMC"].forEach(t=>{const p=document.createElement("span");p.className="smc-pill";p.textContent=t;s.appendChild(p);});
    } else if (tab==="recent") loadRecent();
  }
  function openBookingModal(tab="share") {
    try{const a=localStorage.getItem("sika_ta_author");if(a&&!document.getElementById("bkAuthorIn").value)document.getElementById("bkAuthorIn").value=a;}catch{}
    setBkTab(tab); bkModal.classList.add("on");
  }
  async function copyTxt(s,m) { try{await navigator.clipboard.writeText(s);say(m);}catch{const t=document.createElement("textarea");t.value=s;document.body.appendChild(t);t.select();document.execCommand("copy");t.remove();say(m);} }
  async function genBooking() {
    if (!st.drawings.length) return say("Draw at least 1 TA marking first");
    const cd=getCtx(), view=cd?{t0:Math.round(idxToT(host.xToIdx(cd.g.L,cd.g),cd.bars,cd.tfMs)),t1:Math.round(idxToT(host.xToIdx(cd.g.pr,cd.g),cd.bars,cd.tfMs)),lo:cd.bounds.lo,hi:cd.bounds.hi}:null;
    const author=document.getElementById("bkAuthorIn").value.trim(); try{if(author)localStorage.setItem("sika_ta_author",author);}catch{}
    try {
      const r=await taFetch("/api/ta/bookings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbol:st.activeSym,tf:st.activeTf,fp:host.isFootprint(),title:document.getElementById("bkTitleIn").value.trim(),author,expiresInHours:Number(document.getElementById("bkExpirySel").value)||0,view,drawings:st.drawings,forkedFrom:st.lastForkCode})});
      const d=await r.json(); if (!r.ok) throw new Error(errTextFromBody(d, r.status));
      lastGenerated=d; document.getElementById("bkResultCode").textContent=d.displayCode;
      const m=document.getElementById("bkResultMeta"); m.replaceChildren();
      [`${d.symbol} · ${d.tf}`,`${d.drawingCount} drw`,`SHA ${d.hash}`].forEach(t=>{const p=document.createElement("span");p.className="smc-pill";p.textContent=t;m.appendChild(p);});
      document.getElementById("bkResultCard").style.display="flex"; say(`Booked: ${d.displayCode}`);
    } catch (e) { say(e.message); }
  }
  async function lookupBk(raw, openTab=true) {
    let s=String(raw||"").trim(); try{if(s.includes("?ta="))s=new URL(s.startsWith("http")?s:`http://x/${s}`).searchParams.get("ta")||s;}catch{}
    if (!s) return say("Paste a booking code");
    if (openTab) { document.getElementById("bkLoadInput").value=s; openBookingModal("load"); }
    try {
      const r = s.startsWith("SX71.")
        ? await taFetch("/api/ta/unpack",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({portableCode:s})})
        : await taFetch(`/api/ta/bookings/${encodeURIComponent(s)}`);
      const d = await r.json(); if (!r.ok) throw new Error(errTextFromBody(d, r.status));
      const card=document.getElementById("bkPreviewCard"); card.replaceChildren();
      const top=document.createElement("div"); top.style.cssText="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap";
      const cb=document.createElement("strong"); cb.style.cssText="font:800 15px ui-monospace,monospace;color:var(--gold)"; cb.textContent=d.displayCode;
      const ok=document.createElement("span"); ok.className="smc-pill bull"; ok.textContent=`✓ Verified · ${d.hash}`; top.append(cb,ok); card.appendChild(top);
      if (d.title){const t=document.createElement("div");t.style.cssText="font:700 13px var(--sans);color:var(--fg-hi)";t.textContent=d.title;card.appendChild(t);}
      const mr=document.createElement("div"); mr.className="bk-meta";
      [`${d.symbol} · ${d.tf}`,`${d.drawingCount} drw`,d.author?`By ${d.author}`:""].filter(Boolean).forEach(x=>{const p=document.createElement("span");p.className="smc-pill";p.textContent=x;mr.appendChild(p);});
      card.appendChild(mr);
      const mkChk=(id,lbl,chk)=>{const lb=document.createElement("label");lb.style.cssText="display:flex;align-items:center;gap:5px;font:600 11px var(--sans);color:var(--fg)";const c=document.createElement("input");c.type="checkbox";c.id=id;c.checked=chk;lb.append(c,document.createTextNode(lbl));return lb;};
      const opts=document.createElement("div"); opts.style.cssText="display:flex;gap:12px;flex-wrap:wrap";
      opts.append(mkChk("bkSw",`Switch ${d.symbol}·${d.tf}`,d.symbol!==st.activeSym||d.tf!==st.activeTf),mkChk("bkFc","Focus view",true)); card.appendChild(opts);
      const br=document.createElement("div"); br.className="bk-btn-row";
      const b1=document.createElement("button"); b1.className="pri-btn"; b1.style.flex="1"; b1.textContent="Replace"; b1.onclick=()=>applyBk(d,"replace",document.getElementById("bkSw").checked,document.getElementById("bkFc").checked);
      const b2=document.createElement("button"); b2.className="btn cyan-on"; b2.style.flex="1"; b2.textContent="Merge"; b2.onclick=()=>applyBk(d,"merge",document.getElementById("bkSw").checked,document.getElementById("bkFc").checked);
      br.append(b1,b2); card.appendChild(br); card.style.display="flex";
    } catch (e) { say(e.message); }
  }
  function commitBk(bk, mode, focus) {
    pushHist(); const fresh=(bk.drawings||[]).map(d=>({...d,id:"bk_"+Math.random().toString(36).slice(2,10)}));
    st.drawings = mode==="merge" ? [...st.drawings,...fresh] : fresh; st.lastForkCode = bk.code!=="OFFLINE"?bk.code:"";
    st.selectedId=null; saveLocal(); updateStyleBar(); renderRail();
    if (focus&&bk.view) host.focusTimeRange(bk.view.t0,bk.view.t1,bk.view.lo,bk.view.hi);
    host.requestPaint(true); say(`Loaded ${fresh.length} drawings (${bk.displayCode})`);
  }
  function applyBk(bk, mode, sw, fc) {
    bkModal.classList.remove("on");
    if (sw&&(bk.symbol!==st.activeSym||bk.tf!==st.activeTf)) { pendingBk={bk,mode,fc}; host.switchFeed(bk.symbol,bk.tf); }
    else commitBk(bk, mode, fc);
  }
  async function loadRecent() {
    const el=document.getElementById("bkRecentList"); el.replaceChildren();
    try {
      const d=await (await taFetch("/api/ta/bookings?limit=25")).json();
      for (const it of (d.items||[])) {
        const r=document.createElement("div"); r.className="bk-recent-item";
        const c=document.createElement("span"); c.className="bk-code-tag"; c.textContent=it.displayCode;
        const m=document.createElement("div"); m.style.cssText="min-width:0;font:600 11.5px var(--sans);color:var(--fg-hi);overflow:hidden;text-overflow:ellipsis;white-space:nowrap"; m.textContent=`${it.title||it.symbol+" "+it.tf} (${it.drawingCount} drw)`;
        const v=document.createElement("span"); v.style.cssText="font:600 11px var(--sans);color:var(--mut)"; v.textContent=`${it.views}v`;
        r.append(c,m,v); r.onclick=()=>lookupBk(it.displayCode,true); el.appendChild(r);
      }
      if (!el.children.length) el.textContent="No saved bookings yet.";
    } catch { el.textContent="Could not load recent bookings."; }
  }

  function onChartSnapshot(symbol, tf) {
    st.activeSym=symbol; st.activeTf=tf;
    if (pendingBk && pendingBk.bk.symbol===symbol && pendingBk.bk.tf===tf) { const p=pendingBk; pendingBk=null; loadLocal(); commitBk(p.bk,p.mode,p.fc); }
    else { loadLocal(); updateStyleBar(); renderRail(); }
    if (!urlChecked) { urlChecked=true; const q=new URLSearchParams(location.search).get("ta"); if (q) setTimeout(()=>lookupBk(q,true),250); }
  }
  function handleKeyDown(e) {
    if (e.target.closest?.("input,textarea,select")) return false;
    if (e.key==="Escape") {
      if (bkModal.classList.contains("on")){bkModal.classList.remove("on");return true;}
      if (openGid){closeFlyout();return true;}
      if (st.draft||st.measure||!isCursor(st.tool)){st.draft=st.measure=null;setTool("crosshair");return true;}
      return false;
    }
    if (e.key==="Enter"&&st.draft?.type==="path"&&st.draft.points.length>=2){st.draft.points.pop();finalizeDraft();return true;}
    if ((e.key==="Delete"||e.key==="Backspace")&&st.selectedId){e.preventDefault();delSel();return true;}
    if ((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="z"){e.preventDefault();e.shiftKey?redo():undo();return true;}
    if ((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="y"){e.preventDefault();redo();return true;}
    if (e.altKey) {
      const m={t:"trendline",h:"hline",v:"vline",f:"fibRetrace",l:"longPos",s:"shortPos",r:"rect",m:"measure"};
      const k=e.key.toLowerCase();
      if (k==="b"){e.preventDefault();openBookingModal("share");return true;}
      if (k==="k"){e.preventDefault();openBookingModal("load");return true;}
      if (k==="0"){e.preventDefault();host.resetView();return true;}
      if (m[k]){e.preventDefault();setTool(m[k]);return true;}
    }
    return false;
  }

  function init(adapter) {
    host=adapter; railEl=document.getElementById("taRail"); flyoutEl=document.getElementById("taFlyout");
    styleBar=document.getElementById("taStyleBar"); swatchRow=document.getElementById("taSwatchRow");
    inlineInput=document.getElementById("taInlineInput"); hintEl=document.getElementById("taHint");
    countBadge=document.getElementById("taCountBadge"); bkModal=document.getElementById("bkModal");

    renderStyleSwatches();
    styleBar.querySelectorAll("[data-lw]").forEach(b=>b.onclick=()=>{const d=st.drawings.find(x=>x.id===st.selectedId);if(!d||st.lockAll||d.locked)return;pushHist();d.lineWidth=Number(b.dataset.lw);saveLocal();updateStyleBar();host.requestPaint(true);});
    styleBar.querySelectorAll("[data-ls]").forEach(b=>b.onclick=()=>{const d=st.drawings.find(x=>x.id===st.selectedId);if(!d||st.lockAll||d.locked)return;pushHist();d.lineStyle=b.dataset.ls;saveLocal();updateStyleBar();host.requestPaint(true);});
    document.getElementById("taExtBtn").onclick=()=>{const d=st.drawings.find(x=>x.id===st.selectedId);if(!d||st.lockAll||d.locked)return;const m=(d.type==="trendline"||d.type==="channel")?["none","right","both"]:["none","right"];pushHist();d.extend=m[(m.indexOf(d.extend||"none")+1)%m.length];saveLocal();updateStyleBar();host.requestPaint(true);};
    document.getElementById("taCloneBtn").onclick=()=>{const d=st.drawings.find(x=>x.id===st.selectedId);if(!d)return;const cd=getCtx(),dt=cd?cd.tfMs*2:6e4;pushHist();const cp=JSON.parse(JSON.stringify(d));cp.id="d_"+Math.random().toString(36).slice(2,10);cp.locked=cp.auto=false;cp.points=cp.points.map(p=>({t:p.t+dt,p:p.p}));st.drawings.push(cp);st.selectedId=cp.id;saveLocal();updateStyleBar();host.requestPaint(true);};
    document.getElementById("taLockBtn").onclick=()=>{const d=st.drawings.find(x=>x.id===st.selectedId);if(!d)return;d.locked=!d.locked;saveLocal();updateStyleBar();host.requestPaint(true);};
    document.getElementById("taDelBtn").onclick=delSel;

    document.getElementById("taBtnSmart").onclick=()=>{st.drawings.some(d=>d.auto)?(pushHist(),st.drawings=st.drawings.filter(d=>!d.auto),saveLocal(),renderRail(),host.requestPaint(true)):runSmartAutoTA();};
    document.getElementById("taBtnMag").onclick=()=>{st.magnet=(st.magnet+1)%3;renderRail();say(`Magnet: ${["Off","Weak","OHLC"][st.magnet]}`);};
    document.getElementById("taBtnStay").onclick=()=>{st.stayInMode=!st.stayInMode;renderRail();};
    document.getElementById("taBtnLock").onclick=()=>{st.lockAll=!st.lockAll;renderRail();};
    document.getElementById("taBtnHide").onclick=()=>{st.hideAll=!st.hideAll;renderRail();host.requestPaint(true);};
    document.getElementById("taBtnUndo").onclick=undo;
    document.getElementById("taBtnCode").onclick=()=>openBookingModal("share");
    const defFont = document.getElementById("taDefFont");
    try { const savedFs = parseFloat(localStorage.getItem("sika_ta_fontsize") || ""); if (savedFs >= 8 && savedFs <= 96) st.fontSize = savedFs; } catch {}
    if (defFont) defFont.value = String(st.fontSize);
    function setFontSize(fs) {
      const val = clamp(Math.round(Number(fs) * 2) / 2, 8, 96);
      if (!Number.isFinite(val)) return;
      st.fontSize = val;
      try { localStorage.setItem("sika_ta_fontsize", String(val)); } catch {}
      if (defFont) defFont.value = String(val);
      const sel = st.drawings.find(x => x.id === st.selectedId);
      if (sel && TEXT_TYPES.has(sel.type) && !st.lockAll && !sel.locked) {
        pushHist(); sel.fontSize = val; saveLocal(); host.requestPaint(true);
      }
      updateStyleBar();
    }
    if (defFont) {
      defFont.onclick = ev => ev.stopPropagation();
      defFont.onchange = () => setFontSize(defFont.value);
    }
    const selFont = document.getElementById("taFontSize");
    if (selFont) {
      selFont.onclick = ev => ev.stopPropagation();
      selFont.onchange = () => setFontSize(selFont.value);
    }

    document.getElementById("bCloseBk").onclick=()=>bkModal.classList.remove("on");
    bkModal.onclick=e=>{if(e.target===bkModal)bkModal.classList.remove("on");};
    document.getElementById("bkTabs").addEventListener("click",e=>{const b=e.target.closest("button");if(b)setBkTab(b.dataset.btab);});
    document.getElementById("bkGenerateBtn").onclick=genBooking;
    document.getElementById("bkCopyCodeBtn").onclick=()=>lastGenerated&&copyTxt(lastGenerated.displayCode,`Copied ${lastGenerated.displayCode}`);
    document.getElementById("bkCopyLinkBtn").onclick=()=>lastGenerated&&copyTxt(lastGenerated.shareUrl,"Copied Share Link!");
    document.getElementById("bkCopyOfflineBtn").onclick=()=>lastGenerated&&copyTxt(lastGenerated.portableCode,"Copied Offline SX71.…!");
    document.getElementById("bkLookupBtn").onclick=()=>lookupBk(document.getElementById("bkLoadInput").value,false);
    document.getElementById("bkRefreshRecent").onclick=loadRecent;
    document.addEventListener("click",()=>closeFlyout());
    renderRail();
  }

  return {
    init, renderOverlay, handlePointerDown, handlePointerMove, handlePointerUp,
    cancelTransient:()=>{drag=null;},
    handleDblClick:()=>{if(st.draft?.type==="path"&&st.draft.points.length>=3){st.draft.points.pop();finalizeDraft();return true;}return false;},
    handleContextMenu:()=>{if(st.draft?.type==="path"&&st.draft.points.length>=2){finalizeDraft();return true;}if(st.draft||st.measure){st.draft=st.measure=null;host.requestPaint(true);return true;}return false;},
    handleKeyDown, onChartSnapshot, setTool, openBookingModal, getCount:()=>st.drawings.length,
    getStateSummary:()=>({count:st.drawings.length,auto:st.drawings.filter(d=>d.auto).length,locked:st.lockAll,hidden:st.hideAll,mag:st.magnet,tool:st.tool}),
  };
})();

