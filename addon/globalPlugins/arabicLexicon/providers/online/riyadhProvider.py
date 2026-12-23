# -*- coding: utf-8 -*-
"""Riyadh Dictionary / Siwar v1 official external API provider.

Base URL:
    https://siwar.ksaa.gov.sa/api/v1/external

Mandatory auth headers (exact lowercase `apikey`):
    apikey: <riyadhApiKey>
    Accept: application/json

Disabled by default when no API key is configured; automatically enabled by
`LexiconEngine` when `riyadhApiKey` is present in NVDA settings.
"""

from __future__ import annotations

from typing import Any
import urllib.error
import urllib.parse

from ... import configSpec
from ...normalizer import extractRoot, normalizeArabic, stripDiacritics
from ..base import BaseProvider, LexiconEntry
from .httpClient import fetchJson, logNetworkWarning

DEFAULT_TIMEOUT_SECONDS = 6.0
SIWAR_V1_BASE_URL = "https://siwar.ksaa.gov.sa/api/v1/external"
PUBLIC_LEXICONS_ENDPOINT = f"{SIWAR_V1_BASE_URL}/public/lexicons"
PUBLIC_SEARCH_ENDPOINT = f"{SIWAR_V1_BASE_URL}/public/search"
PUBLIC_EXAMPLES_ENDPOINT = f"{SIWAR_V1_BASE_URL}/public/examples"


def _extractListPayload(data: Any) -> list[dict[str, Any]]:
	"""Handle either a raw JSON array or a wrapper dict containing a list."""
	if isinstance(data, list):
		return [item for item in data if isinstance(item, dict)]
	if isinstance(data, dict):
		for key in ("data", "results", "items", "lexicons", "entries"):
			val = data.get(key)
			if isinstance(val, list):
				return [item for item in val if isinstance(item, dict)]
	return []


def _formatMorphPattern(pos: str, pattern: str) -> str:
	parts = [p.strip() for p in (pos, pattern) if p and p.strip()]
	return " — ".join(parts)


def _extractDefinitions(senses: Any) -> list[str]:
	if not isinstance(senses, list):
		return []
	defs: list[str] = []
	for sense in senses:
		if isinstance(sense, str):
			text = sense.strip()
			if text:
				defs.append(text)
		elif isinstance(sense, dict):
			text = str(sense.get("definition") or sense.get("gloss") or "").strip()
			if text:
				defs.append(text)
	return defs


