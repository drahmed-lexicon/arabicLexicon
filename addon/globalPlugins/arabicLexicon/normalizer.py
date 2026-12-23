# -*- coding: utf-8 -*-
"""Arabic text normalization, diacritics stripping, and ISRI-based root extraction."""

from __future__ import annotations

import re

# Arabic harakat/tashkeel (Fathatan..Sukun + Superscript Alef).
DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670]")
# Tatweel / Kashida.
TATWEEL_RE = re.compile(r"\u0640")
# Matches a contiguous Arabic word (allowing internal diacritics/tatweel).
ARABIC_WORD_RE = re.compile(r"[\u0621-\u064A\u064B-\u065F\u0670\u0640\u0671]+")
# Whitespace normalization.
MULTI_SPACE_RE = re.compile(r"\s+")

# Compound and simple prefixes (ordered longest-first).
PREFIXES_3: tuple[str, ...] = ("وال", "بال", "كال", "فال", "يست", "مست", "تست", "نست", "است", "لل")
PREFIXES_2: tuple[str, ...] = ("ال", "مت", "ست", "سي", "سن", "يت", "تت", "نت", "ول", "فل", "بل", "كل")
PREFIXES_1: tuple[str, ...] = ("و", "ف", "ب", "ك", "ل", "ت", "ن", "ي", "م", "ا")

# Suffixes (ordered longest-first, on normalized Arabic where ة -> ه).
SUFFIXES_3: tuple[str, ...] = ("تان", "تين", "كما", "هما", "تكم", "تهم", "ونه", "ينه")
SUFFIXES_2: tuple[str, ...] = ("ون", "ين", "ات", "ان", "ها", "هم", "هن", "كم", "كن", "نا", "تم", "تن", "وا", "اء")
SUFFIXES_1: tuple[str, ...] = ("ه", "ي", "ك", "ت", "ن")

# All light prefixes kept for lemma/candidate generation.
LIGHT_PREFIXES: tuple[str, ...] = (
	"وال",
	"بال",
	"كال",
	"فال",
	"لل",
	"ال",
	"يست",
	"مست",
	"است",
	"مت",
	"ت",
	"ن",
	"ي",
	"م",
)

LIGHT_SUFFIXES: tuple[str, ...] = (
	"تان",
	"تين",
	"ون",
	"ين",
	"ات",
	"ان",
	"ها",
	"هم",
	"هن",
	"كم",
	"كن",
	"نا",
	"تم",
	"تن",
	"اء",
	"ه",
	"ة",
	"ي",
)


def stripDiacritics(text: str) -> str:
	"""Remove Arabic diacritics (tashkeel) and tatweel from text."""
	if not text:
		return ""
	cleaned = TATWEEL_RE.sub("", text)
	return DIACRITICS_RE.sub("", cleaned)


def removeTatweel(text: str) -> str:
	"""Remove tatweel (kashida) characters while preserving diacritics."""
	if not text:
		return ""
	return TATWEEL_RE.sub("", text)


def normalizeArabic(text: str) -> str:
	"""Normalize Arabic text for search matching without mutating display text.

	Transformations:
	- Removes diacritics and tatweel.
	- Unifies Alef variants (أ إ آ ٱ) -> ا.
	- Normalizes Alef Maqsura (ى) -> ي.
	- Normalizes Ta Marbuta (ة) -> ه.
	"""
	if not text:
		return ""
	value = stripDiacritics(text)
	value = re.sub(r"[أإآٱ]", "ا", value)
	value = value.replace("ى", "ي")
	value = value.replace("ة", "ه")
	value = MULTI_SPACE_RE.sub(" ", value).strip()
	return value


def extractFirstArabicWord(rawText: str) -> str:
	"""Extract the first valid Arabic word from captured text."""
	if not rawText:
		return ""
	match = ARABIC_WORD_RE.search(rawText)
	if not match:
		return ""
	word = removeTatweel(match.group(0)).strip()
	if not stripDiacritics(word):
		return ""
	return word


def normalizeRoot(rootText: str) -> str:
	"""Normalize a root string into compact letters without spaces or diacritics."""
	return normalizeArabic(rootText).replace(" ", "")


def _appendUnique(items: list[str], value: str) -> None:
	if value and value not in items:
		items.append(value)


