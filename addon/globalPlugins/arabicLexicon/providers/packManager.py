# -*- coding: utf-8 -*-
"""Modular lexicon pack discovery, validation, import, and removal (schema v2)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import shutil
from typing import Optional

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

REQUIRED_METADATA_KEYS = (
	"pack_id",
	"name_ar",
	"name_en",
	"author",
	"category",
	"order_type",
	"version",
	"entry_count",
)

REQUIRED_V2_ENTRY_COLUMNS = {
	"id",
	"headword",
	"headword_norm",
	"root",
	"root_norm",
	"morph_pattern",
	"short_summary",
	"definitions_json",
	"examples_json",
	"citation",
}


@dataclass
class PackInfo:
	"""Metadata describing a local offline dictionary pack."""

	packId: str
	nameAr: str
	nameEn: str
	author: str
	category: str
	orderType: str
	version: str
	entryCount: int
	path: str
	isBundled: bool = False
	jsonFallbackPath: str = ""

	def toDict(self) -> dict[str, object]:
		return {
			"pack_id": self.packId,
			"name_ar": self.nameAr,
			"name_en": self.nameEn,
			"author": self.author,
			"category": self.category,
			"order_type": self.orderType,
			"version": self.version,
			"entry_count": self.entryCount,
			"path": self.path,
			"is_bundled": self.isBundled,
		}


def getUserPacksDir() -> str:
	"""Return the persistent user packs directory inside NVDA configPath."""
	try:
		import globalVars  # type: ignore[import-not-found]

		baseDir = os.path.join(globalVars.appArgs.configPath, "arabicLexicon", "packs")
	except Exception:
		baseDir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "user_packs")
	os.makedirs(baseDir, exist_ok=True)
	return baseDir


def getBundledDataDir() -> str:
	"""Return the add-on's bundled data directory."""
	return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def getBundledSamplePacksDir() -> str:
	"""Return the bundled sample packs directory inside data/packs."""
	return os.path.join(getBundledDataDir(), "packs")


def _readMetadataFromSqlite(sqlitePath: str) -> Optional[dict[str, str]]:
	if sqlite3 is None or not os.path.isfile(sqlitePath):
		return None
	try:
		conn = sqlite3.connect(sqlitePath)
		try:
			tables = {
				row[0]
				for row in conn.execute(
					"SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
				).fetchall()
			}
			if "metadata" not in tables or "entries" not in tables:
				return None

			cols = {
				row[1]
				for row in conn.execute("PRAGMA table_info(entries)").fetchall()
			}
			if not REQUIRED_V2_ENTRY_COLUMNS.issubset(cols):
				return None

			rows = conn.execute("SELECT key, value FROM metadata").fetchall()
			meta = {str(k): str(v) for k, v in rows}
			if not meta.get("pack_id") or not meta.get("name_ar"):
				return None
			return meta
		finally:
			conn.close()
	except Exception:
		return None


def _readMetadataFromJson(jsonPath: str) -> Optional[dict[str, str]]:
	if not os.path.isfile(jsonPath):
		return None
	try:
		with open(jsonPath, "r", encoding="utf-8") as fh:
			data = json.load(fh)
	except (OSError, json.JSONDecodeError, TypeError):
		return None

	if not isinstance(data, dict):
		return None
	meta = data.get("metadata")
	entries = data.get("entries")
	if not isinstance(meta, dict) or not isinstance(entries, list):
		return None
	if not meta.get("pack_id") or not meta.get("name_ar"):
		return None
	parsed = {str(k): str(v) for k, v in meta.items()}
	parsed.setdefault("entry_count", str(len(entries)))
	return parsed


def _readMetadataFromIdxJson(idxPath: str) -> Optional[dict[str, str]]:
	if not os.path.isfile(idxPath):
		return None
	try:
		with open(idxPath, "r", encoding="utf-8") as fh:
			data = json.load(fh)
	except (OSError, json.JSONDecodeError, TypeError):
		return None

	if not isinstance(data, dict):
		return None
	meta = data.get("metadata")
	if not isinstance(meta, dict) or not meta.get("pack_id") or not meta.get("name_ar"):
		return None
	if "headword_index" not in data and "root_index" not in data:
		return None
	return {str(k): str(v) for k, v in meta.items()}


def inspectPackFile(filePath: str, isBundled: bool = False) -> Optional[PackInfo]:
	"""Validate a `.sqlite` (schema v2), `.idx.json`, or companion `.json` pack."""
	if not filePath or not os.path.isfile(filePath):
		return None

	lower = filePath.lower()
	if lower.endswith(".idx.json"):
		rootPath = filePath[: -len(".idx.json")]
	else:
		rootPath, _ext = os.path.splitext(filePath)
	siblingJson = f"{rootPath}.json"
	siblingIdx = f"{rootPath}.idx.json"

	meta: Optional[dict[str, str]] = None
	jsonFallback = siblingIdx if os.path.isfile(siblingIdx) else (siblingJson if os.path.isfile(siblingJson) else "")

	if lower.endswith(".sqlite"):
		if sqlite3 is not None:
			meta = _readMetadataFromSqlite(filePath)
		if meta is None and os.path.isfile(siblingIdx):
			meta = _readMetadataFromIdxJson(siblingIdx)
		if meta is None and os.path.isfile(siblingJson):
			meta = _readMetadataFromJson(siblingJson)
	elif lower.endswith(".idx.json"):
		meta = _readMetadataFromIdxJson(filePath)
		jsonFallback = filePath
	elif lower.endswith(".json"):
		meta = _readMetadataFromJson(filePath)
		jsonFallback = filePath
	else:
		return None

	if not meta:
		return None

	try:
		entryCount = int(meta.get("entry_count", "0"))
	except ValueError:
		entryCount = 0

	return PackInfo(
		packId=meta.get("pack_id", os.path.basename(rootPath)),
		nameAr=meta.get("name_ar", meta.get("pack_id", "")),
		nameEn=meta.get("name_en", ""),
		author=meta.get("author", ""),
		category=meta.get("category", "لغوي"),
		orderType=meta.get("order_type", "root"),
		version=meta.get("version", "1.0"),
		entryCount=entryCount,
		path=filePath,
		isBundled=isBundled,
		jsonFallbackPath=jsonFallback,
	)


