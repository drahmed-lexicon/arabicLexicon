# -*- coding: utf-8 -*-
"""Personal lexicon store: search history (last 200) and favorites with HTML export."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import html
import json
import os
import threading
import time
from typing import Optional

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

from .normalizer import normalizeArabic

MAX_HISTORY_ITEMS = 200


@dataclass
class HistoryRecord:
	word: str
	wordNorm: str
	mode: str
	sources: list[str]
	searchedAt: float

	def formattedTime(self) -> str:
		return datetime.fromtimestamp(self.searchedAt).strftime("%Y-%m-%d %H:%M")


@dataclass
class FavoriteRecord:
	word: str
	wordNorm: str
	root: str
	summary: str
	citation: str
	addedAt: float

	def formattedTime(self) -> str:
		return datetime.fromtimestamp(self.addedAt).strftime("%Y-%m-%d %H:%M")


def getDefaultUserDataPath() -> str:
	"""Return user_data.sqlite path inside NVDA config directory."""
	try:
		import globalVars  # type: ignore[import-not-found]

		baseDir = os.path.join(globalVars.appArgs.configPath, "arabicLexicon")
	except Exception:
		baseDir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
	os.makedirs(baseDir, exist_ok=True)
	return os.path.join(baseDir, "user_data.sqlite")


class HistoryStore:
	"""Persistent store for search history and favorites (SQLite with JSON fallback)."""

	def __init__(self, dbPath: Optional[str] = None) -> None:
		self.dbPath = dbPath if dbPath is not None else getDefaultUserDataPath()
		rootPath, _ext = os.path.splitext(self.dbPath)
		self.jsonPath = f"{rootPath}.json"
		self._lock = threading.Lock()
		self._initStore()

	def _useSqlite(self) -> bool:
		return sqlite3 is not None

	def _initStore(self) -> None:
		parent = os.path.dirname(self.dbPath)
		if parent:
			os.makedirs(parent, exist_ok=True)
		if not self._useSqlite():
			return
		with self._lock:
			conn = sqlite3.connect(self.dbPath)
			try:
				conn.execute(
					"""
					CREATE TABLE IF NOT EXISTS search_history (
						id INTEGER PRIMARY KEY AUTOINCREMENT,
						word TEXT NOT NULL,
						word_norm TEXT NOT NULL,
						mode TEXT NOT NULL DEFAULT 'entry',
						sources_json TEXT NOT NULL DEFAULT '[]',
						searched_at REAL NOT NULL
					)
					"""
				)
				conn.execute(
					"""
					CREATE TABLE IF NOT EXISTS favorites (
						word_norm TEXT PRIMARY KEY,
						word TEXT NOT NULL,
						root TEXT NOT NULL DEFAULT '',
						summary TEXT NOT NULL DEFAULT '',
						citation TEXT NOT NULL DEFAULT '',
						added_at REAL NOT NULL
					)
					"""
				)
				conn.commit()
			finally:
				conn.close()

	def _readJsonData(self) -> dict[str, list[dict]]:
		if not os.path.isfile(self.jsonPath):
			return {"history": [], "favorites": []}
		try:
			with open(self.jsonPath, "r", encoding="utf-8") as fh:
				data = json.load(fh)
			if isinstance(data, dict):
				return {
					"history": list(data.get("history", [])),
					"favorites": list(data.get("favorites", [])),
				}
		except (OSError, json.JSONDecodeError, TypeError):
			pass
		return {"history": [], "favorites": []}

	def _writeJsonData(self, data: dict[str, list[dict]]) -> None:
		try:
			with open(self.jsonPath, "w", encoding="utf-8") as fh:
				json.dump(data, fh, ensure_ascii=False, indent=2)
		except OSError:
			return

	def recordSearch(self, word: str, mode: str, sources: list[str]) -> None:
		"""Record a completed search, keeping at most MAX_HISTORY_ITEMS entries."""
		cleaned = (word or "").strip()
		if not cleaned:
			return
		wordNorm = normalizeArabic(cleaned)
		uniqueSources = list(dict.fromkeys(s for s in sources if s))
		now = time.time()

		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				history = [h for h in data["history"] if h.get("word_norm") != wordNorm or h.get("mode") != mode]
				history.insert(
					0,
					{
						"word": cleaned,
						"word_norm": wordNorm,
						"mode": mode,
						"sources": uniqueSources,
						"searched_at": now,
					},
				)
				data["history"] = history[:MAX_HISTORY_ITEMS]
				self._writeJsonData(data)
				return

			conn = sqlite3.connect(self.dbPath)
			try:
				conn.execute(
					"DELETE FROM search_history WHERE word_norm = ? AND mode = ?",
					(wordNorm, mode),
				)
				conn.execute(
					"""
					INSERT INTO search_history (word, word_norm, mode, sources_json, searched_at)
					VALUES (?, ?, ?, ?, ?)
					""",
					(cleaned, wordNorm, mode, json.dumps(uniqueSources, ensure_ascii=False), now),
				)
				conn.execute(
					"""
					DELETE FROM search_history
					WHERE id NOT IN (
						SELECT id FROM search_history ORDER BY searched_at DESC LIMIT ?
					)
					""",
					(MAX_HISTORY_ITEMS,),
				)
				conn.commit()
			finally:
				conn.close()

	def getHistory(self, limit: int = MAX_HISTORY_ITEMS) -> list[HistoryRecord]:
		"""Return recent search history ordered newest-first."""
		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				return [
					HistoryRecord(
						word=str(item.get("word", "")),
						wordNorm=str(item.get("word_norm", "")),
						mode=str(item.get("mode", "entry")),
						sources=[str(s) for s in item.get("sources", [])],
						searchedAt=float(item.get("searched_at", 0.0)),
					)
					for item in data["history"][:limit]
				]

			conn = sqlite3.connect(self.dbPath)
			try:
				rows = conn.execute(
					"""
					SELECT word, word_norm, mode, sources_json, searched_at
					FROM search_history
					ORDER BY searched_at DESC
					LIMIT ?
					""",
					(limit,),
				).fetchall()
			finally:
				conn.close()

		records: list[HistoryRecord] = []
		for word, wordNorm, mode, sourcesJson, searchedAt in rows:
			try:
				sources = json.loads(sourcesJson) if sourcesJson else []
			except (json.JSONDecodeError, TypeError):
				sources = []
			records.append(
				HistoryRecord(
					word=str(word),
					wordNorm=str(wordNorm),
					mode=str(mode),
					sources=[str(s) for s in sources],
					searchedAt=float(searchedAt),
				)
			)
		return records

	def clearHistory(self) -> bool:
		"""Clear all search history entries."""
		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				data["history"] = []
				self._writeJsonData(data)
				return True

			try:
				conn = sqlite3.connect(self.dbPath)
				try:
					conn.execute("DELETE FROM search_history")
					conn.commit()
				finally:
					conn.close()
				return True
			except sqlite3.Error:
				return False

	def addFavorite(
		self,
		word: str,
		root: str = "",
		summary: str = "",
		citation: str = "",
	) -> bool:
		"""Add or update a word in personal favorites."""
		cleaned = (word or "").strip()
		if not cleaned:
			return False
		wordNorm = normalizeArabic(cleaned)
		now = time.time()

		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				favs = [f for f in data["favorites"] if f.get("word_norm") != wordNorm]
				favs.insert(
					0,
					{
						"word": cleaned,
						"word_norm": wordNorm,
						"root": root,
						"summary": summary,
						"citation": citation,
						"added_at": now,
					},
				)
				data["favorites"] = favs
				self._writeJsonData(data)
				return True

			conn = sqlite3.connect(self.dbPath)
			try:
				conn.execute(
					"""
					INSERT OR REPLACE INTO favorites (word_norm, word, root, summary, citation, added_at)
					VALUES (?, ?, ?, ?, ?, ?)
					""",
					(wordNorm, cleaned, root, summary, citation, now),
				)
				conn.commit()
				return True
			finally:
				conn.close()

	def removeFavorite(self, word: str) -> bool:
		"""Remove a word from favorites."""
		wordNorm = normalizeArabic(word or "")
		if not wordNorm:
			return False
		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				before = len(data["favorites"])
				data["favorites"] = [f for f in data["favorites"] if f.get("word_norm") != wordNorm]
				self._writeJsonData(data)
				return len(data["favorites"]) < before

			conn = sqlite3.connect(self.dbPath)
			try:
				cur = conn.execute("DELETE FROM favorites WHERE word_norm = ?", (wordNorm,))
				conn.commit()
				return cur.rowcount > 0
			finally:
				conn.close()

	def isFavorite(self, word: str) -> bool:
		"""Check whether a word is currently saved in favorites."""
		wordNorm = normalizeArabic(word or "")
		if not wordNorm:
			return False
		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				return any(f.get("word_norm") == wordNorm for f in data["favorites"])

			conn = sqlite3.connect(self.dbPath)
			try:
				row = conn.execute(
					"SELECT 1 FROM favorites WHERE word_norm = ? LIMIT 1",
					(wordNorm,),
				).fetchone()
				return row is not None
			finally:
				conn.close()

	def getFavorites(self) -> list[FavoriteRecord]:
		"""Return all saved favorite entries ordered newest-first."""
		with self._lock:
			if not self._useSqlite():
				data = self._readJsonData()
				return [
					FavoriteRecord(
						word=str(item.get("word", "")),
						wordNorm=str(item.get("word_norm", "")),
						root=str(item.get("root", "")),
						summary=str(item.get("summary", "")),
						citation=str(item.get("citation", "")),
						addedAt=float(item.get("added_at", 0.0)),
					)
					for item in data["favorites"]
				]

			conn = sqlite3.connect(self.dbPath)
			try:
				rows = conn.execute(
					"""
					SELECT word, word_norm, root, summary, citation, added_at
					FROM favorites
					ORDER BY added_at DESC
					"""
				).fetchall()
			finally:
				conn.close()

		return [
			FavoriteRecord(
				word=str(word),
				wordNorm=str(wordNorm),
				root=str(root or ""),
				summary=str(summary or ""),
				citation=str(citation or ""),
				addedAt=float(addedAt),
			)
			for word, wordNorm, root, summary, citation, addedAt in rows
		]

	def exportFavoritesHtml(self, outputPath: str) -> str:
		"""Export all favorite words to a standalone accessible RTL HTML document."""
		favorites = self.getFavorites()
		lines = [
			"<!DOCTYPE html>",
			'<html lang="ar" dir="rtl">',
			"<head>",
			'<meta charset="utf-8">',
			"<title>المعجم الشخصي - المفضلة</title>",
			"<style>",
			"body { font-family: Tahoma, Arial, sans-serif; line-height: 1.7; max-width: 860px; margin: 24px auto; padding: 0 16px; }",
			"h1, h2 { color: #1b4d3e; }",
			"table { border-collapse: collapse; width: 100%; margin: 16px 0; }",
			"th, td { border: 1px solid #ccc; padding: 8px 10px; text-align: right; vertical-align: top; }",
			"th { background: #eef3f1; }",
			"</style>",
			"</head>",
			"<body>",
			'<div dir="rtl" lang="ar">',
			"<h1>المعجم الشخصي (المفضلة)</h1>",
			f"<p>عدد الكلمات المحفوظة: {len(favorites)}</p>",
		]

		if not favorites:
			lines.append("<p>لا توجد كلمات محفوظة في المفضلة حالياً.</p>")
		else:
			lines.extend(
				[
					"<table>",
					"<thead><tr>",
					'<th scope="col">الكلمة</th>',
					'<th scope="col">الجذر</th>',
					'<th scope="col">الخلاصة</th>',
					'<th scope="col">التوثيق المرجعي</th>',
					'<th scope="col">تاريخ الإضافة</th>',
					"</tr></thead>",
					"<tbody>",
				]
			)
			for fav in favorites:
				lines.append(
					"<tr>"
					f"<td>{html.escape(fav.word)}</td>"
					f"<td>{html.escape(fav.root)}</td>"
					f"<td>{html.escape(fav.summary)}</td>"
					f"<td>{html.escape(fav.citation)}</td>"
					f"<td>{html.escape(fav.formattedTime())}</td>"
					"</tr>"
				)
			lines.extend(["</tbody>", "</table>"])

		lines.extend(["</div>", "</body>", "</html>"])
		parent = os.path.dirname(outputPath)
		if parent:
			os.makedirs(parent, exist_ok=True)
		with open(outputPath, "w", encoding="utf-8") as fh:
			fh.write("\n".join(lines))
		return outputPath