def _matchMorphologicalPattern(token: str) -> str:
	"""Match standard Arabic morphological patterns (ISRI-style) to extract a 3- or 4-letter root."""
	n = len(token)
	if n <= 3:
		return token

	# 7-letter patterns
	if n == 7:
		# استفعال (استغفار -> غفر)
		if token.startswith("است") and token[5] == "ا":
			return token[3] + token[4] + token[6]
		# مستفعل + ه (مستغفره -> غفر)
		if token.startswith("مست") and token.endswith("ه"):
			return token[3:6]

	# 6-letter patterns
	if n == 6:
		# استفعل / مستفعل / يستفعل / تستفعل / نستفعل
		if token[:3] in ("است", "مست", "يست", "تست", "نست"):
			return token[3:6]
		# افتعال (اجتماع -> جمع، استماع -> سمع)
		if token[0] == "ا" and token[2] == "ت" and token[4] == "ا":
			return token[1] + token[3] + token[5]
		# انفعال (انكسار -> كسر)
		if token.startswith("ان") and token[4] == "ا":
			return token[2] + token[3] + token[5]
		# مفاعلة (مكاتبه -> كتب)
		if token[0] == "م" and token[2] == "ا" and token[5] == "ه":
			return token[1] + token[3] + token[4]
		# تفعيلة / تفعله (تعليمه -> علم)
		if token[0] == "ت" and token[3] == "ي" and token[5] == "ه":
			return token[1] + token[2] + token[4]
		# مفعولة (مكتوبه / معلومه -> كتب / علم)
		if token[0] == "م" and token[3] == "و" and token[5] == "ه":
			return token[1] + token[2] + token[4]
		# افعيلال / تفاعيل
		if token[0] == "ت" and token[2] == "ا" and token[4] == "ي":
			return token[1] + token[3] + token[5]

	# 5-letter patterns
	if n == 5:
		# مفعول (مكتوب -> كتب، معلوم -> علم، مشغوف -> شغف)
		if token[0] == "م" and token[3] == "و":
			return token[1] + token[2] + token[4]
		# مفعلة (مكتبه -> كتب، مدرسه -> درس، معجبه -> عجب)
		if token[0] == "م" and token[4] == "ه":
			return token[1] + token[2] + token[3]
		# تفعيل (تعليم -> علم، تفصيل -> فصل)
		if token[0] == "ت" and token[3] == "ي":
			return token[1] + token[2] + token[4]
		# تفاعل (تعاون -> عون، تكاتب -> كتب)
		if token[0] == "ت" and token[2] == "ا":
			return token[1] + token[3] + token[4]
		# مفاعل (مكاتب -> كتب، معالم -> علم)
		if token[0] == "م" and token[2] == "ا":
			return token[1] + token[3] + token[4]
		# فعلاء (علماء -> علم، حكماء -> حكم، فصحاء -> فصح)
		if token.endswith("اء"):
			return token[:3]
		# فعالة (كتابه -> كتب، قراءه -> قرا، فصاحه -> فصح)
		if token[2] == "ا" and token[4] == "ه":
			return token[0] + token[1] + token[3]
		# فعيلة / فعولة (حقيقه -> حقق، عقوبه -> عقب، كتيبه -> كتب)
		if token[2] in ("ي", "و") and token[4] == "ه":
			return token[0] + token[1] + token[3]
		# فاعلة (كاتبه -> كتب، عالمه -> علم)
		if token[1] == "ا" and token[4] == "ه":
			return token[0] + token[2] + token[3]
		# فعلان (غفران -> غفر، عرفان -> عرف)
		if token.endswith("ان"):
			return token[:3]
		# افتعل (اجتمع -> جمع، استمع -> سمع)
		if token[0] == "ا" and token[2] == "ت":
			return token[1] + token[3] + token[4]
		# انفعل (انكسر -> كسر، انطلق -> طلق)
		if token.startswith("ان"):
			return token[2:5]
		# تفعلل / مفعّل / متفعل
		if token.startswith("مت"):
			return token[2:5]
		# أفعال (اعلام -> علم، احكام -> حكم)
		if token[0] == "ا" and token[3] == "ا":
			return token[1] + token[2] + token[4]

	# 4-letter patterns
	if n == 4:
		# فاعل (كاتب -> كتب، عالم -> علم، عاقل -> عقل)
		if token[1] == "ا":
			return token[0] + token[2] + token[3]
		# فعيل / فعول / فعال (عليم -> علم، شغوف -> شغف، غفور -> غفر، كتاب -> كتب)
		if token[2] in ("ي", "و", "ا"):
			return token[0] + token[1] + token[3]
		# مفعل (مكتب -> كتب، معجم -> عجم، منطق -> نطق، معقل -> عقل)
		if token[0] in ("م", "ت", "ي", "ن", "ا"):
			return token[1:4]
		# فعلة (رحمه -> رحم، حكمه -> حكم، كلمه -> كلم)
		if token[3] in ("ه", "ي", "ا"):
			return token[:3]

	return token


