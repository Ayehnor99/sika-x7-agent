// Zero-dependency ES-module integrity check for the browser frontend.
// Catches missing imports of sibling-module exports (e.g. mapErrorCode),
// unresolved relative imports and stale export names before bundling.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DEFAULT_DIR = path.join(ROOT, 'src/frontend/js');
const ID = '[A-Za-z_$][\\w$]*';
export const escapeRegExp = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export function stripCommentsAndStrings(src) {
  const REGEX_PREV = new Set(['', '(', ',', '=', ':', '[', '!', '&', '|', '?', '{', '}', ';', '+', '-', '*', '%', '<', '>', '~', '^']);
  const REGEX_WORDS = new Set(['return', 'typeof', 'case', 'in', 'of', 'delete', 'void', 'new', 'instanceof']);
  const blank = (text) => text.replace(/[^\n]/g, ' ');
  const regexAllowed = (out) => {
    let j = out.length - 1;
    while (j >= 0 && /\s/.test(out[j])) j--;
    if (j < 0) return true;
    const ch = out[j];
    if (REGEX_PREV.has(ch)) return true;
    let k = j;
    while (k >= 0 && /[\w$]/.test(out[k])) k--;
    return REGEX_WORDS.has(out.slice(k + 1, j + 1));
  };
  const scan = (start, stopOnBrace) => {
    let out = '';
    let i = start;
    let brace = 0;
    const n = src.length;
    while (i < n) {
      const c = src[i], d = src[i + 1];
      if (c === '/' && d === '/') {
        let j = i + 2;
        while (j < n && src[j] !== '\n') j++;
        out += blank(src.slice(i, j)); i = j; continue;
      }
      if (c === '/' && d === '*') {
        let j = i + 2;
        while (j < n && !(src[j] === '*' && src[j + 1] === '/')) j++;
        j = Math.min(n, j + 2);
        out += blank(src.slice(i, j)); i = j; continue;
      }
      if (c === "'" || c === '"') {
        let j = i + 1;
        while (j < n) {
          if (src[j] === '\\') { j += 2; continue; }
          if (src[j] === c) { j++; break; }
          j++;
        }
        out += blank(src.slice(i, j)); i = j; continue;
      }
      if (c === '`') {
        out += ' ';
        i++;
        while (i < n) {
          if (src[i] === '\\') { out += blank(src.slice(i, Math.min(n, i + 2))); i += 2; continue; }
          if (src[i] === '`') { out += ' '; i++; break; }
          if (src[i] === '$' && src[i + 1] === '{') {
            out += '${';
            i += 2;
            const inner = scan(i, true);
            out += inner.out + '}';
            i = inner.i;
            continue;
          }
          out += src[i] === '\n' ? '\n' : ' ';
          i++;
        }
        continue;
      }
      if (c === '/' && regexAllowed(out)) {
        // Regex literal: skip its body so quotes/identifiers inside cannot confuse the scan.
        let j = i + 1, inClass = false;
        while (j < n) {
          if (src[j] === '\\') { j += 2; continue; }
          if (src[j] === '[') inClass = true;
          else if (src[j] === ']') inClass = false;
          else if (src[j] === '/' && !inClass) { j++; break; }
          else if (src[j] === '\n') break;
          j++;
        }
        while (j < n && /[a-z]/i.test(src[j])) j++;
        out += blank(src.slice(i, j)); i = j; continue;
      }
      if (stopOnBrace) {
        if (c === '{') brace++;
        else if (c === '}') {
          if (brace === 0) return { out, i: i + 1 };
          brace--;
        }
      }
      out += c; i++;
    }
    return { out, i };
  };
  return scan(0, false).out;
}

export function collectExports(src) {
  const clean = stripCommentsAndStrings(src);
  const names = new Set();
  for (const m of clean.matchAll(new RegExp(`export\\s+(?:async\\s+)?(?:function|const|let|var|class)\\s+(${ID})`, 'g'))) {
    names.add(m[1]);
  }
  for (const m of clean.matchAll(/export\s*\{([^}]*)\}/g)) {
    for (const part of m[1].split(',')) {
      const pieces = part.trim().split(/\s+as\s+/);
      const name = (pieces[1] || pieces[0] || '').trim();
      if (name) names.add(name);
    }
  }
  return names;
}

