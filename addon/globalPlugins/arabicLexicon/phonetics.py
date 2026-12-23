# -*- coding: utf-8 -*-
"""Letter-by-letter Arabic vocalized spelling (phonetic diacritic readout)."""

from __future__ import annotations

import re

DIACRITICS_ANY_RE = re.compile(r"[\u064B-\u065F\u0670]")

LETTER_NAMES: dict[str, str] = {
	"ا": "ألف",
	"أ": "همزة على ألف",
	"إ": "همزة تحت ألف",
	"آ": "ألف ممدودة",
	"ٱ": "ألف وصل",
	"ب": "باء",
	"ت": "تاء",
	"ث": "ثاء",
	"ج": "جيم",
	"ح": "حاء",
	"خ": "خاء",
	"د": "دال",
	"ذ": "ذال",
	"ر": "راء",
	"ز": "زاي",
	"س": "سين",
	"ش": "شين",
	"ص": "صاد",
	"ض": "ضاد",
	"ط": "طاء",
	"ظ": "ظاء",
	"ع": "عين",
	"غ": "غين",
	"ف": "فاء",
	"ق": "قاف",
	"ك": "كاف",
	"ل": "لام",
	"م": "ميم",
	"ن": "نون",
	"ه": "هاء",
	"ة": "تاء مربوطة",
	"و": "واو",
	"ؤ": "همزة على واو",
	"ي": "ياء",
	"ى": "ألف مقصورة",
	"ئ": "همزة على ياء",
	"ء": "همزة على السطر",
}

VOWEL_LABELS: dict[str, str] = {
	"\u064E": "مفتوحة",      # Fatḥa
	"\u064F": "مضمومة",      # Ḍamma
	"\u0650": "مكسورة",      # Kasra
	"\u0652": "ساكنة",       # Sukūn
	"\u064B": "تنوين فتح",   # Tanwīn fatḥ
	"\u064C": "تنوين ضم",    # Tanwīn ḍamm
	"\u064D": "تنوين كسر",   # Tanwīn kasr
	"\u0670": "ألف خنجرية",  # Dagger alef
}

SHADDA = "\u0651"
TATWEEL = "\u0640"


def hasDiacritics(word: str) -> bool:
	"""Return True if the string contains at least one Arabic vowel/diacritic mark."""
	return bool(word and DIACRITICS_ANY_RE.search(word))


def spellWithDiacritics(word: str) -> str:
	"""Convert a vocalized Arabic word into clear spoken letter+diacritic descriptions.

	Handles both Unicode orderings of shadda + vowel (e.g. `رّ`+`ِ` and `رِ`+`ّ`).
	Example:
		"شُغِفَ" -> "شين مضمومة، غين مكسورة، فاء مفتوحة"
		"مُحَرِّك" -> "ميم مضمومة، حاء مفتوحة، راء مشددة مكسورة، كاف"
	"""
	if not word or not word.strip():
		return ""

	text = word.strip()
	parts: list[str] = []
	i = 0
	length = len(text)

	while i < length:
		ch = text[i]
		if ch == TATWEEL or ch.isspace():
			i += 1
			continue

		if ch in LETTER_NAMES:
			name = LETTER_NAMES[ch]
			hasShadda = False
			vowels: list[str] = []
			j = i + 1
			while j < length and (text[j] == SHADDA or text[j] in VOWEL_LABELS or text[j] == TATWEEL):
				mark = text[j]
				if mark == SHADDA:
					hasShadda = True
				elif mark in VOWEL_LABELS:
					label = VOWEL_LABELS[mark]
					if label not in vowels:
						vowels.append(label)
				j += 1

			tokens = [name]
			if hasShadda:
				tokens.append("مشددة")
			tokens.extend(vowels)
			parts.append(" ".join(tokens))
			i = j
			continue

		# Skip standalone combining marks if preceded by non-Arabic chars.
		if ch == SHADDA or ch in VOWEL_LABELS:
			i += 1
			continue

		i += 1

	return "، ".join(parts)
