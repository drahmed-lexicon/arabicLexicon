# -*- coding: utf-8 -*-
"""Almaany Arabic-Arabic online dictionary provider using stdlib html.parser.

Disabled by default because Almaany commonly blocks non-browser requests with
HTTP 403 (Cloudflare). Users can still enable it manually from Pack Manager.
"""

from __future__ import annotations

from html.parser import HTMLParser
import re
import urllib.error
import urllib.parse

from ...normalizer import normalizeArabic, stripDiacritics
from ..base import BaseProvider, LexiconEntry
from .httpClient import fetchText, logNetworkWarning

DEFAULT_TIMEOUT_SECONDS = 6.0
ALMAANY_BASE_URL = "https://www.almaany.com/ar/dict/ar-ar/"


class _AlmaanyHtmlParser(HTMLParser):
	"""Extracts ordered Arabic definitions from Almaany dictionary result pages."""

	def __init__(self) -> None:
		super().__init__()
		self._inSkip = False
		self._inResultList = False
		self._listDepth = 0
		self._inItem = False
		self._itemBuf: list[str] = []
		self.definitions: list[str] = []

	def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
		if tag in ("script", "style", "noscript"):
			self._inSkip = True
			return
		if self._inSkip:
			return
		attrMap = dict(attrs)
		cls = (attrMap.get("class") or "").lower()
		elemId = (attrMap.get("id") or "").lower()

		if tag in ("ol", "ul") and (
			"meaning" in cls or "result" in cls or "meaning" in elemId or "panel-body" in cls
		):
			self._inResultList = True
			self._listDepth += 1
		elif self._inResultList and tag in ("ol", "ul"):
			self._listDepth += 1
		elif self._inResultList and tag == "li":
			self._inItem = True
			self._itemBuf = []
		elif not self._inResultList and tag == "li" and "meaning" in cls:
			self._inItem = True
			self._itemBuf = []

	def handle_endtag(self, tag: str) -> None:
		if tag in ("script", "style", "noscript"):
			self._inSkip = False
			return
		if self._inItem and tag == "li":
			text = re.sub(r"\s+", " ", "".join(self._itemBuf)).strip()
			if len(text) >= 10 and re.search(r"[\u0621-\u064A]", text):
				self.definitions.append(text)
			self._inItem = False
			self._itemBuf = []
		elif self._inResultList and tag in ("ol", "ul"):
			self._listDepth = max(0, self._listDepth - 1)
			if self._listDepth == 0:
				self._inResultList = False

	def handle_data(self, data: str) -> None:
		if self._inItem and not self._inSkip:
			self._itemBuf.append(data)


class AlmaanyProvider(BaseProvider):
	"""Queries Almaany Arabic-Arabic dictionary with clean HTML parsing."""

	name = "almaany"
	providerId = "almaany"
	displayName = "معجم المعاني الجامع (أونلاين)"
	isOnline = True
	enabledByDefault = False

	def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
		self.timeout = timeout

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		lookupWord = stripDiacritics(query or "").strip()
		if not lookupWord:
			return []

		encoded = urllib.parse.quote(lookupWord)
		url = f"{ALMAANY_BASE_URL}{encoded}/"

		try:
			htmlDoc = fetchText(
				url,
				headers={"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"},
				timeout=self.timeout,
			)
		except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
			logNetworkWarning(f"arabicLexicon AlmaanyProvider error for '{lookupWord}': {exc}")
			return []

		parser = _AlmaanyHtmlParser()
		parser.feed(htmlDoc)
		meanings = list(dict.fromkeys(parser.definitions))[:8]
		if not meanings:
			return []

		return [
			LexiconEntry(
				source=self.displayName,
				headword=lookupWord,
				headwordNormalized=normalizeArabic(lookupWord),
				root="",
				pattern="عربي - عربي (أونلاين)",
				meanings=meanings,
				examples=[],
				reference=f"{self.displayName}، مادة ({lookupWord}) — {url}",
				provider="online",
				matchType="root" if mode == "root" else "online",
				shortSummary=meanings[0],
				providerId=self.providerId,
			)
		][:limit]
