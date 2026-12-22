// Error-code translation shared by API helpers and UI.
import { ERROR_TEXT } from './strings.js';

export function mapErrorCode(code, fallback) {
    const s = (code == null ? '' : String(code)).trim();
    if (s && Object.prototype.hasOwnProperty.call(ERROR_TEXT, s)) return ERROR_TEXT[s];
    return fallback || 'Request failed. Try again.';
  }

export function errTextFromBody(j, status) {
  if (j && typeof j.message === 'string' && j.message.trim()) return j.message.trim();
  const candidate = j && (j.code || j.detail || j.error || j.msg);
  return mapErrorCode(candidate, 'Request failed' + (status ? ' (HTTP ' + status + ')' : '.'));
}