def _stripAffixesStep(token: str) -> str:
	"""Iteratively strip Arabic prefixes and suffixes following ISRI ordering."""
	cur = token

	# 1. Strip definite / conjunctive prefixes first (وال، بال، كال، فال، لل، ال).
	for pref in ("وال", "بال", "كال", "فال", "لل", "ال"):
		if cur.startswith(pref) and len(cur) - len(pref) >= 3:
			cur = cur[len(pref) :]
			break

	# 2. Check full-word morphological patterns BEFORE aggressive suffix stripping
	#    so words like مكتبة (مفعلة), علماء (فعلاء), استغفار (استفعال) match cleanly.
	matched = _matchMorphologicalPattern(cur)
	if len(matched) == 3:
		return matched

	# 3. Strip 3-char / 2-char suffixes while keeping at least 3 chars.
	for sufGroup in (SUFFIXES_3, SUFFIXES_2):
		stripped = False
		for suf in sufGroup:
			if cur.endswith(suf) and len(cur) - len(suf) >= 3:
				cur = cur[: -len(suf)]
				stripped = True
				break
		if stripped:
			matched = _matchMorphologicalPattern(cur)
			if len(matched) == 3:
				return matched

	# 4. Strip verbal/derivational 3-char and 2-char prefixes (يست، مست، است، مت، ...).
	for prefGroup in (PREFIXES_3, PREFIXES_2):
		for pref in prefGroup:
			if cur.startswith(pref) and len(cur) - len(pref) >= 3:
				cur = cur[len(pref) :]
				break

	matched = _matchMorphologicalPattern(cur)
	if len(matched) == 3:
		return matched

	# 5. Strip single-char suffix (ه/ي/ك/ت/ن) and re-check patterns.
	for suf in SUFFIXES_1:
		if cur.endswith(suf) and len(cur) - 1 >= 3:
			cand = cur[:-1]
			matched = _matchMorphologicalPattern(cand)
			if len(matched) == 3:
				return matched
			cur = cand
			break

	# 6. Strip single-char prefix (و/ف/ب/ك/ل/ت/ن/ي/م/ا) if still > 3 chars.
	for _ in range(2):
		if len(cur) <= 3:
			break
		matched = _matchMorphologicalPattern(cur)
		if len(matched) == 3:
			return matched
		changed = False
		for pref in PREFIXES_1:
			if cur.startswith(pref) and len(cur) - 1 >= 3:
				cur = cur[1:]
				changed = True
				break
		if not changed:
			break

	return _matchMorphologicalPattern(cur)


def extractRoot(word: str) -> str:
	"""Extract the primary normalized Arabic root (3- or 4-letter) using ISRI rules."""
	norm = normalizeArabic(word)
	if not norm:
		return ""
	# If input already looks like a spaced root (e.g. "ش غ ف"), compact directly.
	parts = norm.split()
	if len(parts) in (3, 4) and all(len(p) == 1 for p in parts):
		return "".join(parts)

	token = parts[0]
	if len(token) <= 3:
		return token

	root = _stripAffixesStep(token)
	# Normalize trailing hamza-on-line to alef for 3-letter root matching (e.g. قراء -> قرا).
	if len(root) == 3 and root[2] == "ء":
		root = root[:2] + "ا"
	return root


def generateLemmaCandidates(word: str) -> list[str]:
	"""Generate normalized lemma forms (stripped of clitics/inflections, before root reduction)."""
	norm = normalizeArabic(word)
	if not norm:
		return []
	token = norm.split()[0]
	lemmas: list[str] = []
	_appendUnique(lemmas, token)

	# Strip leading clitics/definite article.
	baseForms = [token]
	for pref in ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ف", "ب", "ك", "ل"):
		if token.startswith(pref) and len(token) - len(pref) >= 3:
			stripped = token[len(pref) :]
			_appendUnique(lemmas, stripped)
			_appendUnique(baseForms, stripped)

	# Strip inflectional suffixes from base forms.
	for form in list(baseForms):
		for suf in LIGHT_SUFFIXES:
			sufNorm = normalizeArabic(suf)
			if sufNorm and form.endswith(sufNorm) and len(form) - len(sufNorm) >= 3:
				_appendUnique(lemmas, form[: -len(sufNorm)])

	return lemmas


def generateRootCandidates(word: str) -> list[str]:
	"""Generate ordered normalized root candidates using the ISRI root extractor."""
	norm = normalizeArabic(word)
	if not norm:
		return []

	roots: list[str] = []
	primary = extractRoot(word)
	_appendUnique(roots, primary)

	# Also extract roots from clitic-stripped lemmas for extra coverage.
	for lemma in generateLemmaCandidates(word):
		candRoot = extractRoot(lemma)
		_appendUnique(roots, candRoot)
		if len(candRoot) == 3 and candRoot.endswith("ء"):
			_appendUnique(roots, candRoot[:2] + "ا")

	# Handle compact root input like "ش غ ف".
	compact = normalizeRoot(word)
	if 2 <= len(compact) <= 4:
		_appendUnique(roots, compact)

	return roots


def generateStemCandidates(word: str) -> list[str]:
	"""Return ordered deduplicated normalized lemmas followed by ISRI root candidates."""
	candidates: list[str] = []
	for item in generateLemmaCandidates(word):
		_appendUnique(candidates, item)
	for item in generateRootCandidates(word):
		_appendUnique(candidates, item)
	return candidates


def applyDiacriticsMode(text: str, mode: str, isHeadword: bool = False) -> str:
	"""Apply the user's preferred diacritics display mode to a piece of text."""
	if not text:
		return ""
	if mode == "none":
		return stripDiacritics(text)
	if mode == "partial":
		return text if isHeadword else stripDiacritics(text)
	return text
