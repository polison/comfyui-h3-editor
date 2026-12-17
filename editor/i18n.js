// The shell language: the labels the interface itself wears, as opposed to the display language in
// readlang.js, which decides what a field's text shows. Two axes, kept apart (C1): the shell never
// touches the translation cache, and the display never touches a label. The choice is per browser,
// like the rest of the editor's preferences, and never leaves it.
//
// The key is the English text itself: t("Add a clip") looks the words up in the dictionary and
// returns them as written when it does not find them, so the interface falls back to English on its
// own and a new string is untranslated from the start. {name} in a string is a hole for a value:
// t("Slicing window {n}", { n: 2 }).

const STORE = "h3take.ui";

// The shell languages. "en" is the base: every label is written in English and the dictionary only
// holds what Chinese says instead.
export const LANGUAGES = ["en", "zh"];

import * as zh from "./i18n-zh.js";

const DICTIONARIES = { en: {}, zh: zh.default };

let language = settings().language;

export function settings() {
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem(STORE) || "{}") || {};
  } catch (_) {}
  return { language: LANGUAGES.includes(saved.language) ? saved.language : "en" };
}

export function saveSettings(next) {
  language = LANGUAGES.includes(next) ? next : "en";
  try {
    localStorage.setItem(STORE, JSON.stringify({ language }));
  } catch (_) {}
  return language;
}

export function current() {
  return language;
}

// One label. The dictionary holds the Chinese for it; anything missing stays English.
export function t(text, vars) {
  const key = String(text ?? "");
  let word = DICTIONARIES[language]?.[key] ?? key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) {
      word = word.split("{" + name + "}").join(String(value));
    }
  }
  return word;
}

// The static labels a page holds: index.html marks each one with the attribute saying which part of
// the element the label is in. Run at load and whenever the shell language changes; anything drawn
// afterwards calls t() as it is built.
export function applyStatic(root = document) {
  for (const el of root.querySelectorAll("[data-i18n]")) el.textContent = t(el.getAttribute("data-i18n"));
  for (const el of root.querySelectorAll("[data-i18n-title]")) el.title = t(el.getAttribute("data-i18n-title"));
  for (const el of root.querySelectorAll("[data-i18n-aria]")) el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria")));
  for (const el of root.querySelectorAll("[data-i18n-placeholder]")) el.placeholder = t(el.getAttribute("data-i18n-placeholder"));
  for (const el of root.querySelectorAll("[data-i18n-tip]")) el.setAttribute("data-tip", t(el.getAttribute("data-i18n-tip")));
}