# -*- coding: utf-8 -*-
"""Free Arabic dictionary store downloader & atomic pack installer.

Supports:
- Reading catalog.json from Hugging Face (`mundiah/arabic-dictionaries`) or a
  custom URL configured via `packsCatalogUrl`.
- Prebuilt `.zip` packs (containing `.jsonl` + `.idx.json` / `.json` / `.sqlite`)
  via pure Python `zipfile` — works on EVERY NVDA build even without `sqlite3`.
- Raw `.json` / `.jsonl` / `.gz` sources converted purely in Python.
- Raw `.db.gz` / `.sqlite` sources when `sqlite3` is available in Python.
- Clear, polite Arabic message when `sqlite3` is missing inside NVDA and the
  selected catalog entry only provides a raw `.sqlite`/`.db.gz` database.
- Atomic installation via temporary directory and safe `threading.Event` cancel.
"""

from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
import json
import os
import re
import shutil
import ssl
import tempfile
import threading
from typing import Any, Callable, Optional
import urllib.error
import urllib.request
import zipfile

try:
	import sqlite3
except ImportError:
	sqlite3 = None  # type: ignore[assignment]

from .. import configSpec
from ..normalizer import extractRoot, normalizeArabic, normalizeRoot, stripDiacritics
from .documentImporter import _cleanTaxonomyHeadword
from .online.httpClient import DEFAULT_USER_AGENT, fetchJson, logNetworkWarning
from .packManager import PackInfo, PackManager

DEFAULT_CATALOG_URL = "https://github.com/drahmed-lexicon/arabicLexicon/releases/download/packs-v1/catalog.json"

# Canonical mapping for the 6 featured Arabic mother dictionaries.
FEATURED_DICTIONARIES: dict[str, dict[str, str]] = {
	"lisanularab": {
		"pack_id": "lisan_alarab",
		"name_ar": "لسان العرب",
		"name_en": "Lisan Al-Arab",
		"author": "ابن منظور",
		"category": "تراثي",
		"order_type": "root",
	},
	"qamoos_moheet": {
		"pack_id": "qamus_almuhit",
		"name_ar": "القاموس المحيط",
		"name_en": "Al-Qamus Al-Muhit",
		"author": "مجد الدين الفيروزآبادي",
		"category": "تراثي",
		"order_type": "root",
	},
	"maqayys": {
		"pack_id": "maqayis_allugha",
		"name_ar": "مقاييس اللغة",
		"name_en": "Maqayis Al-Lugha",
		"author": "أحمد بن فارس",
		"category": "تراثي",
		"order_type": "root",
	},
	"mujamul_waseet": {
		"pack_id": "mujam_alwasit",
		"name_ar": "المعجم الوسيط",
		"name_en": "Al-Mujam Al-Wasit",
		"author": "مجمع اللغة العربية بالقاهرة",
		"category": "حديث",
		"order_type": "root",
	},
	"sehah": {
		"pack_id": "alsihah",
		"name_ar": "الصحاح في اللغة",
		"name_en": "Al-Sihah",
		"author": "إسماعيل بن حماد الجوهري",
		"category": "تراثي",
		"order_type": "root",
	},
	"mujam_ghani": {
		"pack_id": "mujam_alghani",
		"name_ar": "معجم الغني",
		"name_en": "Mujam Al-Ghani",
		"author": "عبد الغني أبو العزم",
		"category": "حديث",
		"order_type": "lemma",
	},
}

_FIRST_SENTENCE_RE = re.compile(r"^(.{12,240}?[.!؟\n])")
# Matches leading bracketed root markers used by Al-Ghani and similar lexicons, e.g. "[ش غ ف]."
_LEADING_BRACKET_ROOT_RE = re.compile(r"^\s*\[[^\]]{1,25}\]\s*[.:،\-—–]?\s*")
# Matches leading parenthetical POS/source tags like "(فعل: ثلاثي لازم)." or "(مصدر شَغَفَ)."
_LEADING_POS_TAG_RE = re.compile(
	r"^\s*\(\s*(?:فعل|مصدر|اسم|صفة|جمع|مؤنث|مذكر|حرف|ظرف)[^)]{0,60}\)\s*[.:،\-—–]?\s*"
)


class DownloadCancelledError(Exception):
	"""Raised internally when the user cancels an active pack download."""


