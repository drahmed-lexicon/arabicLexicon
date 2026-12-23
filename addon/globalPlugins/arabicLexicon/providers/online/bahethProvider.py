# -*- coding: utf-8 -*-
"""Al-Baheth Al-Arabi classical Arabic root online provider.

Disabled by default because the endpoint currently presents a self-signed SSL
certificate and returns HTTP 404. Users may enable it manually if it returns.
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
BAHETH_BASE_URL = "https://www.baheth.info/all.jsp"


class _BahethHtmlParser(HTMLParser):
	"""Extracts classical dictionary paragraphs from Baheth HTML responses."""

	def __init__(self) -> None:
		super().__init__()
		self._inSkip = False
		self._inBlock = False
		self._buf: list[str] = []
		self.paragraphs: list[str] = []

	def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
		if tag in ("script", "style", "noscript", "form", "nav"):
			self._inSkip = True
			return
		if self._inSkip:
			return
		attrMap = dict(attrs)
		cls = (attrMap.get("class") or "").lower()
		if tag in ("div", "p", "td") and any(k in cls for k in ("result", "content", "meaning", "text")):
			self._inBlock = True
			self._buf = []

	def handle_endtag(self, tag: str) -> None:
		if tag in ("script", "style", "noscript", "form", "nav"):
			self._inSkip = False
			return
		if self._inBlock and tag in ("div", "p", "td"):
			text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
			if len(text) >= 15 and re.search(r"[\u0621-\u064A]", text):
				self.paragraphs.append(text[:600])
			self._inBlock = False
			self._buf = []

	def handle_data(self, data: str) -> None:
		if self._inBlock and not self._inSkip:
			self._buf.append(data)


class BahethProvider(BaseProvider):
	"""Queries Al-Baheth Al-Arabi for classical Arabic roots and citations."""

	name = "baheth"
	providerId = "baheth"
	displayName = "الباحث العربي (تراثي أونلاين)"
	isOnline = True
	enabledByDefault = False

	def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
		self.timeout = timeout

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		lookupWord = stripDiacritics(query or "").strip()
		if not lookupWord:
			return []

		params = urllib.parse.urlencode({"term": lookupWord})
		url = f"{BAHETH_BASE_URL}?{params}"

		try:
			htmlDoc = fetchText(
				url,
				headers={"Accept": "text/html,application/xhtml+xml"},
				timeout=self.timeout,
			)
		except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
			logNetworkWarning(f"arabicLexicon BahethProvider error for '{lookupWord}': {exc}")
			return []

		parser = _BahethHtmlParser()
		parser.feed(htmlDoc)
		meanings = list(dict.fromkeys(parser.paragraphs))[:6]
		if not meanings:
			return []

		return [
			LexiconEntry(
				source=self.displayName,
				headword=lookupWord,
				headwordNormalized=normalizeArabic(lookupWord),
				root=lookupWord if mode == "root" else "",
				pattern="جذر تراثي (أونلاين)",
				meanings=meanings,
				examples=[],
				reference=f"{self.displayName}، مادة ({lookupWord}) — {url}",
				provider="online",
				matchType="root" if mode == "root" else "online",
				shortSummary=meanings[0],
				providerId=self.providerId,
			)
		][:limit]
