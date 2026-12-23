# -*- coding: utf-8 -*-
"""Zero-dependency Word (.docx) and Shamela (.htm/.html/.txt/.db) dictionary importer.

Uses only Python standard library modules (`zipfile`, `xml.etree.ElementTree`,
`html.parser`, `re`, `json`, and optional `sqlite3`). Designed to run both
from CLI (`scripts/pack_builder.py`) and directly inside NVDA where `sqlite3`
may be omitted from the embedded Python runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import json
import os
import re
from typing import Any, Iterable, Optional
import xml.etree.ElementTree as ET
import zipfile

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

from ..normalizer import generateStemCandidates, normalizeArabic, normalizeRoot, stripDiacritics

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

# Shamela page markers and footnote separator cleaners (preserve Arabic diacritics).
_SHAMELA_PAGE_VOL_RE = re.compile(r"\(\s*\d+\s*/\s*\d+\s*\)")
_SHAMELA_PAGE_LABEL_RE = re.compile(r"\[\s*ص\s*:?\s*\d+\s*\]")
_SHAMELA_SEPARATOR_RE = re.compile(r"(?m)^\s*[_\-=─═]{3,}\s*$")
_INLINE_SEPARATOR_RE = re.compile(r"[_\-=─═]{4,}")
_MULTI_SPACES_RE = re.compile(r"[ \t]{2,}")

# Bracket / lexical headword starter patterns.
_BRACKET_PATTERNS: tuple[re.Pattern[str], ...] = (
	re.compile(r"^\s*مادة\s*\(([^)]{1,45})\)\s*[:\-—–]?\s*(.*)$"),
	re.compile(r"^\s*\[([^\]]{1,45})\]\s*[:\-—–]?\s*(.*)$"),
	re.compile(r"^\s*\(([^)]{1,45})\)\s*[:\-—–]?\s*(.*)$"),
	re.compile(r"^\s*«([^»]{1,45})»\s*[:\-—–]?\s*(.*)$"),
	re.compile(r"^\s*[•●▪*]\s*([^:\-—–\n]{1,45})\s*[:\-—–]\s*(.*)$"),
)

# Explicit root extraction patterns inside entry title or first line.
_ROOT_MARKER_RE = re.compile(r"مادة\s*\(([^)]{1,25})\)")
_SPACED_ROOT_RE = re.compile(r"^\s*([\u0621-\u064A]\s+[\u0621-\u064A]\s+[\u0621-\u064A](?:\s+[\u0621-\u064A])?)\s*$")
_ARABIC_HEADING_STYLE_RE = re.compile(r"(?:heading|عنوان)\s*([1-6])?", re.IGNORECASE)
_FIRST_SENTENCE_RE = re.compile(r"^(.{12,240}?[.!؟\n])")
# Taxonomy labels used as dividers in classical dictionaries (e.g., فصل الشين, باب الباء, حرف الكاف).
_TAXONOMY_PREFIX_RE = re.compile(r"^(?:فصل|باب|حرف)\s+[^:\-—–]+?\s*[:\-—–]\s*(.+)$")
_TAXONOMY_ONLY_RE = re.compile(r"^(?:فصل|باب|حرف)\s+(?:ال)?[\u0621-\u064A]+(?:\s+(?:ال)?[\u0621-\u064A]+){0,2}$")


@dataclass
class DocumentBlock:
	"""Normalized paragraph or heading extracted from Word/HTML/TXT."""

	text: str
	headingLevel: int = 0
	startsBold: bool = False
	leadingBold: str = ""


def cleanShamelaText(text: str) -> str:
	"""Remove Shamela page numbers and footnote rules while preserving diacritics."""
	if not text:
		return ""
	cleaned = _SHAMELA_PAGE_VOL_RE.sub(" ", text)
	cleaned = _SHAMELA_PAGE_LABEL_RE.sub(" ", cleaned)
	cleaned = _SHAMELA_SEPARATOR_RE.sub("", cleaned)
	cleaned = _INLINE_SEPARATOR_RE.sub(" ", cleaned)
	cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")

	outLines: list[str] = []
	for line in cleaned.split("\n"):
		compact = _MULTI_SPACES_RE.sub(" ", line).strip()
		if compact:
			outLines.append(compact)
	return "\n".join(outLines)


def _extractBoldFlag(rPr: Optional[ET.Element]) -> bool:
	if rPr is None:
		return False
	bElem = rPr.find(f"{_W_NS}b")
	if bElem is None:
		return False
	val = bElem.attrib.get(f"{_W_NS}val")
	if val is None:
		return True
	return val.lower() not in ("0", "false", "off", "none")


def _detectHeadingLevel(pPr: Optional[ET.Element]) -> int:
	if pPr is None:
		return 0
	pStyle = pPr.find(f"{_W_NS}pStyle")
	if pStyle is None:
		return 0
	styleVal = (pStyle.attrib.get(f"{_W_NS}val") or "").strip()
	if not styleVal:
		return 0
	if styleVal.lower() == "title":
		return 1
	match = _ARABIC_HEADING_STYLE_RE.search(styleVal)
	if match:
		lvl = match.group(1)
		if lvl:
			levelNum = int(lvl)
			return levelNum if 1 <= levelNum <= 4 else 0
		return 1
	return 0


def parseDocxBlocks(docxPath: str) -> list[DocumentBlock]:
	"""Read paragraphs, heading styles, and leading bold spans from a .docx archive."""
	if not os.path.isfile(docxPath):
		raise FileNotFoundError(f"DOCX file not found: {docxPath}")

	with zipfile.ZipFile(docxPath, "r") as zf:
		if "word/document.xml" not in zf.namelist():
			raise ValueError("Invalid .docx file: missing word/document.xml.")
		xmlBytes = zf.read("word/document.xml")

	root = ET.fromstring(xmlBytes)
	blocks: list[DocumentBlock] = []

	for para in root.iter(f"{_W_NS}p"):
		pPr = para.find(f"{_W_NS}pPr")
		headingLevel = _detectHeadingLevel(pPr)

		parts: list[str] = []
		leadingBoldParts: list[str] = []
		seenText = False
		startsBold = False
		stillLeadingBold = False

		for run in para.findall(f"{_W_NS}r"):
			isBold = _extractBoldFlag(run.find(f"{_W_NS}rPr"))
			runTextParts: list[str] = []
			for child in run:
				if child.tag == f"{_W_NS}t" and child.text:
					runTextParts.append(child.text)
				elif child.tag == f"{_W_NS}tab":
					runTextParts.append("\t")
				elif child.tag == f"{_W_NS}br":
					runTextParts.append("\n")
			runText = "".join(runTextParts)
			if not runText:
				continue
			parts.append(runText)

			if not seenText and runText.strip():
				seenText = True
				if isBold:
					startsBold = True
					stillLeadingBold = True
			if stillLeadingBold:
				if isBold:
					leadingBoldParts.append(runText)
				else:
					stillLeadingBold = False

		fullText = "".join(parts).strip()
		if not fullText:
			continue

		blocks.append(
			DocumentBlock(
				text=fullText,
				headingLevel=headingLevel,
				startsBold=startsBold,
				leadingBold="".join(leadingBoldParts).strip(),
			)
		)

	return blocks


class _SemanticHtmlBlockParser(HTMLParser):
	"""Extracts heading blocks and paragraph blocks (with leading bold) from HTML."""

	_BLOCK_TAGS = ("h1", "h2", "h3", "h4", "p", "div", "li")
	_SKIP_TAGS = ("script", "style", "noscript", "head")

	def __init__(self) -> None:
		super().__init__()
		self._skipDepth = 0
		self._currentTag: Optional[str] = None
		self._headingLevel = 0
		self._boldDepth = 0
		self._parts: list[str] = []
		self._leadingBoldParts: list[str] = []
		self._seenText = False
		self._startsBold = False
		self._stillLeadingBold = False
		self.blocks: list[DocumentBlock] = []

	def _flush(self) -> None:
		text = re.sub(r"[ \t]+", " ", "".join(self._parts)).strip()
		if text:
			self.blocks.append(
				DocumentBlock(
					text=text,
					headingLevel=self._headingLevel,
					startsBold=self._startsBold,
					leadingBold=re.sub(r"[ \t]+", " ", "".join(self._leadingBoldParts)).strip(),
				)
			)
		self._currentTag = None
		self._headingLevel = 0
		self._parts = []
		self._leadingBoldParts = []
		self._seenText = False
		self._startsBold = False
		self._stillLeadingBold = False

	def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
		low = tag.lower()
		if low in self._SKIP_TAGS:
			self._skipDepth += 1
			return
		if self._skipDepth:
			return
		if low in ("b", "strong"):
			self._boldDepth += 1
			return
		if low == "br":
			if self._currentTag:
				self._parts.append("\n")
			return
		if low in self._BLOCK_TAGS:
			if self._currentTag:
				self._flush()
			self._currentTag = low
			self._headingLevel = int(low[1]) if low in ("h1", "h2", "h3", "h4") else 0

	def handle_endtag(self, tag: str) -> None:
		low = tag.lower()
		if low in self._SKIP_TAGS:
			self._skipDepth = max(0, self._skipDepth - 1)
			return
		if self._skipDepth:
			return
		if low in ("b", "strong"):
			self._boldDepth = max(0, self._boldDepth - 1)
			return
		if low == self._currentTag:
			self._flush()

	def handle_data(self, data: str) -> None:
		if self._skipDepth or not data:
			return
		if self._currentTag is None:
			self._currentTag = "p"
			self._headingLevel = 0
		self._parts.append(data)
		if not self._seenText and data.strip():
			self._seenText = True
			if self._boldDepth > 0:
				self._startsBold = True
				self._stillLeadingBold = True
		if self._stillLeadingBold:
			if self._boldDepth > 0:
				self._leadingBoldParts.append(data)
			else:
				self._stillLeadingBold = False


def parseHtmlBlocks(htmlPath: str) -> list[DocumentBlock]:
	"""Read semantic heading and paragraph blocks from an .htm/.html file."""
	if not os.path.isfile(htmlPath):
		raise FileNotFoundError(f"HTML file not found: {htmlPath}")

	with open(htmlPath, "rb") as fh:
		raw = fh.read()

	htmlText = ""
	for encoding in ("utf-8-sig", "utf-8", "cp1256", "windows-1256"):
		try:
			htmlText = raw.decode(encoding)
			break
		except UnicodeDecodeError:
			continue
	if not htmlText:
		htmlText = raw.decode("utf-8", errors="replace")

	parser = _SemanticHtmlBlockParser()
	parser.feed(htmlText)
	if parser._currentTag:
		parser._flush()
	return parser.blocks


def parseTxtBlocks(txtPath: str) -> list[DocumentBlock]:
	"""Read non-empty lines from a plain text Arabic dictionary export."""
	if not os.path.isfile(txtPath):
		raise FileNotFoundError(f"Text file not found: {txtPath}")

	with open(txtPath, "rb") as fh:
		raw = fh.read()

	content = ""
	for encoding in ("utf-8-sig", "utf-8", "cp1256", "windows-1256"):
		try:
			content = raw.decode(encoding)
			break
		except UnicodeDecodeError:
			continue
	if not content:
		content = raw.decode("utf-8", errors="replace")

	content = content.replace("\r\n", "\n").replace("\r", "\n")
	return [DocumentBlock(text=line.strip()) for line in content.split("\n") if line.strip()]


def _inferRoot(headword: str, bodyText: str) -> str:
	marker = _ROOT_MARKER_RE.search(f"{headword} {bodyText[:120]}")
	if marker:
		return marker.group(1).strip()

	if _SPACED_ROOT_RE.match(headword):
		return headword.strip()

	plainHead = stripDiacritics(headword).strip()
	letters = re.findall(r"[\u0621-\u064A]", plainHead)
	if len(letters) == 3:
		return " ".join(letters)

	candidates = generateStemCandidates(headword)
	for cand in candidates:
		candLetters = re.findall(r"[\u0621-\u064A]", cand)
		if len(candLetters) == 3:
			return " ".join(candLetters)
	return ""


def _buildShortSummary(definitions: list[str]) -> str:
	if not definitions:
		return ""
	combined = " ".join(definitions).strip()
	match = _FIRST_SENTENCE_RE.match(combined)
	if match:
		return match.group(1).strip()
	if len(combined) > 240:
		return combined[:239].rstrip() + "…"
	return combined


def _splitDefinitions(bodyLines: list[str]) -> list[str]:
	result: list[str] = []
	for line in bodyLines:
		for sub in line.split("\n"):
			cleaned = sub.strip()
			if cleaned:
				result.append(cleaned)
	return result


def _cleanTaxonomyHeadword(rawHead: str) -> str:
	"""Strip classical section labels (فصل/باب/حرف) from headings or reject pure dividers."""
	text = re.sub(r"\s+", " ", stripDiacritics(rawHead)).strip(" :-—–•●▪")
	original = re.sub(r"\s+", " ", rawHead).strip(" :-—–•●▪")
	if not original:
		return ""

	# Strip leading prefix like "فصل الشين: شَغَفَ" or "باب الباء - كَتَبَ" (keeping diacritics in result).
	prefixMatch = _TAXONOMY_PREFIX_RE.match(original)
	if prefixMatch:
		candidate = prefixMatch.group(1).strip(" :-—–•●▪")
		return candidate if candidate else ""

	# Reject pure divider headings like "فصل الشين", "باب الباء", "حرف الكاف", "فصل الهمزة".
	if _TAXONOMY_ONLY_RE.match(text):
		return ""

	return original


def _finalizeRawEntry(
	headword: str,
	bodyLines: list[str],
	defaultSource: str,
) -> Optional[dict[str, Any]]:
	rawHead = _cleanTaxonomyHeadword(headword)
	if not rawHead:
		return None
	definitions = _splitDefinitions(bodyLines)
	if not definitions:
		return None

	root = _inferRoot(rawHead, definitions[0])
	markerMatch = _ROOT_MARKER_RE.match(rawHead)
	if markerMatch:
		hwClean = f"مادة ({markerMatch.group(1).strip()})"
	else:
		hwClean = rawHead.strip("[]()«»")
	if not hwClean:
		return None

	shortSummary = _buildShortSummary(definitions)
	return {
		"headword": hwClean,
		"headword_norm": normalizeArabic(hwClean),
		"root": root,
		"root_norm": normalizeRoot(root),
		"morph_pattern": "",
		"short_summary": shortSummary,
		"definitions": definitions,
		"examples": [],
		"citation": f"{defaultSource}، مادة ({root or hwClean}).",
	}


def _matchBracketHeadword(text: str) -> Optional[tuple[str, str]]:
	for pattern in _BRACKET_PATTERNS:
		match = pattern.match(text)
		if match:
			return match.group(1).strip(), (match.group(2) or "").strip()
	return None


def _matchBoldHeadword(block: DocumentBlock) -> Optional[tuple[str, str]]:
	if not block.startsBold or not block.leadingBold:
		return None
	boldText = block.leadingBold.strip()
	if len(boldText) > 45 or len(boldText.split()) > 4:
		return None
	remainder = block.text[len(block.leadingBold) :].strip()
	if remainder and remainder[0] in (":", "-", "—", "–"):
		remainder = remainder[1:].strip()
	return boldText.rstrip(" :-—–"), remainder


def detectBestSplitMode(blocks: list[DocumentBlock], entryRegex: str = "") -> str:
	"""Pick the best entry-splitting strategy automatically for document blocks."""
	if entryRegex:
		return "regex"
	headingCount = sum(1 for b in blocks if b.headingLevel in (1, 2, 3, 4))
	if headingCount >= 2:
		return "headings"
	bracketCount = sum(1 for b in blocks if _matchBracketHeadword(b.text) is not None)
	if bracketCount >= 2:
		return "brackets"
	boldCount = sum(1 for b in blocks if _matchBoldHeadword(b) is not None)
	if boldCount >= 2:
		return "bold"
	if headingCount >= 1:
		return "headings"
	if bracketCount >= 1:
		return "brackets"
	if boldCount >= 1:
		return "bold"
	return "brackets"


def splitBlocksIntoEntries(
	blocks: list[DocumentBlock],
	splitMode: str = "auto",
	entryRegex: str = "",
	cleanShamela: bool = True,
	defaultSource: str = "معجم",
) -> tuple[str, list[dict[str, Any]]]:
	"""Split extracted blocks into structured raw entries using the chosen mode.

	Returns:
		Tuple of (resolvedSplitMode, listOfRawEntries).
	"""
	prepared: list[DocumentBlock] = []
	for block in blocks:
		text = cleanShamelaText(block.text) if cleanShamela else block.text.strip()
		if not text:
			continue
		prepared.append(
			DocumentBlock(
				text=text,
				headingLevel=block.headingLevel,
				startsBold=block.startsBold,
				leadingBold=cleanShamelaText(block.leadingBold) if cleanShamela else block.leadingBold.strip(),
			)
		)

	if not prepared:
		return (splitMode if splitMode != "auto" else "headings"), []

	resolvedMode = detectBestSplitMode(prepared, entryRegex=entryRegex) if splitMode == "auto" else splitMode
	compiledRegex = re.compile(entryRegex) if resolvedMode == "regex" and entryRegex else None

	entries: list[dict[str, Any]] = []
	currentHead: Optional[str] = None
	currentBody: list[str] = []

	def _flushCurrent() -> None:
		nonlocal currentHead, currentBody
		if currentHead is not None:
			entry = _finalizeRawEntry(currentHead, currentBody, defaultSource)
			if entry is not None:
				entries.append(entry)
		currentHead = None
		currentBody = []

	for block in prepared:
		if resolvedMode == "headings":
			if block.headingLevel in (1, 2, 3, 4):
				_flushCurrent()
				currentHead = block.text
				continue
		elif resolvedMode == "brackets":
			matched = _matchBracketHeadword(block.text)
			if matched is not None:
				_flushCurrent()
				head, rest = matched
				currentHead = head
				if rest:
					currentBody.append(rest)
				continue
		elif resolvedMode == "bold":
			matched = _matchBoldHeadword(block)
			if matched is not None:
				_flushCurrent()
				head, rest = matched
				currentHead = head
				if rest:
					currentBody.append(rest)
				continue
		elif resolvedMode == "regex" and compiledRegex is not None:
			match = compiledRegex.match(block.text)
			if match:
				_flushCurrent()
				if "headword" in compiledRegex.groupindex:
					currentHead = match.group("headword").strip()
				elif match.lastindex and match.lastindex >= 1:
					currentHead = match.group(1).strip()
				else:
					currentHead = match.group(0).strip()
				rest = block.text[match.end() :].strip(" :-—–")
				if rest:
					currentBody.append(rest)
				continue

		if currentHead is not None:
			currentBody.append(block.text)

	_flushCurrent()
	return resolvedMode, entries


def _findColumn(columns: list[str], candidates: tuple[str, ...]) -> Optional[str]:
	lowerMap = {c.lower(): c for c in columns}
	for cand in candidates:
		if cand.lower() in lowerMap:
			return lowerMap[cand.lower()]
	for cand in candidates:
		for col in columns:
			if cand.lower() in col.lower():
				return col
	return None


def parseShamelaDb(
	dbPath: str,
	cleanShamela: bool = True,
	defaultSource: str = "معجم الشاملة",
) -> list[dict[str, Any]]:
	"""Dynamically read TOC/title and page/book tables from a Shamela 4 .db SQLite file."""
	if sqlite3 is None:
		raise RuntimeError(
			"مكتبة sqlite3 غير متوفرة داخل بيئة NVDA الحالية لقراءة ملفات .db؛ يُرجى التحويل باستخدام scripts/pack_builder.py."
		)
	if not os.path.isfile(dbPath):
		raise FileNotFoundError(f"Shamela database not found: {dbPath}")

	conn = sqlite3.connect(dbPath)
	conn.row_factory = sqlite3.Row
	try:
		tables = [
			row[0]
			for row in conn.execute(
				"SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
			).fetchall()
		]
		if not tables:
			raise ValueError("No tables found in Shamela database.")

		titleTable = next(
			(t for t in tables if any(k in t.lower() for k in ("title", "toc", "chapter", "heading"))),
			None,
		)
		pageTable = next(
			(t for t in tables if any(k in t.lower() for k in ("page", "book", "content", "nass"))),
			None,
		)

		if titleTable and pageTable:
			titleCols = [r[1] for r in conn.execute(f'PRAGMA table_info("{titleTable}")').fetchall()]
			pageCols = [r[1] for r in conn.execute(f'PRAGMA table_info("{pageTable}")').fetchall()]

			tTextCol = _findColumn(titleCols, ("title", "tit", "name", "heading", "content"))
			tPageCol = _findColumn(titleCols, ("page_id", "page", "page_num", "id"))
			pIdCol = _findColumn(pageCols, ("id", "page_id", "page", "page_num"))
			pBodyCol = _findColumn(pageCols, ("content", "body", "text", "nass", "page_text"))

			if tTextCol and tPageCol and pIdCol and pBodyCol:
				titleRows = conn.execute(
					f'SELECT "{tTextCol}" AS tit, "{tPageCol}" AS pid FROM "{titleTable}" ORDER BY "{tPageCol}"'
				).fetchall()
				pageRows = conn.execute(
					f'SELECT "{pIdCol}" AS pid, "{pBodyCol}" AS body FROM "{pageTable}" ORDER BY "{pIdCol}"'
				).fetchall()

				pages: list[tuple[Any, str]] = [(r["pid"], str(r["body"] or "")) for r in pageRows]
				titlePoints: list[tuple[Any, str]] = [
					(r["pid"], str(r["tit"] or "").strip())
					for r in titleRows
					if str(r["tit"] or "").strip()
				]

				if titlePoints and pages:
					entries: list[dict[str, Any]] = []
					for idx, (startPid, headText) in enumerate(titlePoints):
						nextPid = titlePoints[idx + 1][0] if idx + 1 < len(titlePoints) else None
						matchedBodies: list[str] = []
						for pid, body in pages:
							try:
								inRange = pid >= startPid and (nextPid is None or pid < nextPid)
							except TypeError:
								inRange = str(pid) == str(startPid)
							if inRange:
								txt = cleanShamelaText(body) if cleanShamela else body.strip()
								if txt:
									matchedBodies.append(txt)
						headClean = cleanShamelaText(headText) if cleanShamela else headText
						entry = _finalizeRawEntry(headClean, matchedBodies, defaultSource)
						if entry is not None:
							entries.append(entry)
					if entries:
						return entries

		# Fallback: read text from page table and split with bracket/auto heuristics.
		if pageTable:
			pageCols = [r[1] for r in conn.execute(f'PRAGMA table_info("{pageTable}")').fetchall()]
			pBodyCol = _findColumn(pageCols, ("content", "body", "text", "nass", "page_text"))
			if pBodyCol:
				rows = conn.execute(f'SELECT "{pBodyCol}" AS body FROM "{pageTable}"').fetchall()
				blocks = [DocumentBlock(text=str(r["body"] or "")) for r in rows if str(r["body"] or "").strip()]
				_mode, extracted = splitBlocksIntoEntries(
					blocks,
					splitMode="auto",
					cleanShamela=cleanShamela,
					defaultSource=defaultSource,
				)
				return extracted
		return []
	finally:
		conn.close()


def extractEntriesFromDocument(
	inputPath: str,
	splitMode: str = "auto",
	entryRegex: str = "",
	cleanShamela: bool = True,
	defaultSource: str = "معجم",
) -> tuple[str, list[dict[str, Any]]]:
	"""Extract structured lexicon entries from .docx, .htm/.html, .txt, or Shamela .db."""
	ext = os.path.splitext(inputPath)[1].lower()
	if ext == ".db":
		return "shamela-db", parseShamelaDb(inputPath, cleanShamela=cleanShamela, defaultSource=defaultSource)
	if ext == ".docx":
		blocks = parseDocxBlocks(inputPath)
		return splitBlocksIntoEntries(blocks, splitMode=splitMode, entryRegex=entryRegex, cleanShamela=cleanShamela, defaultSource=defaultSource)
	if ext in (".htm", ".html"):
		blocks = parseHtmlBlocks(inputPath)
		return splitBlocksIntoEntries(blocks, splitMode=splitMode, entryRegex=entryRegex, cleanShamela=cleanShamela, defaultSource=defaultSource)
	if ext == ".txt":
		blocks = parseTxtBlocks(inputPath)
		return splitBlocksIntoEntries(blocks, splitMode=splitMode, entryRegex=entryRegex, cleanShamela=cleanShamela, defaultSource=defaultSource)
	raise ValueError(f"Unsupported document format: {ext}")


def writeJsonPackV2(
	outputJsonPath: str,
	metadata: dict[str, str],
	entries: Iterable[dict[str, Any]],
) -> int:
	"""Write a standalone schema v2 companion JSON pack (works without sqlite3)."""
	normalized: list[dict[str, Any]] = []
	sourceName = metadata.get("name_ar", metadata.get("pack_id", "معجم"))

	for raw in entries:
		headword = str(raw.get("headword") or "").strip()
		if not headword:
			continue
		defs = raw.get("definitions") or raw.get("definitions_json") or []
		if isinstance(defs, str):
			defs = [d.strip() for d in defs.splitlines() if d.strip()]
		examples = raw.get("examples") or raw.get("examples_json") or []
		if isinstance(examples, str):
			examples = [e.strip() for e in examples.splitlines() if e.strip()]
		root = str(raw.get("root") or "").strip()
		summary = str(raw.get("short_summary") or (defs[0] if defs else "")).strip()
		normalized.append(
			{
				"headword": headword,
				"headword_norm": str(raw.get("headword_norm") or normalizeArabic(headword)),
				"root": root,
				"root_norm": str(raw.get("root_norm") or normalizeRoot(root)),
				"morph_pattern": str(raw.get("morph_pattern") or ""),
				"short_summary": summary,
				"definitions_json": list(defs),
				"examples_json": list(examples),
				"citation": str(raw.get("citation") or f"{sourceName}، مادة ({root or headword})."),
			}
		)

	fullMeta = {
		"pack_id": metadata["pack_id"],
		"name_ar": metadata["name_ar"],
		"name_en": metadata.get("name_en", metadata["pack_id"]),
		"author": metadata.get("author", ""),
		"category": metadata.get("category", "تراثي"),
		"order_type": metadata.get("order_type", "root"),
		"version": metadata.get("version", "1.0.0"),
		"entry_count": str(len(normalized)),
	}

	os.makedirs(os.path.dirname(os.path.abspath(outputJsonPath)), exist_ok=True)
	with open(outputJsonPath, "w", encoding="utf-8") as fh:
		json.dump({"metadata": fullMeta, "entries": normalized}, fh, ensure_ascii=False, indent=2)
	return len(normalized)