class PackManager:
	"""Discovers, validates, imports, and removes offline dictionary packs."""

	def __init__(
		self,
		userPacksDir: Optional[str] = None,
		bundledPacksDir: Optional[str] = None,
		legacySampleDbPath: Optional[str] = None,
	) -> None:
		self.userPacksDir = userPacksDir if userPacksDir is not None else getUserPacksDir()
		self.bundledPacksDir = (
			bundledPacksDir if bundledPacksDir is not None else getBundledSamplePacksDir()
		)
		self.legacySampleDbPath = (
			legacySampleDbPath
			if legacySampleDbPath is not None
			else os.path.join(getBundledDataDir(), "sample_lexicon.sqlite")
		)
		os.makedirs(self.userPacksDir, exist_ok=True)

	def _scanDirectory(self, directory: str, isBundled: bool) -> list[PackInfo]:
		if not directory or not os.path.isdir(directory):
			return []

		packsById: dict[str, PackInfo] = {}
		fileNames = sorted(os.listdir(directory))

		# First scan .sqlite files, then .idx.json fast packs, then standalone .json packs.
		for ext in (".sqlite", ".idx.json", ".json"):
			for name in fileNames:
				if not name.lower().endswith(ext):
					continue
				if ext == ".json" and name.lower().endswith(".idx.json"):
					continue
				fullPath = os.path.join(directory, name)
				info = inspectPackFile(fullPath, isBundled=isBundled)
				if info and info.packId not in packsById:
					packsById[info.packId] = info

		return list(packsById.values())

	def discoverPacks(self) -> list[PackInfo]:
		"""Merge user-installed packs with bundled packs so sample packs remain available."""
		userPacks = self._scanDirectory(self.userPacksDir, isBundled=False)
		bundledPacks = self._scanDirectory(self.bundledPacksDir, isBundled=True)

		if userPacks or bundledPacks:
			merged: list[PackInfo] = list(userPacks)
			seenIds = {pack.packId for pack in userPacks}
			for pack in bundledPacks:
				if pack.packId not in seenIds:
					seenIds.add(pack.packId)
					merged.append(pack)
			return merged

		# Legacy MVP fallback if neither packs dir has v2 packs.
		legacyJson = os.path.splitext(self.legacySampleDbPath)[0] + ".json"
		if os.path.isfile(self.legacySampleDbPath) or os.path.isfile(legacyJson):
			return [
				PackInfo(
					packId="sample_lexicon",
					nameAr="المعجم التجريبي المدمج",
					nameEn="Bundled Sample Lexicon",
					author="Arabic Lexicon Team",
					category="تجريبي",
					orderType="root",
					version="0.1.0",
					entryCount=20,
					path=self.legacySampleDbPath,
					isBundled=True,
					jsonFallbackPath=legacyJson if os.path.isfile(legacyJson) else "",
				)
			]
		return []

	def importPack(self, sourcePath: str) -> PackInfo:
		"""Validate and copy a schema v2 pack into the user packs directory."""
		if not sourcePath or not os.path.isfile(sourcePath):
			raise FileNotFoundError("ملف حزمة المعجم غير موجود.")

		info = inspectPackFile(sourcePath, isBundled=False)
		if info is None:
			if sqlite3 is None and sourcePath.lower().endswith(".sqlite"):
				raise ValueError(
					"بيئة NVDA الحالية لا تحتوي على مكتبة sqlite3؛ يُرجى وضع ملف .json المرافق بجانب ملف .sqlite أو استيراد ملف .json للحزمة."
				)
			raise ValueError("ملف المعجم غير صالح أو لا يطابق المخطط القياسي (schema v2).")

		os.makedirs(self.userPacksDir, exist_ok=True)
		ext = os.path.splitext(sourcePath)[1].lower()
		targetPath = os.path.join(self.userPacksDir, f"{info.packId}{ext}")
		shutil.copy2(sourcePath, targetPath)

		# Also copy companion .jsonl + .idx.json or .json if importing a .sqlite that has them next to it.
		targetJson = ""
		if ext == ".sqlite":
			srcBase = os.path.splitext(sourcePath)[0]
			for companionExt in (".jsonl", ".idx.json", ".json"):
				srcComp = f"{srcBase}{companionExt}"
				if os.path.isfile(srcComp):
					dstComp = os.path.join(self.userPacksDir, f"{info.packId}{companionExt}")
					shutil.copy2(srcComp, dstComp)
					if companionExt in (".idx.json", ".json") and not targetJson:
						targetJson = dstComp
		elif ext == ".json":
			targetJson = targetPath

		imported = inspectPackFile(targetPath, isBundled=False)
		if imported is None:
			raise ValueError("فشل التحقق من حزمة المعجم بعد نسخها.")
		imported.jsonFallbackPath = targetJson or imported.jsonFallbackPath
		return imported

	def deletePack(self, packId: str) -> bool:
		"""Remove a user-installed pack (bundled fallback packs are not deleted)."""
		removed = False
		for ext in (".sqlite", ".jsonl", ".idx.json", ".json"):
			candidate = os.path.join(self.userPacksDir, f"{packId}{ext}")
			if os.path.isfile(candidate):
				try:
					os.remove(candidate)
					removed = True
				except OSError:
					pass
		return removed
