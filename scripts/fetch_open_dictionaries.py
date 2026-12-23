# -*- coding: utf-8 -*-
"""Download and convert full open-source Arabic dictionaries into fast schema v2 packs.

Source: https://huggingface.co/datasets/mundiah/arabic-dictionaries

Outputs per dictionary inside `built_packs/`:
  - <pack_id>.sqlite   (schema v2 + B-tree indexes on headword_norm/root_norm + FTS5)
  - <pack_id>.jsonl    (one UTF-8 JSON object per line)
  - <pack_id>.idx.json (compact byte-offset index for <5 ms NVDA lookup without sqlite3)

Automatically installs generated packs into `%APPDATA%\\nvda\\arabicLexicon\\packs\\`
unless `--no-install` is passed. Never modifies `addon/` or `.nvda-addon`.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import sqlite3
import sys
import urllib.request

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
for path in (GLOBAL_PLUGINS_DIR, SCRIPTS_DIR):
	if path not in sys.path:
		sys.path.insert(0, path)

from arabicLexicon.normalizer import extractRoot, normalizeArabic, normalizeRoot, stripDiacritics  # noqa: E402
from arabicLexicon.providers.documentImporter import _cleanTaxonomyHeadword  # noqa: E402
from arabicLexicon.providers.packDownloader import makeCleanShortSummary  # noqa: E402
from pack_builder import buildPackDatabase  # noqa: E402

CATALOG_URL = "https://huggingface.co/datasets/mundiah/arabic-dictionaries/resolve/main/catalog.json"
RAW_DIR = os.path.join(ROOT_DIR, "raw_downloads")
BUILT_DIR = os.path.join(ROOT_DIR, "built_packs")

# Target dictionaries: (hf_id, pack_id, name_ar, name_en, author, category, order_type)
TARGET_DICTS: list[tuple[str, str, str, str, str, str, str]] = [
	("lisanularab", "lisan_alarab", "لسان العرب", "Lisan Al-Arab", "ابن منظور", "تراثي", "root"),
	("qamoos_moheet", "qamus_almuhit", "القاموس المحيط", "Al-Qamus Al-Muhit", "مجد الدين الفيروزآبادي", "تراثي", "root"),
	("maqayys", "maqayis_allugha", "مقاييس اللغة", "Maqayis Al-Lugha", "أحمد بن فارس", "تراثي", "root"),
	("mujamul_waseet", "mujam_alwasit", "المعجم الوسيط", "Al-Mujam Al-Wasit", "مجمع اللغة العربية بالقاهرة", "حديث", "root"),
	("sehah", "alsihah", "الصحاح في اللغة", "Al-Sihah", "إسماعيل بن حماد الجوهري", "تراثي", "root"),
	("mujam_ghani", "mujam_alghani", "معجم الغني", "Mujam Al-Ghani", "عبد الغني أبو العزم", "حديث", "lemma"),
]

_FIRST_SENTENCE_RE = re.compile(r"^(.{12,240}?[.!؟\n])")


def _getNvdaUserPacksDir() -> str:
	appData = os.environ.get("APPDATA") or os.path.expanduser("~")
	return os.path.join(appData, "nvda", "arabicLexicon", "packs")


def _downloadFile(url: str, destPath: str) -> None:
	os.makedirs(os.path.dirname(destPath), exist_ok=True)
	req = urllib.request.Request(url, headers={"User-Agent": "ArabicLexiconNVDA/0.2.5"})
	with urllib.request.urlopen(req, timeout=60) as resp, open(destPath, "wb") as out:
		shutil.copyfileobj(resp, out)


def _fetchCatalog() -> dict[str, dict]:
	req = urllib.request.Request(CATALOG_URL, headers={"User-Agent": "ArabicLexiconNVDA/0.2.5"})
	with urllib.request.urlopen(req, timeout=30) as resp:
		data = json.loads(resp.read().decode("utf-8"))
	return {str(d["id"]): d for d in data.get("dicts", []) if isinstance(d, dict) and d.get("id")}


def _cleanHeadword(raw: str) -> str:
	cleaned = _cleanTaxonomyHeadword(str(raw or "").strip())
	cleaned = cleaned.strip("[]()«»:-—–•●▪ ")
	return re.sub(r"\s+", " ", cleaned).strip()


def _makeShortSummary(definitions: list[str]) -> str:
	return makeCleanShortSummary(definitions, maxChars=240)


def _splitDefinitionBlocks(meaning: str, explanation: str) -> list[str]:
	parts: list[str] = []
	for blob in (meaning, explanation):
		text = str(blob or "").replace("\r\n", "\n").replace("\r", "\n").strip()
		if not text:
			continue
		for line in text.split("\n"):
			line = re.sub(r"\s+", " ", line).strip()
			if line:
				parts.append(line)
	# Deduplicate consecutive identical blocks.
	deduped: list[str] = []
	for p in parts:
		if not deduped or deduped[-1] != p:
			deduped.append(p)
	return deduped


def _extractEntriesFromSourceDb(
	dbPath: str,
	nameAr: str,
	author: str,
	orderType: str,
) -> list[dict]:
	conn = sqlite3.connect(dbPath)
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

	entries: list[dict] = []
	for row in rows:
		rawWord = str(row["word"] or "").strip()
		headword = _cleanHeadword(rawWord)
		if not headword:
			continue

		definitions = _splitDefinitionBlocks(row["meaning"], row["explanation"])
		if not definitions:
			continue

		rawRoot = str(row["root"] or "").strip()
		rootNorm = normalizeRoot(rawRoot)
		if not rootNorm and orderType == "root":
			inferred = extractRoot(headword)
			if len(inferred) in (3, 4):
				rootNorm = inferred
				rawRoot = " ".join(inferred)

		headNorm = normalizeArabic(headword)
		shortSummary = _makeShortSummary(definitions)
		matter = rawRoot or headword
		citation = f"{nameAr}، {author}، مادة ({matter})." if author else f"{nameAr}، مادة ({matter})."

		entries.append(
			{
				"headword": headword,
				"headword_norm": headNorm,
				"root": rawRoot,
				"root_norm": rootNorm,
				"morph_pattern": "",
				"short_summary": shortSummary,
				"definitions": definitions,
				"examples": [],
				"citation": citation,
			}
		)
	return entries


def buildAndInstall(
	dictIds: list[str] | None = None,
	install: bool = True,
) -> list[dict[str, object]]:
	os.makedirs(RAW_DIR, exist_ok=True)
	os.makedirs(BUILT_DIR, exist_ok=True)

	print("Fetching catalog.json from Hugging Face...")
	catalog = _fetchCatalog()
	print(f"Catalog loaded: {len(catalog)} dictionaries available.")

	targets = TARGET_DICTS
	if dictIds:
		wanted = set(dictIds)
		targets = [t for t in TARGET_DICTS if t[0] in wanted or t[1] in wanted]

	userPacksDir = _getNvdaUserPacksDir()
	if install:
		os.makedirs(userPacksDir, exist_ok=True)

	report: list[dict[str, object]] = []
	for hfId, packId, nameAr, nameEn, author, category, orderType in targets:
		catItem = catalog.get(hfId)
		if not catItem:
			print(f"[SKIP] '{hfId}' not found in catalog.")
			continue

		gzPath = os.path.join(RAW_DIR, f"{hfId}.db.gz")
		dbPath = os.path.join(RAW_DIR, f"{hfId}.db")

		if not os.path.isfile(gzPath):
			print(f"[DOWNLOAD] {nameAr} ({hfId}) from {catItem['download_url']}...")
			_downloadFile(catItem["download_url"], gzPath)
		else:
			print(f"[CACHED] Using existing {gzPath}")

		if not os.path.isfile(dbPath):
			print(f"[DECOMPRESS] {gzPath} -> {dbPath}")
			with gzip.open(gzPath, "rb") as src, open(dbPath, "wb") as dst:
				shutil.copyfileobj(src, dst)

		print(f"[CONVERT] {nameAr} ({packId})...")
		entries = _extractEntriesFromSourceDb(dbPath, nameAr=nameAr, author=author, orderType=orderType)
		meta = {
			"pack_id": packId,
			"name_ar": nameAr,
			"name_en": nameEn,
			"author": author,
			"category": category,
			"order_type": orderType,
			"version": "1.0.0",
		}
		outSqlite = os.path.join(BUILT_DIR, f"{packId}.sqlite")
		count = buildPackDatabase(
			outSqlite,
			meta,
			entries,
			writeJsonCompanion=False,
			writeIndexedJsonl=True,
		)

		baseOut = os.path.splitext(outSqlite)[0]
		outJsonl = f"{baseOut}.jsonl"
		outIdx = f"{baseOut}.idx.json"

		sqliteMb = os.path.getsize(outSqlite) / (1024 * 1024)
		jsonlMb = os.path.getsize(outJsonl) / (1024 * 1024)
		idxMb = os.path.getsize(outIdx) / (1024 * 1024)

		print(
			f"  -> {count} entries | sqlite={sqliteMb:.2f} MB | jsonl={jsonlMb:.2f} MB | idx={idxMb:.2f} MB"
		)

		if install:
			for srcFile in (outSqlite, outJsonl, outIdx):
				shutil.copy2(srcFile, os.path.join(userPacksDir, os.path.basename(srcFile)))
			print(f"  -> Installed to {userPacksDir}")

		report.append(
			{
				"pack_id": packId,
				"name_ar": nameAr,
				"entries": count,
				"sqlite_mb": round(sqliteMb, 2),
				"jsonl_mb": round(jsonlMb, 2),
				"idx_mb": round(idxMb, 2),
			}
		)

	return report


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(
		description="Fetch and convert full open-source Arabic dictionaries into fast NVDA packs."
	)
	parser.add_argument(
		"--dicts",
		nargs="*",
		help="Optional subset of dictionary IDs to fetch (default: all 6).",
	)
	parser.add_argument(
		"--no-install",
		action="store_true",
		help="Build packs into built_packs/ without copying to NVDA user packs folder.",
	)
	args = parser.parse_args(argv)
	buildAndInstall(dictIds=args.dicts, install=not args.no_install)
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