function collectImports(src) {
  // Import clauses contain quoted module paths, so parse them from raw source.
  const imports = [];
  for (const m of src.matchAll(/import\s+([\s\S]*?)\s+from\s+['"]([^'"]+)['"]/g)) {
    const clause = m[1].trim(), from = m[2];
    const bindings = new Set();
    const named = clause.match(/\{([\s\S]*?)\}/);
    if (named) {
      for (const part of named[1].split(',')) {
        const p = part.trim();
        if (!p) continue;
        const pieces = p.split(/\s+as\s+/);
        bindings.add((pieces[1] || pieces[0]).trim());
      }
    }
    const rest = clause.replace(/\{[\s\S]*?\}/g, '').replace(/\*\s+as\s+[^,]+/g, '').replace(/,/g, ' ').trim();
    if (rest && new RegExp(`^${ID}$`).test(rest)) bindings.add(rest);
    const star = clause.match(/\*\s+as\s+([A-Za-z_$][\w$]*)/);
    if (star) bindings.add(star[1]);
    imports.push({ from, clause, bindings });
  }
  return imports;
}

function collectDeclarations(src) {
  const clean = stripCommentsAndStrings(src);
  const decls = new Set();
  for (const m of clean.matchAll(new RegExp(`\\b(?:function|class|const|let|var)\\s+(${ID})`, 'g'))) decls.add(m[1]);
  for (const m of clean.matchAll(new RegExp(`\\b(?:const|let|var)\\s*\\{([^}]*)\\}\\s*=`, 'g'))) {
    for (const part of m[1].split(',')) decls.add(part.trim().split(/[:=]/)[0].trim());
  }
  return decls;
}

export function checkFrontendGlobals(dir = DEFAULT_DIR) {
  const files = fs.readdirSync(dir).filter((f) => f.endsWith('.js')).sort();
  const sources = new Map(files.map((f) => [f, fs.readFileSync(path.join(dir, f), 'utf8')]));
  const exportsByFile = new Map(files.map((f) => [f, collectExports(sources.get(f))]));
  const exportedBy = new Map();
  for (const [file, names] of exportsByFile) {
    for (const name of names) {
      if (!exportedBy.has(name)) exportedBy.set(name, new Set());
      exportedBy.get(name).add(file);
    }
  }
  const missing = [];
  const badImports = [];
  for (const file of files) {
    const src = sources.get(file);
    const imports = collectImports(src);
    const bindings = new Set();
    for (const imp of imports) {
      for (const b of imp.bindings) bindings.add(b);
      if (imp.from.startsWith('.')) {
        const target = path.resolve(dir, imp.from).replace(/\/$/, '');
        const targetFile = path.basename(target.endsWith('.js') ? target : path.join(target, 'index.js'));
        if (!sources.has(targetFile)) {
          badImports.push({ file, import: imp.from, reason: 'missing module' });
          continue;
        }
        const named = imp.clause.match(/\{([\s\S]*?)\}/);
        if (named) {
          const targetExports = exportsByFile.get(targetFile);
          for (const part of named[1].split(',')) {
            const p = part.trim();
            if (!p) continue;
            const orig = p.split(/\s+as\s+/)[0].trim();
            if (!targetExports.has(orig)) badImports.push({ file, import: imp.from, name: orig, reason: 'missing export' });
          }
        }
      }
    }
    const declared = collectDeclarations(src);
    const withoutImports = src.replace(
      /import\s+[\s\S]*?\s+from\s+['"][^'"]+['"];?/g,
      (m) => m.replace(/[^\n]/g, ' ')
    );
    const clean = stripCommentsAndStrings(withoutImports);
    for (const [name, owners] of exportedBy) {
      if (owners.has(file)) continue; // defined locally in this module
      if (bindings.has(name) || declared.has(name)) continue;
      const usage = new RegExp(`(?<![\\w$.])${escapeRegExp(name)}(?![\\w$])`, 'g');
      let found = false;
      for (const m of clean.matchAll(usage)) {
        const after = clean.slice((m.index || 0) + name.length);
        const before = clean.slice(Math.max(0, (m.index || 0) - 2), m.index || 0);
        // Property keys / object shorthand declarations aren't reliable here; ignore
        // occurrences that are clearly a property name after a dot (already excluded).
        if (!before.endsWith('.')) { found = true; break; }
      }
      if (found) {
        missing.push({
          file,
          name,
          from: [...owners].map((o) => `./${o}`).join(' | '),
        });
      }
    }
  }
  return { ok: missing.length === 0 && badImports.length === 0, missing, badImports };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const result = checkFrontendGlobals(process.argv[2] || DEFAULT_DIR);
  if (!result.ok) {
    console.error(JSON.stringify(result, null, 2));
    process.exit(1);
  }
  console.log('frontend globals/imports OK');
}
