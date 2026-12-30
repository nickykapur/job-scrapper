"""Is English mandatory for a job? Read from the ad's description.

Konzerta has no structured "languages required" field on job ads (its
language fields are for candidates' CVs), so this reads the text. Built from
the 334 of 2,045 Konzerta Panama ads that mention English (Dec 2026).

Returns one of:
  required      advanced English: "avanzado", fluent, bilingual, B2/C1/C2, native,
                or a level-less "inglés indispensable/obligatorio", or the ad
                itself is written in English
  some          basic or intermediate English listed as a requirement
  plus          English is "deseable", "preferible", "se valorará", "a plus"
  not_needed    the ad says English is not required
  not_mentioned nothing about English
  unknown       no description to read (e.g. LinkedIn when its detail page
                could not be fetched)
"""

from __future__ import annotations

import re
import unicodedata

LABELS = {
    "required": "Advanced English required",
    "some": "Basic/intermediate English",
    "plus": "English a plus",
    "not_needed": "No English needed",
    "not_mentioned": "English not mentioned",
    "unknown": "English: not checked",
}

MENTION = re.compile(r"\b(ingles|english|bilingue|bilingual|bilingues)\b")

# Mentions that are not about the candidate's English.
NOISE = re.compile(
    r"cursos? de ingles|clases de ingles|financiamiento de ingles|beca|traducid[oa]s? al ingles|"
    r"english resume|resume in english|cv en ingles|hoja de vida en ingles|"
    r"plataforma de ingles|academia de ingles")

NOT_NEEDED = re.compile(
    r"no (se )?(requiere|necesita|es necesario|es indispensable|es requisito)\w*[^.;\n]{0,40}ingles|"
    r"ingles[^.;\n]{0,25}no (es )?(requerido|necesario|indispensable|obligatorio)(?! *[,;]? *pero)|"
    r"english (is )?not (required|necessary)|no english (required|needed)")

OPTIONAL = re.compile(
    r"deseable|preferible|preferiblemente|se valorara|valorable|a considerar|un plus|"
    r"(sera|es) un plus|plus|nice to have|preferred|is a plus|desirable|no indispensable|"
    r"opcional|ventaja")

# A high level stated outright.
HIGH = re.compile(
    r"avanzad[oa]|fluid[oa]|fluente|fluent|fluency|dominio|native|nativ[oa]|bilingue|bilingual|"
    r"\b(b2|c1|c2)\b|advanced|proficien(t|cy)|excelente|alto nivel|100 ?%")
# Unmistakably advanced, even next to "intermedio" ("intermedio - avanzado").
TOP = re.compile(r"avanzad[oa]|advanced|\b(b2|c1|c2)\b|nativ[oa]|native|bilingue|bilingual")
# "It's mandatory", with no level.
MUST = re.compile(r"indispensable|obligatori[oa]|excluyente|requerid[oa]|imprescindible|"
                  r"required|mandatory|must")

SOME = re.compile(r"intermedi[oa]|basic[oa]|basic|intermediate|b1|a2|conversacional|tecnico|lectura")

EN_WORDS = set("the and to of in for with you we our your is are will be as on this that "
               "experience requirements skills team work years".split())
ES_WORDS = set("de la el en y para con los las del que se por una un su es como al "
               "experiencia requisitos conocimientos manejo empresa".split())


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def written_in_english(text: str) -> bool:
    words = re.findall(r"[a-z]+", _norm(text))
    if len(words) < 40:
        return False
    en = sum(w in EN_WORDS for w in words)
    es = sum(w in ES_WORDS for w in words)
    return en > 2 * es and en >= 8


def classify_english(title: str, description: str | None) -> str:
    if description is None:
        return "unknown"
    text = _norm(f"{title}\n{description}")
    if written_in_english(description):
        return "required"
    if NOT_NEEDED.search(text):
        return "not_needed"
    best = None
    for m in MENTION.finditer(text):
        # The sentence (or list item) around the mention.
        start = max(text.rfind(".", 0, m.start()), text.rfind("\n", 0, m.start()),
                    text.rfind(";", 0, m.start()), m.start() - 90)
        ends = [i for i in (text.find(".", m.end()), text.find("\n", m.end()),
                            text.find(";", m.end())) if i != -1]
        end = min(ends + [m.end() + 90])
        window = text[start + 1:end]
        if NOISE.search(window):
            continue
        if m.group(1).startswith("bilingu"):
            kind = "plus" if OPTIONAL.search(window) else "required"
        elif OPTIONAL.search(window):
            kind = "plus"
        elif TOP.search(window):
            kind = "required"
        elif SOME.search(window):
            kind = "some"      # the stated level wins over "fluida", "obligatorio"
        elif HIGH.search(window) or MUST.search(window):
            kind = "required"
        else:
            kind = "some"  # "Idioma: inglés" with no level: listed as a requirement
        order = {"required": 3, "some": 2, "plus": 1}
        if best is None or order[kind] > order[best]:
            best = kind
    return best or "not_mentioned"
