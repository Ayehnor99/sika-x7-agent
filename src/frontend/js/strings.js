// User-facing strings, formatters and HTML escaping (no DOM dependency).
export const pad2 = n => String(n).padStart(2, '0');
export const UI = {
  highFragility: 'High fragility',
  vol: 'Vol',
  longLiq: 'Long liq',
  shortLiq: 'Short liq',
  colorsBlueOrange: 'Colors: Blue/Orange',
  apiKey: 'API key',
  search: 'Search',
  sikaBrief: 'Sika brief',
};
// Pure pan math shared by pointer drag, inertia and wheel handlers.
// Panning right (dx > 0) decreases the view offset so chart content moves right.
export function panOffset(off, dx, barW) {
  const bw = Number(barW) > 0 ? Number(barW) : 1;
  return off - Number(dx || 0) / bw;
}
export const MONTHS_SHORT = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
export function formatFullTime(ts, useUtc) {
    if (ts == null || !isFinite(ts)) return '—';
    const d = new Date(ts), M = MONTHS_SHORT[useUtc ? d.getUTCMonth() : d.getMonth()];
    const Y = useUtc ? d.getUTCFullYear() : d.getFullYear(), D = useUtc ? d.getUTCDate() : d.getDate();
    const h = useUtc ? d.getUTCHours() : d.getHours(), mi = useUtc ? d.getUTCMinutes() : d.getMinutes();
    return `${pad2(D)} ${M} ${Y} ${pad2(h)}:${pad2(mi)}`;
  }
export function formatAxisTick(ts, prevTs, tfMs, useUtc) {
    if (ts == null || !isFinite(ts)) return '';
    const d = new Date(ts), p = (prevTs != null && isFinite(prevTs)) ? new Date(prevTs) : null;
    const gY = dt => useUtc ? dt.getUTCFullYear() : dt.getFullYear();
    const gM = dt => useUtc ? dt.getUTCMonth() : dt.getMonth();
    const gD = dt => useUtc ? dt.getUTCDate() : dt.getDate();
    const gH = dt => useUtc ? dt.getUTCHours() : dt.getHours();
    const gMi = dt => useUtc ? dt.getUTCMinutes() : dt.getMinutes();
    const Y = gY(d), M = gM(d), D = gD(d), h = gH(d), mi = gMi(d);
    if (p) {
      if (Y !== gY(p)) return String(Y);
      if (M !== gM(p)) return MONTHS_SHORT[M];
      if (D !== gD(p)) return `${D} ${MONTHS_SHORT[M]}`;
    } else if (tfMs >= 864e5 || (h === 0 && mi === 0)) {
      return `${D} ${MONTHS_SHORT[M]}`;
    }
    return `${pad2(h)}:${pad2(mi)}`;
  }