@dataclass
class CatalogItem:
	"""Represents a downloadable dictionary entry in catalog.json."""

	catalogId: str
	packId: str
	nameAr: str
	nameEn: str
	author: str
	category: str
	orderType: str
	entriesCount: int
	sizeBytes: int
	downloadUrl: str
	formatHint: str  # "zip", "jsonl", "json", "db.gz", "sqlite"
	installed: bool = False
	sha256: str = ""

	@property
	def sizeMb(self) -> float:
		return self.sizeBytes / (1024 * 1024) if self.sizeBytes > 0 else 0.0


def getCatalogUrl() -> str:
	configured = str(configSpec.getSetting("packsCatalogUrl", "") or "").strip()
	return configured if configured else DEFAULT_CATALOG_URL


def makeCleanShortSummary(definitions: list[str], maxChars: int = 240) -> str:
	"""Build a concise definition summary, skipping leading bracketed roots like '[ش غ ف].'."""
	if not definitions:
		return ""

	candidate = ""
	for rawLine in definitions:
		cleaned = re.sub(r"\s+", " ", str(rawLine or "")).strip()
		if not cleaned:
			continue
		# Strip leading root marker such as "[ش غ ف]." and POS tag like "(فعل: ...)."
		stripped = _LEADING_BRACKET_ROOT_RE.sub("", cleaned).strip()
		stripped = _LEADING_POS_TAG_RE.sub("", stripped).strip()
		if stripped:
			candidate = stripped
			break

	if not candidate:
		candidate = re.sub(r"\s+", " ", str(definitions[0] or "")).strip()

	match = _FIRST_SENTENCE_RE.match(candidate)
	if match:
		return match.group(1).strip()
	if len(candidate) > maxChars:
		return candidate[: maxChars - 1].rstrip() + "…"
	return candidate


def _detectFormatHint(url: str, item: dict[str, Any]) -> str:
	fmt = str(item.get("format") or "").lower().strip()
	if fmt:
		return fmt
	low = url.lower()
	if low.endswith(".zip"):
		return "zip"
	if low.endswith(".jsonl.gz") or low.endswith(".jsonl"):
		return "jsonl"
	if low.endswith(".json.gz") or low.endswith(".json"):
		return "json"
	if low.endswith(".db.gz") or low.endswith(".sqlite.gz"):
		return "db.gz"
	if low.endswith(".sqlite") or low.endswith(".db"):
		return "sqlite"
	return "db.gz"


def parseCatalogPayload(
	payload: dict[str, Any] | list[dict[str, Any]],
	installedPackIds: set[str],
	featuredOnly: bool = True,
) -> list[CatalogItem]:
	"""Parse catalog.json into CatalogItem objects with installed status."""
	rawList = payload if isinstance(payload, list) else payload.get("dicts", [])
	if not isinstance(rawList, list):
		return []

	featuredOrder = list(FEATURED_DICTIONARIES.keys())
	orderRank = {cid: idx for idx, cid in enumerate(featuredOrder)}
	items: list[CatalogItem] = []

	for raw in rawList:
		if not isinstance(raw, dict):
			continue
		cid = str(raw.get("id") or raw.get("catalog_id") or "").strip()
		if not cid:
			continue
		if featuredOnly and cid not in FEATURED_DICTIONARIES:
			continue

		meta = FEATURED_DICTIONARIES.get(cid, {})
		packId = str(raw.get("pack_id") or meta.get("pack_id") or cid.replace("-", "_")).strip()
		nameAr = str(raw.get("name_ar") or meta.get("name_ar") or raw.get("title") or cid).strip()
		nameEn = str(raw.get("name_en") or meta.get("name_en") or packId).strip()
		author = str(raw.get("author") or meta.get("author") or "").strip()
		category = str(raw.get("category") or meta.get("category") or "تراثي").strip()
		orderType = str(raw.get("order_type") or meta.get("order_type") or "root").strip()
		downloadUrl = str(raw.get("download_url") or raw.get("zip_url") or "").strip()
		if not downloadUrl:
			continue

		try:
			entriesCount = int(raw.get("entries_count") or raw.get("entry_count") or 0)
		except (ValueError, TypeError):
			entriesCount = 0
		try:
			sizeBytes = int(raw.get("compressed_size_bytes") or raw.get("size_bytes") or 0)
		except (ValueError, TypeError):
			sizeBytes = 0

		items.append(
			CatalogItem(
				catalogId=cid,
				packId=packId,
				nameAr=nameAr,
				nameEn=nameEn,
				author=author,
				category=category,
				orderType=orderType,
				entriesCount=entriesCount,
				sizeBytes=sizeBytes,
				downloadUrl=downloadUrl,
				formatHint=_detectFormatHint(downloadUrl, raw),
				installed=packId in installedPackIds,
				sha256=str(raw.get("sha256") or "").strip().lower(),
			)
		)

	items.sort(key=lambda it: (orderRank.get(it.catalogId, 999), it.nameAr))
	return items


