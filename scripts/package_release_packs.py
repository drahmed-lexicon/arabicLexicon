# -*- coding: utf-8 -*-
"""Package the 6 full Arabic dictionaries as sqlite3-free .zip release assets + catalog.json.

Each output archive `release_packs/<pack_id>.zip` contains ONLY:
  - <pack_id>.jsonl
  - <pack_id>.idx.json

Compressed with maximum DEFLATE level (compresslevel=9) and accompanied by
exact `size_bytes`, `sha256`, and metadata inside `release_packs/catalog.json`
matching `packDownloader.py` 100%.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import zipfile

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE_DIR = ROOT_DIR / "built_packs"
DEFAULT_OUTPUT_DIR = ROOT_DIR / "release_packs"
DEFAULT_BASE_URL = "https://github.com/OWNER/arabicLexicon/releases/download/packs-v1"

# (pack_id, canonical catalog id expected by packDownloader.FEATURED_DICTIONARIES)
PACK_SPECS: list[tuple[str, str]] = [
	("lisan_alarab", "lisanularab"),
	("qamus_almuhit", "qamoos_moheet"),
	("maqayis_allugha", "maqayys"),
	("mujam_alwasit", "mujamul_waseet"),
	("alsihah", "sehah"),
	("mujam_alghani", "mujam_ghani"),
]


def _getNvdaUserPacksDir() -> Path:
	appData = os.environ.get("APPDATA") or os.path.expanduser("~")
	return Path(appData) / "nvda" / "arabicLexicon" / "packs"


def _computeSha256(filePath: Path) -> str:
	digest = hashlib.sha256()
	with filePath.open("rb") as fh:
		for chunk in iter(lambda: fh.read(1024 * 1024), b""):
			digest.update(chunk)
	return digest.hexdigest()


def _resolveSourceDir(explicitSource: str | None) -> Path:
	if explicitSource:
		return Path(explicitSource)
	if DEFAULT_SOURCE_DIR.is_dir():
		return DEFAULT_SOURCE_DIR
	return _getNvdaUserPacksDir()


def _readPackMetadata(idxPath: Path) -> dict[str, str]:
	with idxPath.open("r", encoding="utf-8") as fh:
		data = json.load(fh)
	meta = data.get("metadata") if isinstance(data, dict) else {}
	if not isinstance(meta, dict):
		raise ValueError(f"Invalid metadata in {idxPath}")
	return {str(k): str(v) for k, v in meta.items()}


def packageReleasePacks(
	sourceDir: Path,
	outputDir: Path,
	baseUrl: str,
	catalogOnly: bool = False,
) -> list[dict[str, object]]:
	outputDir.mkdir(parents=True, exist_ok=True)
	cleanBaseUrl = baseUrl.rstrip("/")
	fallbackDir = _getNvdaUserPacksDir()

	catalogEntries: list[dict[str, object]] = []
	stats: list[dict[str, object]] = []

	for packId, catalogId in PACK_SPECS:
		jsonlPath = sourceDir / f"{packId}.jsonl"
		idxPath = sourceDir / f"{packId}.idx.json"
		if not (jsonlPath.is_file() and idxPath.is_file()):
			jsonlPath = fallbackDir / f"{packId}.jsonl"
			idxPath = fallbackDir / f"{packId}.idx.json"
		if not (jsonlPath.is_file() and idxPath.is_file()):
			raise FileNotFoundError(
				f"Missing {packId}.jsonl or {packId}.idx.json in {sourceDir} and {fallbackDir}."
			)

		meta = _readPackMetadata(idxPath)
		rawBytes = jsonlPath.stat().st_size + idxPath.stat().st_size
		zipPath = outputDir / f"{packId}.zip"

		if not catalogOnly:
			with zipfile.ZipFile(
				zipPath,
				"w",
				compression=zipfile.ZIP_DEFLATED,
				compresslevel=9,
			) as zf:
				zf.write(jsonlPath, arcname=f"{packId}.jsonl")
				zf.write(idxPath, arcname=f"{packId}.idx.json")
		elif not zipPath.is_file():
			raise FileNotFoundError(
				f"--catalog-only requires existing archive: {zipPath}"
			)

		zipBytes = zipPath.stat().st_size
		sha256 = _computeSha256(zipPath)
		savingsPct = ((rawBytes - zipBytes) / rawBytes * 100.0) if rawBytes > 0 else 0.0

		try:
			entryCount = int(meta.get("entry_count", "0"))
		except ValueError:
			entryCount = 0

		catalogEntries.append(
			{
				"id": catalogId,
				"pack_id": meta.get("pack_id", packId),
				"title": meta.get("name_ar", packId),
				"name_ar": meta.get("name_ar", packId),
				"name_en": meta.get("name_en", packId),
				"author": meta.get("author", ""),
				"category": meta.get("category", "تراثي"),
				"order_type": meta.get("order_type", "root"),
				"version": meta.get("version", "1.0.0"),
				"entries_count": entryCount,
				"format": "zip",
				"compressed_size_bytes": zipBytes,
				"size_bytes": zipBytes,
				"sha256": sha256,
				"download_url": f"{cleanBaseUrl}/{packId}.zip",
			}
		)
		stats.append(
			{
				"pack_id": packId,
				"name_ar": meta.get("name_ar", packId),
				"entries": entryCount,
				"raw_mb": rawBytes / (1024 * 1024),
				"zip_mb": zipBytes / (1024 * 1024),
				"savings_pct": savingsPct,
				"sha256": sha256,
			}
		)

	catalogPath = outputDir / "catalog.json"
	catalogPayload = {
		"version": 1,
		"base_url": cleanBaseUrl,
		"total_dicts": len(catalogEntries),
		"total_entries": sum(int(item["entries_count"]) for item in catalogEntries),
		"dicts": catalogEntries,
	}
	with catalogPath.open("w", encoding="utf-8") as fh:
		json.dump(catalogPayload, fh, ensure_ascii=False, indent=2)

	return stats


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(
		description="Package full Arabic dictionaries into sqlite3-free .zip release assets."
	)
	parser.add_argument(
		"--source-dir",
		default="",
		help="Source folder containing <pack_id>.jsonl and <pack_id>.idx.json (default: built_packs/).",
	)
	parser.add_argument(
		"--output-dir",
		default=str(DEFAULT_OUTPUT_DIR),
		help="Destination folder for .zip archives and catalog.json (default: release_packs/).",
	)
	parser.add_argument(
		"--base-url",
		default=DEFAULT_BASE_URL,
		help="Base GitHub Releases download URL for pack .zip files.",
	)
	parser.add_argument(
		"--catalog-only",
		action="store_true",
		help="Regenerate catalog.json using existing .zip files without re-compressing.",
	)
	args = parser.parse_args(argv)

	sourceDir = _resolveSourceDir(args.source_dir or None)
	outputDir = Path(args.output_dir)

	stats = packageReleasePacks(
		sourceDir=sourceDir,
		outputDir=outputDir,
		baseUrl=args.base_url,
		catalogOnly=args.catalog_only,
	)

	print(f"{'Pack ID':<18} {'Name':<20} {'Entries':>8} {'Raw MB':>8} {'Zip MB':>8} {'Saved %':>8}")
	print("-" * 76)
	totalRaw = 0.0
	totalZip = 0.0
	for s in stats:
		totalRaw += float(s["raw_mb"])
		totalZip += float(s["zip_mb"])
		print(
			f"{s['pack_id']:<18} {s['name_ar']:<20} {s['entries']:>8} "
			f"{s['raw_mb']:>8.2f} {s['zip_mb']:>8.2f} {s['savings_pct']:>7.1f}%"
		)
	totalSaved = ((totalRaw - totalZip) / totalRaw * 100.0) if totalRaw > 0 else 0.0
	print("-" * 76)
	print(f"{'TOTAL':<18} {'':<20} {'':>8} {totalRaw:>8.2f} {totalZip:>8.2f} {totalSaved:>7.1f}%")
	print(f"\nGenerated catalog: {outputDir / 'catalog.json'}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
