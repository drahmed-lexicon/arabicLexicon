# -*- coding: utf-8 -*-
"""Offline lexicon provider with strict headword_norm / root_norm matching only.

Never falls back to full-text matching inside definitions or short_summary,
preventing unrelated random entries from being returned when a word merely
appears in passing inside another entry's explanation.
"""

from __future__ import annotations

import json
import os
from typing import Iterable, Optional

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

from ..normalizer import (
	generateLemmaCandidates,
	generateRootCandidates,
	normalizeArabic,
	normalizeRoot,
	stripDiacritics,
)
from .base import BaseProvider, LexiconEntry
from .packManager import PackInfo


def _parseJsonList(raw: str | list[str] | None) -> list[str]:
	if not raw:
		return []
	if isinstance(raw, list):
		return [str(item) for item in raw if str(item).strip()]
	try:
		parsed = json.loads(raw)
		if isinstance(parsed, list):
			return [str(item) for item in parsed if str(item).strip()]
	except (json.JSONDecodeError, TypeError):
		pass
	return [line.strip() for line in str(raw).splitlines() if line.strip()]


class SqliteProvider(BaseProvider):
	"""Queries local SQLite (schema v2 or v1) or companion JSON strictly on headword_norm & root_norm."""

	name = "sqlite"
	providerId = "sqlite"
	displayName = "المعاجم المحلية"
	isOnline = False

	def __init__(
		self,
		dbPaths: Iterable[str],
		packInfo: Optional[PackInfo] = None,
	) -> None:
		self._dbPaths = [p for p in dbPaths if p]
		self.packInfo = packInfo
		self._idxCache: dict[str, dict] = {}
		if packInfo is not None:
			self.providerId = packInfo.packId
			self.displayName = packInfo.nameAr
			self.name = packInfo.packId

	def _isSchemaV2(self, conn) -> bool:
		cols = {row[1] for row in conn.execute("PRAGMA table_info(entries)").fetchall()}
		return "headword_norm" in cols and "definitions_json" in cols

	def _readPackNameFromDb(self, conn, fallback: str) -> str:
		try:
			row = conn.execute("SELECT value FROM metadata WHERE key = 'name_ar'").fetchone()
			if row and row[0]:
				return str(row[0])
		except Exception:
			pass
		return fallback

	def _readPackIdFromDb(self, conn, fallback: str) -> str:
		try:
			row = conn.execute("SELECT value FROM metadata WHERE key = 'pack_id'").fetchone()
			if row and row[0]:
				return str(row[0])
		except Exception:
			pass
		return fallback

	def _rowToEntryV2(self, row, sourceName: str, packId: str, matchType: str) -> LexiconEntry:
		meanings = _parseJsonList(row["definitions_json"])
		examples = _parseJsonList(row["examples_json"])
		shortSummary = str(row["short_summary"] or "").strip()
		if not shortSummary and meanings:
			shortSummary = meanings[0]
		return LexiconEntry(
			source=sourceName,
			headword=str(row["headword"]),
			headwordNormalized=str(row["headword_norm"]),
			root=str(row["root"] or ""),
			pattern=str(row["morph_pattern"] or ""),
			meanings=meanings,
			examples=examples,
			reference=str(row["citation"] or ""),
			provider="sqlite",
			matchType=matchType,
			shortSummary=shortSummary,
			providerId=packId,
		)

	def _rowToEntryV1(self, row, matchType: str) -> LexiconEntry:
		meanings = _parseJsonList(row["meanings"])
		return LexiconEntry(
			source=str(row["source"]),
			headword=str(row["headword"]),
			headwordNormalized=str(row["headword_normalized"]),
			root=str(row["root"] or ""),
			pattern=str(row["pattern"] or ""),
			meanings=meanings,
			examples=_parseJsonList(row["examples"]),
			reference=str(row["reference"] or ""),
			provider="sqlite",
			matchType=matchType,
			shortSummary=meanings[0] if meanings else "",
			providerId=self.providerId,
		)

	def _addUniqueEntries(
		self,
		results: list[LexiconEntry],
		seenKeys: set[tuple[str, str]],
		entries: Iterable[LexiconEntry],
		limit: int,
	) -> None:
		for entry in entries:
			if len(results) >= limit:
				return
			key = (entry.source, entry.headword)
			if key in seenKeys:
				continue
			seenKeys.add(key)
			results.append(entry)

	def _searchDbV2(
		self,
		conn,
		query: str,
		mode: str,
		limit: int,
		results: list[LexiconEntry],
		seenKeys: set[tuple[str, str]],
	) -> None:
		fallbackName = self.packInfo.nameAr if self.packInfo else self.displayName
		fallbackId = self.packInfo.packId if self.packInfo else self.providerId
		sourceName = self._readPackNameFromDb(conn, fallbackName)
		packId = self._readPackIdFromDb(conn, fallbackId)

		rawClean = stripDiacritics(query).strip()
		normQuery = normalizeArabic(query)
		if not normQuery:
			return

		lemmas = generateLemmaCandidates(query)
		roots = generateRootCandidates(query)

		selectCols = (
			"headword, headword_norm, root, root_norm, morph_pattern, "
			"short_summary, definitions_json, examples_json, citation"
		)

		if mode == "root":
			if roots:
				placeholders = ",".join("?" for _ in roots)
				rows = conn.execute(
					f"""
					SELECT {selectCols}
					FROM entries
					WHERE root_norm IN ({placeholders}) OR headword_norm IN ({placeholders})
					ORDER BY headword_norm
					LIMIT ?
					""",
					(*roots, *roots, limit),
				).fetchall()
				self._addUniqueEntries(
					results,
					seenKeys,
					(self._rowToEntryV2(r, sourceName, packId, "root") for r in rows),
					limit,
				)
			return

		# Strict progressive lookup on headword_norm & root_norm ONLY:
		# 1. Exact headword / headword_norm match.
		rows = conn.execute(
			f"""
			SELECT {selectCols}
			FROM entries
			WHERE headword = ? OR headword = ? OR headword_norm = ?
			LIMIT ?
			""",
			(query.strip(), rawClean, normQuery, limit),
		).fetchall()
		self._addUniqueEntries(
			results, seenKeys, (self._rowToEntryV2(r, sourceName, packId, "exact") for r in rows), limit
		)

		# 2. Exact match on stripped lemmas in headword_norm.
		if len(results) < limit:
			otherLemmas = [l for l in lemmas if l != normQuery]
			if otherLemmas:
				placeholders = ",".join("?" for _ in otherLemmas)
				rows = conn.execute(
					f"""
					SELECT {selectCols}
					FROM entries
					WHERE headword_norm IN ({placeholders})
					ORDER BY headword_norm
					LIMIT ?
					""",
					(*otherLemmas, limit),
				).fetchall()
				self._addUniqueEntries(
					results,
					seenKeys,
					(self._rowToEntryV2(r, sourceName, packId, "lemma") for r in rows),
					limit,
				)

		# 3. Exact match on extracted root in root_norm or headword_norm (for root-ordered lexicons).
		if len(results) < limit and roots:
			placeholders = ",".join("?" for _ in roots)
			rows = conn.execute(
				f"""
				SELECT {selectCols}
				FROM entries
				WHERE root_norm IN ({placeholders}) OR headword_norm IN ({placeholders})
				ORDER BY headword_norm
				LIMIT ?
				""",
				(*roots, *roots, limit),
			).fetchall()
			self._addUniqueEntries(
				results,
				seenKeys,
				(self._rowToEntryV2(r, sourceName, packId, "root") for r in rows),
				limit,
			)

	def _searchDbV1(
		self,
		conn,
		query: str,
		mode: str,
		limit: int,
		results: list[LexiconEntry],
		seenKeys: set[tuple[str, str]],
	) -> None:
		rawClean = stripDiacritics(query).strip()
		normQuery = normalizeArabic(query)
		if not normQuery:
			return
		lemmas = generateLemmaCandidates(query)
		roots = generateRootCandidates(query)

		if mode == "root":
			if roots:
				placeholders = ",".join("?" for _ in roots)
				rows = conn.execute(
					f"""
					SELECT source, headword, headword_normalized, root, pattern, meanings, examples, reference
					FROM entries
					WHERE root_normalized IN ({placeholders}) OR headword_normalized IN ({placeholders})
					ORDER BY source, headword_normalized
					LIMIT ?
					""",
					(*roots, *roots, limit),
				).fetchall()
				self._addUniqueEntries(
					results, seenKeys, (self._rowToEntryV1(r, "root") for r in rows), limit
				)
			return

		# 1. Exact headword / headword_normalized.
		rows = conn.execute(
			"""
			SELECT source, headword, headword_normalized, root, pattern, meanings, examples, reference
			FROM entries
			WHERE headword = ? OR headword = ? OR headword_normalized = ?
			ORDER BY source
			LIMIT ?
			""",
			(query.strip(), rawClean, normQuery, limit),
		).fetchall()
		self._addUniqueEntries(results, seenKeys, (self._rowToEntryV1(r, "exact") for r in rows), limit)

		# 2. Lemma match on headword_normalized.
		if len(results) < limit:
			otherLemmas = [l for l in lemmas if l != normQuery]
			if otherLemmas:
				placeholders = ",".join("?" for _ in otherLemmas)
				rows = conn.execute(
					f"""
					SELECT source, headword, headword_normalized, root, pattern, meanings, examples, reference
					FROM entries
					WHERE headword_normalized IN ({placeholders})
					ORDER BY source, headword_normalized
					LIMIT ?
					""",
					(*otherLemmas, limit),
				).fetchall()
				self._addUniqueEntries(
					results, seenKeys, (self._rowToEntryV1(r, "lemma") for r in rows), limit
				)

		# 3. Root match on root_normalized or headword_normalized.
		if len(results) < limit and roots:
			placeholders = ",".join("?" for _ in roots)
			rows = conn.execute(
				f"""
				SELECT source, headword, headword_normalized, root, pattern, meanings, examples, reference
				FROM entries
				WHERE root_normalized IN ({placeholders}) OR headword_normalized IN ({placeholders})
				ORDER BY source, headword_normalized
				LIMIT ?
				""",
				(*roots, *roots, limit),
			).fetchall()
			self._addUniqueEntries(
				results, seenKeys, (self._rowToEntryV1(r, "root") for r in rows), limit
			)

	def _resolveBasePath(self, dbPath: str) -> str:
		if dbPath.lower().endswith(".idx.json"):
			return dbPath[: -len(".idx.json")]
		return os.path.splitext(dbPath)[0]

	def _resolveJsonFallbackPath(self, dbPath: str) -> str:
		if dbPath.lower().endswith(".json") and not dbPath.lower().endswith(".idx.json"):
			return dbPath
		return f"{self._resolveBasePath(dbPath)}.json"

	def _searchIndexedJsonl(
		self,
		idxPath: str,
		jsonlPath: str,
		query: str,
		mode: str,
		limit: int,
		results: list[LexiconEntry],
		seenKeys: set[tuple[str, str]],
	) -> bool:
		"""Ultra-fast O(1) seek lookup via .idx.json byte offsets into .jsonl."""
		if not os.path.isfile(idxPath) or not os.path.isfile(jsonlPath):
			return False

		idxData = self._idxCache.get(idxPath)
		if idxData is None:
			try:
				with open(idxPath, "r", encoding="utf-8") as fh:
					idxData = json.load(fh)
				if not isinstance(idxData, dict):
					return False
				self._idxCache[idxPath] = idxData
			except (OSError, json.JSONDecodeError, TypeError):
				return False

		meta = idxData.get("metadata") or {}
		headIndex = idxData.get("headword_index") or {}
		rootIndex = idxData.get("root_index") or {}
		sourceName = str(
			meta.get("name_ar") or (self.packInfo.nameAr if self.packInfo else self.displayName)
		)
		packId = str(
			meta.get("pack_id") or (self.packInfo.packId if self.packInfo else self.providerId)
		)

		normQuery = normalizeArabic(query)
		if not normQuery:
			return True

		lemmas = generateLemmaCandidates(query)
		roots = generateRootCandidates(query)

		# Collect (offset, matchType) in strict precedence order without loading .jsonl.
		offsetQueue: list[tuple[int, str]] = []
		seenOffsets: set[int] = set()

		def _pushOffsets(offsets: list[int] | None, mType: str) -> None:
			if not offsets:
				return
			for off in offsets:
				if off not in seenOffsets:
					seenOffsets.add(off)
					offsetQueue.append((int(off), mType))

		if mode == "root":
			for r in roots:
				_pushOffsets(rootIndex.get(r), "root")
				_pushOffsets(headIndex.get(r), "root")
		else:
			_pushOffsets(headIndex.get(normQuery), "exact")
			for lemma in lemmas:
				if lemma != normQuery:
					_pushOffsets(headIndex.get(lemma), "lemma")
			for r in roots:
				_pushOffsets(rootIndex.get(r), "root")
				_pushOffsets(headIndex.get(r), "root")

		if not offsetQueue:
			return True

		try:
			with open(jsonlPath, "rb") as jf:
				for offset, matchType in offsetQueue:
					if len(results) >= limit:
						break
					jf.seek(offset)
					rawLine = jf.readline()
					if not rawLine:
						continue
					try:
						item = json.loads(rawLine.decode("utf-8"))
					except (UnicodeDecodeError, json.JSONDecodeError):
						continue
					meanings = _parseJsonList(item.get("definitions_json") or item.get("meanings"))
					examples = _parseJsonList(item.get("examples_json") or item.get("examples"))
					headword = str(item.get("headword", ""))
					entry = LexiconEntry(
						source=str(item.get("source") or sourceName),
						headword=headword,
						headwordNormalized=str(
							item.get("headword_norm") or normalizeArabic(headword)
						),
						root=str(item.get("root") or ""),
						pattern=str(item.get("morph_pattern") or item.get("pattern") or ""),
						meanings=meanings,
						examples=examples,
						reference=str(item.get("citation") or item.get("reference") or ""),
						provider="sqlite",
						matchType=matchType,
						shortSummary=str(item.get("short_summary") or (meanings[0] if meanings else "")),
						providerId=str(item.get("pack_id") or packId),
					)
					key = (entry.source, entry.headword)
					if key not in seenKeys:
						seenKeys.add(key)
						results.append(entry)
		except OSError:
			return False

		return True

	def _searchJsonFile(
		self,
		jsonPath: str,
		query: str,
		mode: str,
		limit: int,
		results: list[LexiconEntry],
		seenKeys: set[tuple[str, str]],
	) -> None:
		if not os.path.isfile(jsonPath):
			return
		try:
			with open(jsonPath, "r", encoding="utf-8") as fh:
				payload = json.load(fh)
		except (OSError, json.JSONDecodeError, TypeError):
			return

		packMeta: dict = {}
		if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
			packMeta = payload.get("metadata") or {}
			rawEntries = payload["entries"]
		elif isinstance(payload, list):
			rawEntries = payload
		else:
			return

		defaultSource = str(
			packMeta.get("name_ar") or (self.packInfo.nameAr if self.packInfo else self.displayName)
		)
		defaultPackId = str(
			packMeta.get("pack_id") or (self.packInfo.packId if self.packInfo else self.providerId)
		)

		rawClean = stripDiacritics(query).strip()
		normQuery = normalizeArabic(query)
		if not normQuery:
			return
		lemmas = generateLemmaCandidates(query)
		roots = generateRootCandidates(query)

		records: list[dict] = []
		for item in rawEntries:
			if not isinstance(item, dict):
				continue
			headword = str(item.get("headword", ""))
			root = str(item.get("root", ""))
			meanings = _parseJsonList(item.get("definitions_json") or item.get("meanings"))
			examples = _parseJsonList(item.get("examples_json") or item.get("examples"))
			shortSummary = str(item.get("short_summary") or (meanings[0] if meanings else ""))
			records.append(
				{
					"source": str(item.get("source") or defaultSource),
					"pack_id": str(item.get("pack_id") or defaultPackId),
					"headword": headword,
					"headword_norm": str(
						item.get("headword_norm")
						or item.get("headword_normalized")
						or normalizeArabic(headword)
					),
					"root": root,
					"root_norm": str(
						item.get("root_norm")
						or item.get("root_normalized")
						or normalizeRoot(root)
					),
					"pattern": str(item.get("morph_pattern") or item.get("pattern") or ""),
					"short_summary": shortSummary,
					"meanings": meanings,
					"examples": examples,
					"citation": str(item.get("citation") or item.get("reference") or ""),
				}
			)

		def _toEntry(rec: dict, matchType: str) -> LexiconEntry:
			return LexiconEntry(
				source=rec["source"],
				headword=rec["headword"],
				headwordNormalized=rec["headword_norm"],
				root=rec["root"],
				pattern=rec["pattern"],
				meanings=rec["meanings"],
				examples=rec["examples"],
				reference=rec["citation"],
				provider="sqlite",
				matchType=matchType,
				shortSummary=rec["short_summary"],
				providerId=rec["pack_id"],
			)

		if mode == "root":
			rootSet = set(roots)
			matched = [r for r in records if r["root_norm"] in rootSet or r["headword_norm"] in rootSet]
			matched.sort(key=lambda r: (r["source"], r["headword_norm"]))
			self._addUniqueEntries(results, seenKeys, (_toEntry(r, "root") for r in matched), limit)
			return

		# 1. Exact headword / headword_norm.
		exactMatches = [
			r for r in records
			if r["headword"] == query.strip()
			or r["headword"] == rawClean
			or r["headword_norm"] == normQuery
		]
		exactMatches.sort(key=lambda r: r["source"])
		self._addUniqueEntries(results, seenKeys, (_toEntry(r, "exact") for r in exactMatches), limit)

		# 2. Lemma match on headword_norm.
		if len(results) < limit:
			lemmaSet = {l for l in lemmas if l != normQuery}
			if lemmaSet:
				lemmaMatches = [r for r in records if r["headword_norm"] in lemmaSet]
				lemmaMatches.sort(key=lambda r: (r["source"], r["headword_norm"]))
				self._addUniqueEntries(
					results, seenKeys, (_toEntry(r, "lemma") for r in lemmaMatches), limit
				)

		# 3. Root match on root_norm or headword_norm.
		if len(results) < limit and roots:
			rootSet = set(roots)
			rootMatches = [
				r for r in records
				if r["root_norm"] in rootSet or r["headword_norm"] in rootSet
			]
			rootMatches.sort(key=lambda r: (r["source"], r["headword_norm"]))
			self._addUniqueEntries(
				results, seenKeys, (_toEntry(r, "root") for r in rootMatches), limit
			)

	def search(self, query: str, mode: str = "entry", limit: int = 20) -> list[LexiconEntry]:
		if not query or not query.strip():
			return []

		results: list[LexiconEntry] = []
		seenKeys: set[tuple[str, str]] = set()

		for dbPath in self._dbPaths:
			if len(results) >= limit:
				break
			if sqlite3 is not None and dbPath.lower().endswith(".sqlite") and os.path.isfile(dbPath):
				try:
					conn = sqlite3.connect(dbPath)
					conn.row_factory = sqlite3.Row
					try:
						if self._isSchemaV2(conn):
							self._searchDbV2(conn, query, mode, limit, results, seenKeys)
						else:
							self._searchDbV1(conn, query, mode, limit, results, seenKeys)
					finally:
						conn.close()
					continue
				except sqlite3.Error:
					pass

			basePath = self._resolveBasePath(dbPath)
			idxPath = f"{basePath}.idx.json"
			jsonlPath = f"{basePath}.jsonl"
			if self._searchIndexedJsonl(idxPath, jsonlPath, query, mode, limit, results, seenKeys):
				continue

			jsonPath = self._resolveJsonFallbackPath(dbPath)
			self._searchJsonFile(jsonPath, query, mode, limit, results, seenKeys)

		return results