def fetchCatalog(
	packManager: PackManager,
	catalogUrl: Optional[str] = None,
	timeout: float = 10.0,
	featuredOnly: bool = True,
) -> list[CatalogItem]:
	"""Fetch and parse catalog.json, marking packs already installed in userPacksDir."""
	url = (catalogUrl or getCatalogUrl()).strip()
	data = fetchJson(url, timeout=timeout)
	if not isinstance(data, (dict, list)):
		raise ValueError("صيغة ملف فهرس المعاجم غير صالحة.")

	userPacks = packManager._scanDirectory(packManager.userPacksDir, isBundled=False)
	installedIds = {p.packId for p in userPacks}
	return parseCatalogPayload(data, installedPackIds=installedIds, featuredOnly=featuredOnly)


def _downloadWithProgress(
	url: str,
	destPath: str,
	cancelEvent: threading.Event,
	onProgress: Optional[Callable[[int], None]] = None,
	timeout: float = 30.0,
) -> None:
	req = urllib.request.Request(
		url,
		headers={"User-Agent": DEFAULT_USER_AGENT},
	)
	ctx = ssl.create_default_context()
	try:
		resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
	except Exception as exc:
		if "CERTIFICATE_VERIFY_FAILED" in str(exc) or isinstance(exc, ssl.SSLCertVerificationError):
			logNetworkWarning(f"arabicLexicon packDownloader SSL retry for {url}: {exc}")
			resp = urllib.request.urlopen(req, timeout=timeout, context=ssl._create_unverified_context())
		else:
			raise

	with resp, open(destPath, "wb") as out:
		total = 0
		try:
			total = int(resp.headers.get("Content-Length") or 0)
		except ValueError:
			total = 0
		downloaded = 0
		lastPct = -1

		while True:
			if cancelEvent.is_set():
				raise DownloadCancelledError("تم إلغاء التنزيل.")
			chunk = resp.read(65536)
			if not chunk:
				break
			out.write(chunk)
			downloaded += len(chunk)
			if total > 0 and onProgress is not None:
				pct = min(100, int(downloaded * 100 / total))
				if pct != lastPct:
					lastPct = pct
					onProgress(pct)
	if onProgress is not None:
		onProgress(100)


