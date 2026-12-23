# -*- coding: utf-8 -*-
"""Central parallel lexicon search coordinator with per-provider TTL caching."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
import json
import os
import threading
import time
from typing import Callable, Optional

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

from . import configSpec
from .normalizer import normalizeArabic
from .providers.base import BaseProvider, LexiconEntry
from .providers.online import (
	RiyadhProvider,
	WikipediaProvider,
	WiktionaryProvider,
)
from .providers.packManager import PackInfo, PackManager
from .providers.sqliteProvider import SqliteProvider

ONLINE_TIMEOUT_SECONDS = 6.0
ONLINE_CACHE_TTL_SECONDS = 14 * 24 * 60 * 60  # 14 days


def _logDebugWarning(message: str) -> None:
	try:
		from logHandler import log  # type: ignore[import-not-found]

		log.debugWarning(message)
	except Exception:
		return


def getDefaultSampleDbPath() -> str:
	"""Return the legacy bundled sample lexicon database path inside this package."""
	return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sample_lexicon.sqlite")


def getDefaultCacheDbPath() -> str:
	"""Return the user-writable cache.sqlite path inside NVDA config directory."""
	try:
		import globalVars  # type: ignore[import-not-found]

		baseDir = os.path.join(globalVars.appArgs.configPath, "arabicLexicon")
	except Exception:
		baseDir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
	os.makedirs(baseDir, exist_ok=True)
	return os.path.join(baseDir, "cache.sqlite")


class LexiconEngine:
	"""Coordinates parallel offline/online providers and per-provider TTL caching."""

	def __init__(
		self,
		sqliteDbPaths: Optional[list[str]] = None,
		cacheDbPath: Optional[str] = None,
		onlineProvider: Optional[BaseProvider] = None,
		onlineProviders: Optional[list[BaseProvider]] = None,
		packManager: Optional[PackManager] = None,
	) -> None:
		self._explicitDbPaths = list(sqliteDbPaths) if sqliteDbPaths is not None else None
		self.packManager = packManager if packManager is not None else PackManager()
		self.cacheDbPath = cacheDbPath if cacheDbPath is not None else getDefaultCacheDbPath()
		rootPath, _ext = os.path.splitext(self.cacheDbPath)
		self.cacheJsonPath = f"{rootPath}.json"

		if onlineProviders is not None:
			self.onlineProviders: list[BaseProvider] = list(onlineProviders)
		elif onlineProvider is not None:
			if not getattr(onlineProvider, "providerId", ""):
				onlineProvider.providerId = "online"
			onlineProvider.isOnline = True
			self.onlineProviders = [onlineProvider]
		else:
			self.onlineProviders = [
				WiktionaryProvider(timeout=ONLINE_TIMEOUT_SECONDS),
				WikipediaProvider(timeout=ONLINE_TIMEOUT_SECONDS),
				RiyadhProvider(timeout=ONLINE_TIMEOUT_SECONDS),
			]

		self.offlineProviders: list[SqliteProvider] = []
		self._cacheLock = threading.Lock()
		self._initCache()
		self.reloadPacks()

	def reloadPacks(self) -> list[PackInfo]:
		"""Rediscover offline packs from disk and rebuild offline provider instances."""
		if self._explicitDbPaths is not None:
			self.offlineProviders = []
			for idx, path in enumerate(self._explicitDbPaths):
				if not path:
					continue
				provider = SqliteProvider([path])
				provider.providerId = f"local_{idx}"
				provider.displayName = os.path.basename(path)
				provider.isOnline = False
				self.offlineProviders.append(provider)
			return []

		packs = self.packManager.discoverPacks()
		self.offlineProviders = [SqliteProvider([pack.path], packInfo=pack) for pack in packs]
		return packs

	def _isProviderEnabledByDefault(self, prov: BaseProvider) -> bool:
		if not getattr(prov, "isOnline", False):
			return True
		pid = getattr(prov, "providerId", None) or getattr(prov, "name", "")
		if pid == "riyadh" and hasattr(prov, "hasApiKey") and prov.hasApiKey():
			return True
		return bool(getattr(prov, "enabledByDefault", True))

	def getAvailableProvidersInfo(self) -> list[dict[str, object]]:
		"""Return metadata for all offline packs and online providers in priority order."""
		items: dict[str, dict[str, object]] = {}
		for prov in self.offlineProviders:
			info = prov.packInfo
			items[prov.providerId] = {
				"id": prov.providerId,
				"name": prov.displayName,
				"isOnline": False,
				"category": info.category if info else "محلي",
				"entryCount": info.entryCount if info else 0,
				"isBundled": info.isBundled if info else True,
				"author": info.author if info else "",
				"enabledByDefault": True,
			}
		for prov in self.onlineProviders:
			pid = getattr(prov, "providerId", None) or getattr(prov, "name", "online")
			items[pid] = {
				"id": pid,
				"name": getattr(prov, "displayName", pid),
				"isOnline": True,
				"category": "أونلاين",
				"entryCount": 0,
				"isBundled": True,
				"author": "",
				"enabledByDefault": self._isProviderEnabledByDefault(prov),
			}

		order = configSpec.getProviderOrder()
		orderRank = {pid: idx for idx, pid in enumerate(order)}
		orderedIds = sorted(items.keys(), key=lambda pid: (orderRank.get(pid, 10_000), pid))
		return [items[pid] for pid in orderedIds]

	def _useSqliteCache(self) -> bool:
		return sqlite3 is not None

	def _initCache(self) -> None:
		parent = os.path.dirname(self.cacheDbPath)
		if parent:
			os.makedirs(parent, exist_ok=True)
		if not self._useSqliteCache():
			return
		with self._cacheLock:
			conn = sqlite3.connect(self.cacheDbPath)
			try:
				conn.execute(
					"""
					CREATE TABLE IF NOT EXISTS provider_cache (
						normalized_word TEXT NOT NULL,
						mode TEXT NOT NULL,
						provider_id TEXT NOT NULL,
						payload TEXT NOT NULL,
						updated_at REAL NOT NULL,
						PRIMARY KEY (normalized_word, mode, provider_id)
					)
					"""
				)
				conn.commit()
			finally:
				conn.close()

	def _readJsonCacheFile(self) -> dict[str, dict]:
		if not os.path.isfile(self.cacheJsonPath):
			return {}
		try:
			with open(self.cacheJsonPath, "r", encoding="utf-8") as fh:
				data = json.load(fh)
			if isinstance(data, dict):
				return data
		except (OSError, json.JSONDecodeError, TypeError):
			pass
		return {}

	def _readProviderCache(
		self,
		normWord: str,
		mode: str,
		providerId: str,
		isOnline: bool,
	) -> Optional[list[LexiconEntry]]:
		now = time.time()
		with self._cacheLock:
			if not self._useSqliteCache():
				data = self._readJsonCacheFile()
				key = f"{normWord}|{mode}|{providerId}"
				record = data.get(key)
				if not isinstance(record, dict):
					return None
				updatedAt = float(record.get("updated_at", 0.0))
				if isOnline and (now - updatedAt) > ONLINE_CACHE_TTL_SECONDS:
					return None
				items = record.get("items")
				if isinstance(items, list):
					return [LexiconEntry.fromDict(i) for i in items if isinstance(i, dict)]
				return None

			try:
				conn = sqlite3.connect(self.cacheDbPath)
				try:
					row = conn.execute(
						"""
						SELECT payload, updated_at
						FROM provider_cache
						WHERE normalized_word = ? AND mode = ? AND provider_id = ?
						""",
						(normWord, mode, providerId),
					).fetchone()
				finally:
					conn.close()
			except sqlite3.Error:
				return None

		if not row:
			return None
		payloadStr, updatedAt = row[0], float(row[1])
		if isOnline and (now - updatedAt) > ONLINE_CACHE_TTL_SECONDS:
			return None
		try:
			items = json.loads(payloadStr)
			if isinstance(items, list):
				return [LexiconEntry.fromDict(i) for i in items if isinstance(i, dict)]
		except (json.JSONDecodeError, TypeError):
			return None
		return None

	def _writeProviderCache(
		self,
		normWord: str,
		mode: str,
		providerId: str,
		entries: list[LexiconEntry],
	) -> None:
		now = time.time()
		with self._cacheLock:
			if not self._useSqliteCache():
				data = self._readJsonCacheFile()
				key = f"{normWord}|{mode}|{providerId}"
				data[key] = {
					"items": [e.toDict() for e in entries],
					"updated_at": now,
				}
				try:
					with open(self.cacheJsonPath, "w", encoding="utf-8") as fh:
						json.dump(data, fh, ensure_ascii=False)
				except OSError:
					return
				return

			payload = json.dumps([e.toDict() for e in entries], ensure_ascii=False)
			try:
				conn = sqlite3.connect(self.cacheDbPath)
				try:
					conn.execute(
						"""
						INSERT OR REPLACE INTO provider_cache
							(normalized_word, mode, provider_id, payload, updated_at)
						VALUES (?, ?, ?, ?, ?)
						""",
						(normWord, mode, providerId, payload, now),
					)
					conn.commit()
				finally:
					conn.close()
			except sqlite3.Error:
				return

	def clearCache(self) -> bool:
		"""Delete all cached query records from cache.sqlite and cache.json."""
		with self._cacheLock:
			ok = True
			if os.path.isfile(self.cacheJsonPath):
				try:
					os.remove(self.cacheJsonPath)
				except OSError:
					ok = False

			if self._useSqliteCache() and os.path.exists(self.cacheDbPath):
				try:
					conn = sqlite3.connect(self.cacheDbPath)
					try:
						conn.execute("DELETE FROM provider_cache")
						conn.commit()
					finally:
						conn.close()
				except sqlite3.Error:
					ok = False
			return ok

	def _selectActiveProviders(
		self,
		useOffline: bool,
		useOnline: bool,
		providerOrder: Optional[list[str]] = None,
		enabledProviders: Optional[list[str]] = None,
	) -> list[BaseProvider]:
		enabledSet = set(enabledProviders) if enabledProviders is not None else None
		candidates: list[BaseProvider] = []

		if useOffline:
			for prov in self.offlineProviders:
				if enabledSet is None:
					if self._isProviderEnabledByDefault(prov):
						candidates.append(prov)
				elif prov.providerId in enabledSet:
					candidates.append(prov)
		if useOnline:
			for prov in self.onlineProviders:
				pid = getattr(prov, "providerId", None) or getattr(prov, "name", "online")
				if enabledSet is None:
					if self._isProviderEnabledByDefault(prov):
						candidates.append(prov)
				elif pid in enabledSet:
					candidates.append(prov)

		order = providerOrder if providerOrder is not None else configSpec.getProviderOrder()
		rank = {pid: idx for idx, pid in enumerate(order)}

		def _sortKey(prov: BaseProvider) -> tuple[int, int, str]:
			pid = getattr(prov, "providerId", None) or getattr(prov, "name", "online")
			# If not in explicit order, keep offline providers ahead of online ones.
			defaultGroup = 1 if getattr(prov, "isOnline", False) else 0
			return (rank.get(pid, 10_000 + defaultGroup), defaultGroup, pid)

		candidates.sort(key=_sortKey)
		return candidates

	def _querySingleProvider(
		self,
		prov: BaseProvider,
		query: str,
		normWord: str,
		mode: str,
		limit: int,
		useCache: bool,
	) -> list[LexiconEntry]:
		pid = getattr(prov, "providerId", None) or getattr(prov, "name", "provider")
		isOnline = bool(getattr(prov, "isOnline", False))

		if useCache:
			cached = self._readProviderCache(normWord, mode, pid, isOnline=isOnline)
			if cached is not None:
				return cached

		try:
			entries = prov.search(query, mode=mode, limit=limit)
		except Exception as exc:
			_logDebugWarning(f"arabicLexicon provider '{pid}' failed for '{query}': {exc}")
			return []

		for entry in entries:
			if not entry.providerId:
				entry.providerId = pid

		if useCache and entries:
			self._writeProviderCache(normWord, mode, pid, entries)

		return entries

	def lookup(
		self,
		query: str,
		mode: str = "entry",
		limit: int = 20,
		enableOffline: Optional[bool] = None,
		enableOnline: Optional[bool] = None,
		enableCache: Optional[bool] = None,
		providerOrder: Optional[list[str]] = None,
		enabledProviders: Optional[list[str]] = None,
	) -> list[LexiconEntry]:
		"""Execute parallel lookup across all enabled providers respecting user priority order."""
		cleanedQuery = (query or "").strip()
		if not cleanedQuery:
			return []
		normWord = normalizeArabic(cleanedQuery)
		if not normWord:
			return []

		useOffline = (
			bool(configSpec.getSetting("enableOffline", True))
			if enableOffline is None
			else bool(enableOffline)
		)
		useOnline = (
			bool(configSpec.getSetting("enableOnline", True))
			if enableOnline is None
			else bool(enableOnline)
		)
		useCache = (
			bool(configSpec.getSetting("enableCache", True))
			if enableCache is None
			else bool(enableCache)
		)
		effectiveEnabled = (
			configSpec.getEnabledProviders() if enabledProviders is None else enabledProviders
		)

		activeProviders = self._selectActiveProviders(
			useOffline=useOffline,
			useOnline=useOnline,
			providerOrder=providerOrder,
			enabledProviders=effectiveEnabled,
		)
		if not activeProviders:
			return []

		# Run all active providers in parallel, collecting in priority order.
		maxWorkers = min(8, max(1, len(activeProviders)))
		perProviderResults: list[list[LexiconEntry]] = [[] for _ in activeProviders]

		with ThreadPoolExecutor(max_workers=maxWorkers) as executor:
			futures = [
				(
					idx,
					prov,
					executor.submit(
						self._querySingleProvider,
						prov,
						cleanedQuery,
						normWord,
						mode,
						limit,
						useCache,
					),
				)
				for idx, prov in enumerate(activeProviders)
			]

			for idx, prov, future in futures:
				timeout = ONLINE_TIMEOUT_SECONDS if getattr(prov, "isOnline", False) else 10.0
				try:
					perProviderResults[idx] = future.result(timeout=timeout)
				except FutureTimeoutError:
					pid = getattr(prov, "providerId", getattr(prov, "name", "provider"))
					_logDebugWarning(f"arabicLexicon provider '{pid}' timed out after {timeout}s.")
					perProviderResults[idx] = []
				except Exception as exc:
					pid = getattr(prov, "providerId", getattr(prov, "name", "provider"))
					_logDebugWarning(f"arabicLexicon provider '{pid}' raised error: {exc}")
					perProviderResults[idx] = []

		merged: list[LexiconEntry] = []
		seenKeys: set[tuple[str, str]] = set()
		for batch in perProviderResults:
			for entry in batch:
				key = (entry.source, entry.headword)
				if key in seenKeys:
					continue
				seenKeys.add(key)
				merged.append(entry)
				if len(merged) >= limit * max(1, len(activeProviders)):
					break

		return merged

	def lookupAsync(
		self,
		query: str,
		mode: str,
		onComplete: Callable[[list[LexiconEntry]], None],
		onError: Optional[Callable[[Exception], None]] = None,
		limit: int = 20,
	) -> threading.Thread:
		"""Run parallel lookup on a background daemon thread."""

		def _worker() -> None:
			try:
				entries = self.lookup(query, mode=mode, limit=limit)
				onComplete(entries)
			except Exception as exc:
				if onError is not None:
					onError(exc)
				else:
					onComplete([])

		thread = threading.Thread(target=_worker, daemon=True)
		thread.start()
		return thread