class RiyadhProvider(BaseProvider):
	"""Queries KSAA Siwar v1 external public dictionary API."""

	name = "riyadh"
	providerId = "riyadh"
	displayName = "معجم الرياض للغة العربية المعاصرة"
	isOnline = True
	enabledByDefault = False

	def __init__(
		self,
		timeout: float = DEFAULT_TIMEOUT_SECONDS,
		apiKey: str | None = None,
		lexiconIds: list[str] | None = None,
	) -> None:
		self.timeout = timeout
		self._explicitApiKey = apiKey
		self.lexiconIds = [lid.strip() for lid in (lexiconIds or []) if lid.strip()]

	def _getApiKey(self) -> str:
		if self._explicitApiKey is not None:
			return self._explicitApiKey.strip()
		return str(configSpec.getSetting("riyadhApiKey", "") or "").strip()

	def hasApiKey(self) -> bool:
		return bool(self._getApiKey())

	def _buildAuthHeaders(self, apiKey: str) -> dict[str, str]:
		return {
			"apikey": apiKey,
			"Accept": "application/json",
		}

	def _handleHttpError(self, exc: urllib.error.HTTPError, context: str) -> None:
		if exc.code == 401:
			logNetworkWarning(
				f"arabicLexicon Siwar API 401 ({context}): مفتاح سوار غير صالح أو منتهي الصلاحية أو استُنفد حد الاستدعاءات."
			)
		elif exc.code in (400, 403):
			logNetworkWarning(f"arabicLexicon Siwar API HTTP {exc.code} ({context}): {exc}")
		else:
			logNetworkWarning(f"arabicLexicon Siwar API HTTP {exc.code} ({context}): {exc}")

	def fetchPublicLexicons(self, apiKey: str | None = None) -> list[dict[str, Any]]:
		"""Call GET /public/lexicons and return metadata for available public lexicons.

		Raises urllib.error.HTTPError / URLError / ValueError on failure so callers
		such as the settings 'Test Siwar Key' button can report exact status.
		"""
		key = (apiKey if apiKey is not None else self._getApiKey()).strip()
		if not key:
			raise ValueError("مفتاح API لمنصة سوار غير مدخل.")
		data = fetchJson(
			PUBLIC_LEXICONS_ENDPOINT,
			headers=self._buildAuthHeaders(key),
			timeout=self.timeout,
		)
		return _extractListPayload(data)

	def _fetchExamplesMap(self, word: str, apiKey: str) -> dict[tuple[str, str], list[str]]:
		"""Fetch optional usage examples from GET /public/examples safely."""
		params = urllib.parse.urlencode({"query": word})
		url = f"{PUBLIC_EXAMPLES_ENDPOINT}?{params}"
		try:
			data = fetchJson(url, headers=self._buildAuthHeaders(apiKey), timeout=self.timeout)
		except urllib.error.HTTPError as exc:
			self._handleHttpError(exc, f"examples:{word}")
			return {}
		except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
			logNetworkWarning(f"arabicLexicon Siwar examples error for '{word}': {exc}")
			return {}

		examplesMap: dict[tuple[str, str], list[str]] = {}
		for item in _extractListPayload(data):
			lemma = str(item.get("lemma") or "").strip()
			lexiconName = str(item.get("lexiconName") or "").strip()
			rawExamples = item.get("examples")
			if not isinstance(rawExamples, list):
				continue
			cleanExamples = [str(ex).strip() for ex in rawExamples if str(ex).strip()]
			if not cleanExamples:
				continue
			normLemma = normalizeArabic(lemma)
			if normLemma:
				key = (normLemma, lexiconName)
				examplesMap.setdefault(key, []).extend(cleanExamples)
				# Also store wildcard fallback keyed by lemma alone.
				fallbackKey = (normLemma, "")
				if fallbackKey not in examplesMap:
					examplesMap[fallbackKey] = list(cleanExamples)
		return examplesMap

	def _executeSearch(self, word: str, mode: str, apiKey: str, limit: int) -> list[LexiconEntry]:
		queryParams: dict[str, str] = {"query": word}
		if self.lexiconIds:
			queryParams["lexiconIds"] = ",".join(self.lexiconIds)
		url = f"{PUBLIC_SEARCH_ENDPOINT}?{urllib.parse.urlencode(queryParams)}"

		try:
			data = fetchJson(url, headers=self._buildAuthHeaders(apiKey), timeout=self.timeout)
		except urllib.error.HTTPError as exc:
			self._handleHttpError(exc, f"search:{word}")
			return []
		except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
			logNetworkWarning(f"arabicLexicon Siwar search error for '{word}': {exc}")
			return []

		rawItems = _extractListPayload(data)
		if not rawItems:
			return []

		examplesMap: dict[tuple[str, str], list[str]] = {}
		if mode in ("detailed", "root", "entry"):
			examplesMap = self._fetchExamplesMap(word, apiKey)

		entries: list[LexiconEntry] = []
		for item in rawItems[:limit]:
			lexiconName = str(item.get("lexiconName") or self.displayName).strip()
			lemma = str(item.get("lemma") or word).strip()
			nonDiac = str(item.get("nonDiacriticsLemma") or "").strip()
			pos = str(item.get("pos") or "").strip()
			pattern = str(item.get("pattern") or "").strip()
			root = str(item.get("root") or "").strip()
			definitions = _extractDefinitions(item.get("senses"))
			if not definitions:
				continue

			normLemma = normalizeArabic(nonDiac or lemma)
			examples = (
				examplesMap.get((normLemma, lexiconName))
				or examplesMap.get((normalizeArabic(lemma), lexiconName))
				or examplesMap.get((normLemma, ""))
				or []
			)
			# Deduplicate while preserving order.
			examples = list(dict.fromkeys(examples))

			morphPattern = _formatMorphPattern(pos, pattern)
			if root:
				citation = f"{lexiconName}، مدخل ({lemma})، جذر ({root})"
			else:
				citation = f"{lexiconName}، مدخل ({lemma})"

			entries.append(
				LexiconEntry(
					source=lexiconName,
					headword=lemma,
					headwordNormalized=normLemma,
					root=root,
					pattern=morphPattern,
					meanings=definitions,
					examples=examples,
					reference=citation,
					provider="online",
					matchType="root" if mode == "root" else "online",
					shortSummary=definitions[0],
					providerId=self.providerId,
				)
			)
		return entries

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		lookupWord = stripDiacritics(query or "").strip()
		if not lookupWord:
			return []

		apiKey = self._getApiKey()
		if not apiKey:
			return []

		entries = self._executeSearch(lookupWord, mode, apiKey, limit)
		if not entries and mode == "root":
			extracted = extractRoot(lookupWord)
			if extracted and normalizeArabic(extracted) != normalizeArabic(lookupWord):
				entries = self._executeSearch(extracted, mode, apiKey, limit)
		return entries