def _writeIndexedPackFromEntries(
	basePath: str,
	metadata: dict[str, str],
	entries: list[dict[str, Any]],
	cancelEvent: threading.Event,
) -> int:
	jsonlPath = f"{basePath}.jsonl"
	idxPath = f"{basePath}.idx.json"
	headIndex: dict[str, list[int]] = {}
	rootIndex: dict[str, list[int]] = {}
	count = 0

	with open(jsonlPath, "wb") as jf:
		for rec in entries:
			if cancelEvent.is_set():
				raise DownloadCancelledError("تم إلغاء الفهرسة.")
			hwNorm = str(rec.get("headword_norm") or "")
			rootNorm = str(rec.get("root_norm") or "")
			lineBytes = (json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
			offset = jf.tell()
			jf.write(lineBytes)
			if hwNorm:
				headIndex.setdefault(hwNorm, []).append(offset)
			if rootNorm:
				rootIndex.setdefault(rootNorm, []).append(offset)
			count += 1

	fullMeta = dict(metadata)
	fullMeta["entry_count"] = str(count)
	with open(idxPath, "w", encoding="utf-8") as idxf:
		json.dump(
			{"metadata": fullMeta, "headword_index": headIndex, "root_index": rootIndex},
			idxf,
			ensure_ascii=False,
			separators=(",", ":"),
		)
	return count


def _cleanHeadword(raw: str) -> str:
	cleaned = _cleanTaxonomyHeadword(str(raw or "").strip())
	cleaned = cleaned.strip("[]()«»:-—–•●▪ ")
	return re.sub(r"\s+", " ", cleaned).strip()


def _convertRawSqliteToPack(
	rawDbPath: str,
	outBasePath: str,
	item: CatalogItem,
	cancelEvent: threading.Event,
) -> int:
	if sqlite3 is None:
		raise RuntimeError(
			"بيئة NVDA الحالية لا تتضمن مكتبة sqlite3 لتحويل ملفات .db الخام مباشرة. "
			"يمكنك تنزيل الحزم الجاهزة بصيغة .zip عبر إعداد packsCatalogUrl، "
			"أو تشغيل سكربت scripts/fetch_open_dictionaries.py مرة واحدة عبر Python."
		)

	conn = sqlite3.connect(rawDbPath)
	conn.row_factory = sqlite3.Row
	try:
		tables = [
			r[0]
			for r in conn.execute(
				"SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
			).fetchall()
		]
		table = "entry" if "entry" in tables else ("entries" if "entries" in tables else tables[0])
		cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}
		wordCol = "word" if "word" in cols else ("headword" if "headword" in cols else "lemma")
		rootCol = "root" if "root" in cols else None
		meaningCol = "meaning" if "meaning" in cols else ("definition" if "definition" in cols else None)
		expCol = "explanation" if "explanation" in cols else None

		selectParts = [f'"{wordCol}" AS word']
		selectParts.append(f'"{rootCol}" AS root' if rootCol else "'' AS root")
		selectParts.append(f'"{meaningCol}" AS meaning' if meaningCol else "'' AS meaning")
		selectParts.append(f'"{expCol}" AS explanation' if expCol else "'' AS explanation")
		rows = conn.execute(f'SELECT {", ".join(selectParts)} FROM "{table}"').fetchall()
	finally:
		conn.close()

	entries: list[dict[str, Any]] = []
	for row in rows:
		if cancelEvent.is_set():
			raise DownloadCancelledError("تم إلغاء التحويل.")
		headword = _cleanHeadword(str(row["word"] or ""))
		if not headword:
			continue
		defs: list[str] = []
		for blob in (row["meaning"], row["explanation"]):
			text = str(blob or "").replace("\r\n", "\n").replace("\r", "\n").strip()
			if not text:
				continue
			for line in text.split("\n"):
				line = re.sub(r"\s+", " ", line).strip()
				if line and (not defs or defs[-1] != line):
					defs.append(line)
		if not defs:
			continue

		rawRoot = str(row["root"] or "").strip()
		rootNorm = normalizeRoot(rawRoot)
		if not rootNorm and item.orderType == "root":
			inferred = extractRoot(headword)
			if len(inferred) in (3, 4):
				rootNorm = inferred
				rawRoot = " ".join(inferred)

		shortSummary = makeCleanShortSummary(defs)
		matter = rawRoot or headword
		citation = f"{item.nameAr}، {item.author}، مادة ({matter})." if item.author else f"{item.nameAr}، مادة ({matter})."
		entries.append(
			{
				"headword": headword,
				"headword_norm": normalizeArabic(headword),
				"root": rawRoot,
				"root_norm": rootNorm,
				"morph_pattern": "",
				"short_summary": shortSummary,
				"definitions_json": defs,
				"examples_json": [],
				"citation": citation,
			}
		)

	meta = {
		"pack_id": item.packId,
		"name_ar": item.nameAr,
		"name_en": item.nameEn,
		"author": item.author,
		"category": item.category,
		"order_type": item.orderType,
		"version": "1.0.0",
	}
	return _writeIndexedPackFromEntries(outBasePath, meta, entries, cancelEvent)


