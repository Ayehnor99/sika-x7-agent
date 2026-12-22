// Chat markdown rendering + timestamps.
import { esc } from './strings.js';

export function mdInline(raw) {
  let x = esc(raw);
  x = x.replace(/`([^`\n]+)`/g, '<code>$1</code>');
  x = x.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
  x = x.replace(/__([^_\n]+)__/g, '<strong>$1</strong>');
  x = x.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  x = x.replace(/(^|[\s(])_([^_\n]+)_(?=$|[\s).,;:!?])/g, '$1<em>$2</em>');
  return x;
}
export function mdToHtml(raw) {
  const lines = String(raw ?? '').replace(/\r\n?/g, '\n').split('\n');
  const out = []; let para = [], list = null, inCode = false, code = [];
  const flushPara = () => { if (para.length) { out.push('<p>' + para.map(mdInline).join('<br>') + '</p>'); para = []; } };
  const closeList = () => { if (list) { out.push('</' + list + '>'); list = null; } };
  for (const line of lines) {
    const t = line.trim();
    if (/^```/.test(t)) { flushPara(); closeList(); if (inCode) { out.push('<pre><code>' + esc(code.join('\n')) + '</code></pre>'); code = []; inCode = false; } else inCode = true; continue; }
    if (inCode) { code.push(line); continue; }
    if (!t) { flushPara(); closeList(); continue; }
    const h = t.match(/^#{1,4}\s+(.+)/);
    if (h) { flushPara(); closeList(); out.push('<div class="md-h">' + mdInline(h[1]) + '</div>'); continue; }
    const ul = t.match(/^[-*\u2022]\s+(.+)/);
    if (ul) { flushPara(); if (list !== 'ul') { closeList(); out.push('<ul>'); list = 'ul'; } out.push('<li>' + mdInline(ul[1]) + '</li>'); continue; }
    const ol = t.match(/^\d+[.)]\s+(.+)/);
    if (ol) { flushPara(); if (list !== 'ol') { closeList(); out.push('<ol>'); list = 'ol'; } out.push('<li>' + mdInline(ol[1]) + '</li>'); continue; }
    if (/^([-*_]){3,}$/.test(t)) { flushPara(); closeList(); out.push('<hr>'); continue; }
    closeList(); para.push(t);
  }
  if (inCode) out.push('<pre><code>' + esc(code.join('\n')) + '</code></pre>');
  flushPara(); closeList();
  return out.join('');
}
export function chatTime(ms) { return ms ? new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''; }