const _NF = new Map();
export function intlNum(v, digits = 2) {
  if (v == null || isNaN(v)) return '—';
  const d = Math.max(0, Math.min(8, Number(digits) || 0));
  let nf = _NF.get(d);
  if (!nf) { nf = new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: true }); _NF.set(d, nf); }
  return nf.format(Number(v));
}
export const fv = v => (v == null || isNaN(v)) ? '—' : Math.abs(v) >= 1e9 ? intlNum(v/1e9, 2)+'B' : Math.abs(v) >= 1e6 ? intlNum(v/1e6, 2)+'M' : Math.abs(v) >= 1e3 ? intlNum(v/1e3, 2)+'K' : intlNum(v, 2);
export function esc(v) { return String(v ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m])); }
export const ERROR_TEXT = {
    'bad key': 'Invalid API key.',
    'bad admin key': 'Invalid admin key.',
    'bad trade key': 'Invalid trade key.',
    'bad origin': 'Request origin is not allowed.',
    admin_key_not_configured: 'Admin access is not configured.',
    trade_key_not_configured: 'Trade control is not configured.',
    market_data_unavailable: 'Market data is unavailable. Try again shortly.',
    market_data_failed: 'Market data request failed. Try again shortly.',
    risk_intel_failed: 'Risk Intelligence is unavailable right now.',
    fundamentals_unavailable: 'Fundamentals data is unavailable right now.',
    fundamentals_failed: 'Fundamentals data is unavailable right now.',
    unsupported_interval: 'That timeframe is not supported.',
    unsupported_level: 'That level is not supported.',
    unsupported_mode: 'That feed mode is not supported.',
    unsupported_language_mode: 'That language mode is not supported.',
    unsupported_period: 'That period is not supported.',
    invalid_symbol: 'That symbol is not valid.',
    invalid_request: 'That request is not valid.',
    invalid_market_request: 'That market request is not valid.',
    invalid_fundamentals_request: 'That fundamentals request is not valid.',
    invalid_chat_request: 'That chat request is not valid.',
    invalid_voice_request: 'That voice request is not valid.',
    invalid_model_spec: 'That model is not available.',
    query_required: 'Enter a topic or coin first.',
    'rate limit exceeded': 'Too many requests. Retry shortly.',
    daily_budget_exceeded: 'Daily AI budget reached. Try again tomorrow.',
    llm_unavailable: 'btc_lord is unavailable right now.',
    chat_failed: "btc_lord couldn't answer. Try again.",
    video_refresh_failed: 'Video refresh failed. Try again shortly.',
    video_search_failed: 'Video search failed. Try again shortly.',
    video_music_failed: 'Music search failed. Try again shortly.',
    youtube_not_configured: 'Media search is not configured on the server.',
    web_search_not_configured: 'Web search is not configured on the server.',
    youtube_search_cap_reached: 'Daily media search limit reached. Try again tomorrow.',
    youtube_search_failed: 'Media search is temporarily unavailable.',
    web_search_failed: 'Web search is temporarily unavailable.',
    provider_unavailable: 'A data source is temporarily unavailable.',
    web_search_unavailable: 'Web search is unavailable right now.',
    upstream_unavailable: 'A data source is temporarily unavailable.',
    stt_unavailable: 'Voice input is unavailable right now.',
    tts_unavailable: 'Spoken replies are unavailable right now.',
    stt_failed: 'Voice transcription failed. Try again.',
    tts_failed: 'Spoken reply generation failed. Try again.',
    voice_rate_limited: 'Voice requests are temporarily rate-limited.',
    tts_rate_limited: 'Spoken replies are temporarily rate-limited.',
    empty_tts_text: 'There is no text to speak.',
    empty_audio: 'No audio was received.',
    empty_transcript: 'No speech was detected.',
    audio_too_large: 'That audio clip is too large.',
    position_not_open: 'That position is not open.',
    one_level_at_a_time: 'Promote one level at a time.',
    live_promotion_disabled: 'Live promotion is disabled.',
    live_mode_not_enabled: 'Live mode is not enabled.',
    symbol_not_in_scan: 'That symbol is not in the current scan.',
    scan_failed: 'Scan failed. Try again shortly.',
    cycle_failed: 'Cycle failed. Try again shortly.',
    request_too_large: 'The request is too large.',
    invalid_content_length: 'Invalid request size.',
    invalid_json: 'The request body is not valid JSON.',
    invalid_converse_request: 'That voice request is not valid.',
    empty_request: 'The request is empty.',
    text_prompt_too_long: 'That message is too long.',
    judge_failed: 'Evaluation failed. Try again shortly.',
    no_live_price: 'A live price is unavailable for that position.',
    promotion_rate_limited: 'Too many promotions. Retry later.',
    third_eye_failed: 'Third Eye analysis failed. Try again shortly.',
    unknown_symbol: 'That symbol is not recognised.',
    speech_config_unavailable: 'Speech settings are unavailable right now.',
    speech_url_https_required: 'Speech service URL must use HTTPS.',
    speech_url_invalid: 'That speech service URL is not valid.',
    unsupported_audio_type: 'That audio format is not supported.',
    not_found: 'Not found.',
    ui_not_built: 'The interface is not available.',
    VALIDATION_ERROR: 'Invalid request.',
    ERROR: 'Request failed.'
  };