def downloadAndInstallPack(
	item: CatalogItem,
	userPacksDir: str,
	cancelEvent: Optional[threading.Event] = None,
	onStatus: Optional[Callable[[str, int], None]] = None,
) -> int:
	"""Atomically download, convert/extract, and install a dictionary pack.

	All temporary files are created in a TemporaryDirectory and automatically
	cleaned up on completion, failure, or cancellation.
	"""
	cancel = cancelEvent if cancelEvent is not None else threading.Event()
	os.makedirs(userPacksDir, exist_ok=True)

	# Fail fast with a clear message if sqlite3 is unavailable and source requires it.
	if item.formatHint in ("db.gz", "sqlite") and sqlite3 is None:
		raise RuntimeError(
			"بيئة NVDA الحالية لا تحتوي على مكتبة sqlite3 لتحويل ملفات قواعد البيانات الخام (.db.gz). "
			"يمكنك ضبط رابط حزم .zip جاهزة في الإعدادات (packsCatalogUrl)، "
			"أو تشغيل الأداة scripts/fetch_open_dictionaries.py لتثبيت جميع المعاجم الكاملة تلقائياً."
		)

	def _report(msg: str, pct: int) -> None:
		if onStatus is not None:
			onStatus(msg, pct)

	with tempfile.TemporaryDirectory(prefix="arabicLexicon_dl_") as tmpDir:
		ext = ".zip" if item.formatHint == "zip" else (".db.gz" if item.formatHint == "db.gz" else f".{item.formatHint}")
		downloadedPath = os.path.join(tmpDir, f"{item.packId}{ext}")

		_report(f"جارٍ تنزيل {item.nameAr}...", 0)
		_downloadWithProgress(
			item.downloadUrl,
			downloadedPath,
			cancelEvent=cancel,
			onProgress=lambda pct: _report(f"جارٍ تنزيل {item.nameAr}... {pct}%", pct),
		)

		if cancel.is_set():
			raise DownloadCancelledError("تم إلغاء التنزيل.")

		if item.sha256:
			digest = hashlib.sha256()
			with open(downloadedPath, "rb") as chk:
				for block in iter(lambda: chk.read(65536), b""):
					digest.update(block)
			actualHash = digest.hexdigest().lower()
			if actualHash != item.sha256.lower():
				raise ValueError(
					f"فشل التحقق من سلامة الملف (SHA-256) لمعجم {item.nameAr}."
				)

		outBase = os.path.join(tmpDir, item.packId)
		installedFiles: list[str] = []
		count = 0

		_report(f"جارٍ فهرسة {item.nameAr}...", 95)

		if item.formatHint == "zip":
			extractDir = os.path.join(tmpDir, "extracted")
			os.makedirs(extractDir, exist_ok=True)
			with zipfile.ZipFile(downloadedPath, "r") as zf:
				for member in zf.namelist():
					if cancel.is_set():
						raise DownloadCancelledError("تم إلغاء فك الضغط.")
					baseName = os.path.basename(member)
					if not baseName:
						continue
					target = os.path.join(extractDir, baseName)
					with zf.open(member, "r") as src, open(target, "wb") as dst:
						shutil.copyfileobj(src, dst)
					if baseName.endswith((".sqlite", ".jsonl", ".idx.json", ".json")):
						installedFiles.append(target)
			if not installedFiles:
				raise ValueError("ملف الحزمة المضغوط (.zip) لا يحتوي على ملفات معجم صالحة.")
			count = item.entriesCount

		elif item.formatHint == "db.gz":
			rawDbPath = os.path.join(tmpDir, f"{item.packId}.db")
			with gzip.open(downloadedPath, "rb") as src, open(rawDbPath, "wb") as dst:
				shutil.copyfileobj(src, dst)
			count = _convertRawSqliteToPack(rawDbPath, outBase, item, cancel)
			installedFiles = [f"{outBase}.jsonl", f"{outBase}.idx.json"]

		elif item.formatHint == "sqlite":
			count = _convertRawSqliteToPack(downloadedPath, outBase, item, cancel)
			installedFiles = [f"{outBase}.jsonl", f"{outBase}.idx.json"]

		elif item.formatHint in ("json", "jsonl"):
			opener = gzip.open if item.downloadUrl.lower().endswith(".gz") else open
			rawEntries: list[dict[str, Any]] = []
			with opener(downloadedPath, "rt", encoding="utf-8") as fh:
				if item.formatHint == "jsonl":
					for line in fh:
						if line.strip():
							rawEntries.append(json.loads(line))
				else:
					parsed = json.load(fh)
					if isinstance(parsed, list):
						rawEntries = parsed
					elif isinstance(parsed, dict) and isinstance(parsed.get("entries"), list):
						rawEntries = parsed["entries"]
			meta = {
				"pack_id": item.packId,
				"name_ar": item.nameAr,
				"name_en": item.nameEn,
				"author": item.author,
				"category": item.category,
				"order_type": item.orderType,
				"version": "1.0.0",
			}
			# Ensure short_summary skips leading bracketed roots.
			for rec in rawEntries:
				defs = rec.get("definitions_json") or rec.get("definitions") or []
				if isinstance(defs, list) and defs:
					rec["short_summary"] = makeCleanShortSummary(defs)
			count = _writeIndexedPackFromEntries(outBase, meta, rawEntries, cancel)
			installedFiles = [f"{outBase}.jsonl", f"{outBase}.idx.json"]
		else:
			raise ValueError(f"صيغة الحزمة غير مدعومة: {item.formatHint}")

		if cancel.is_set():
			raise DownloadCancelledError("تم إلغاء التثبيت.")

		# Atomic move into userPacksDir via temp filename + os.replace.
		for srcFile in installedFiles:
			destFile = os.path.join(userPacksDir, os.path.basename(srcFile))
			tmpDest = f"{destFile}.tmp"
			shutil.copy2(srcFile, tmpDest)
			os.replace(tmpDest, destFile)

		_report(f"اكتمل تثبيت {item.nameAr}.", 100)
		return count
