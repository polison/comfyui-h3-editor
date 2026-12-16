"""Descriptive fields in two languages: a translation cache in the project, and the lookup a prompt makes.

H3 reads English. A user may write What happens in Chinese. Both can live at once: the field holds whatever the
user wrote, and the cache holds what a language model gave back for each direction, keyed by the text as it was
written, because that is what a screen shows and what the next edit is measured against:

    "translations": { "她走进房间。": { "en": "She walks into the room." } }

When the text is edited, its old key is no longer referenced and is swept at the next save (see prune). A text the
cache does not hold is not an error: the field renders as written, and the take says so (project.untranslated).
"""

import re

EN = "en"
ZH = "zh"
LANGUAGES = (EN, ZH)

# The fields a user writes and a model can carry across. The spoken words are not among them: dialogue is heard
# in the language it is spoken in, whatever the project's own language is.
FIELDS = ("action", "camera", "speaker", "sound", "music")

# A cache of this many entries, and this many characters in one translation.
LIMIT = 2000
MOST = 2000

# Enough han, kana, hangul and CJK punctuation to tell a Chinese field from an English one.
HAN = re.compile(r"[\u3000-\u303e\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef]")


def cjk(text):
    """Does this text carry characters a Chinese speaker would call Chinese."""
    return bool(HAN.search(str(text or "")))


def clean(value):
    """A whole table: each entry keeps its language keys, each translation only text, and nothing that says what the key already says."""
    if not isinstance(value, dict):
        return {}
    out = {}
    for key, entry in value.items():
        text = str(key or "").strip()[:MOST]
        if not text or not isinstance(entry, dict):
            continue
        row = {}
        for lang in LANGUAGES:
            word = str(entry.get(lang) or "").strip()[:MOST]
            if word and word != text:
                row[lang] = word
        if row:
            out[text] = row
        if len(out) >= LIMIT:
            break
    return out


def table(project):
    """The project's cache, whatever shape a hand-edited file left it in."""
    value = (project or {}).get("translations")
    return value if isinstance(value, dict) else {}


def lookup(project, text, lang=EN):
    """The translation the cache holds for one text, or None when it holds none."""
    text = str(text or "")
    entry = table(project).get(text)
    if entry is None:
        entry = table(project).get(text.strip())
    if not isinstance(entry, dict):
        return None
    word = str(entry.get(lang) or "").strip()
    return word or None


def rendered(project, text, lang=EN):
    """One descriptive field as a prompt reads it or a screen shows it: the translation when there is one, the text itself when there is not."""
    text = "" if text is None else str(text)
    return lookup(project, text, lang) or text


def texts(project):
    """Every descriptive string a prompt reads or a screen shows, as the project holds it."""
    yield (project or {}).get("style")
    for member in (project or {}).get("cast") or []:
        yield member.get("description") if isinstance(member, dict) else None
    for clip in (project or {}).get("clips") or []:
        if not isinstance(clip, dict):
            continue
        for field in FIELDS:
            yield clip.get(field)
        config = clip.get("sprite")
        if isinstance(config, dict):
            yield config.get("style")


def keys(project):
    """The texts a cache should hold, stripped and de-duplicated, in the order the project names them."""
    out = []
    seen = set()
    for text in texts(project):
        text = str(text or "").strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def prune(project):
    """The cache with every entry no text uses any more swept away, so an edited field does not leave its old translation behind."""
    keep = set(keys(project))
    out = {}
    for text, entry in table(project).items():
        if str(text).strip() in keep:
            out[text] = entry
    return out


def missing(project, values):
    """The names among these (field, text) pairs whose text holds no English: they render as written."""
    out = []
    for name, value in values:
        text = str(value or "").strip()
        if text and cjk(text) and not lookup(project, text, EN):
            out.append(name)
    return out
