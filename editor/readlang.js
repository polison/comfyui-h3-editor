// How the descriptive fields are shown: as they are written, or as their cached translation. The choice is
// per browser, like the sidebar's open sections, and never leaves it: a project only holds the cache itself.
//
// The cache lives in the project under "translations", keyed by each text as it was written, because that is
// what a screen shows and what the next edit is measured against:
//
//     "translations": { "她走进房间。": { "en": "She walks into the room." } }
//
// A field shows the translation when the cache holds one and the display language asks for it, and the text
// as written when it does not. While a translation is on screen, what is typed edits the translation; while
// the text as written is on screen, what is typed edits the field itself (slot below).
//
// Two directions are kept, both filled by a language model (editor.js fills them): English for every text
// that carries CJK, because H3 reads English, and Chinese for every text that does not, filled on demand when
// the display switches to Chinese.

const STORE = "h3take.read";

// The display languages: "original" shows each field as written; the others show the cached translation.
export const LANGUAGES = ["original", "zh", "en"];

// Enough han, kana, hangul and CJK punctuation to tell a Chinese field from an English one.
const HAN = /[\u3000-\u303e\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef]/;

export const cjk = (text) => HAN.test(String(text ?? ""));

export function settings() {
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem(STORE) || "{}") || {};
  } catch (_) {}
  return { language: LANGUAGES.includes(saved.language) ? saved.language : "original" };
}

export function saveSettings(language) {
  const next = LANGUAGES.includes(language) ? language : "original";
  try {
    localStorage.setItem(STORE, JSON.stringify({ language: next }));
  } catch (_) {}
  return next;
}

export function table(project) {
  const value = (project || {}).translations;
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

// One field as a screen shows it: the translation when the cache holds one that differs, the text itself
// when it does not.
export function shown(project, text, language = settings().language) {
  const written = String(text ?? "");
  if (language === "original") return written;
  const word = String(table(project)[written.trim()]?.[language] ?? "").trim();
  return word && word !== written.trim() ? word : written;
}

// Where an edit of a field holding `original` lands: the cache entry the screen was showing, or the field
// itself. Computed when the field is built, so it follows what was on screen when the typing started.
export function slot(project, original) {
  const language = settings().language;
  if (language === "original") return null;
  const written = String(original ?? "");
  const key = written.trim();
  const word = String(table(project)[key]?.[language] ?? "").trim();
  return word && word !== written.trim() ? { key, language } : null;
}

// One cache entry. An empty translation removes the language, and the last one removes the entry.
export function writeCache(project, key, language, value) {
  const cache = project.translations || (project.translations = {});
  const text = String(key ?? "").trim();
  if (!text) return;
  const entry = cache[text] || (cache[text] = {});
  const word = String(value ?? "").trim();
  if (word) entry[language] = word;
  else delete entry[language];
  if (!Object.keys(entry).length) delete cache[text];
}

// The fields a prompt reads and a screen shows, as the project holds them (the spoken words are not among
// them: dialogue is heard in the language it is spoken in). De-duplicated, in the order the project names them.
const FIELDS = ["action", "camera", "speaker", "sound", "music"];

export function texts(project) {
  const out = [];
  const seen = new Set();
  const push = (text) => {
    const t = String(text ?? "").trim();
    if (t && !seen.has(t)) { seen.add(t); out.push(t); }
  };
  const whole = project || {};
  push(whole.style);
  for (const member of whole.cast || []) {
    if (member && typeof member === "object") push(member.description);
  }
  for (const clip of whole.clips || []) {
    if (!clip || typeof clip !== "object") continue;
    for (const key of FIELDS) push(clip[key]);
    if (clip.sprite && typeof clip.sprite === "object") push(clip.sprite.style);
  }
  return out;
}

// The texts the cache should hold for one language: the CJK ones for English (H3 reads English), the rest
// for Chinese (asked for when the display switches to it).
export function pending(project, language) {
  const cache = table(project);
  const out = [];
  for (const text of texts(project)) {
    if (cache[text]?.[language]) continue;
    if (language === "en" ? cjk(text) : !cjk(text)) out.push(text);
  }
  return out;
}
