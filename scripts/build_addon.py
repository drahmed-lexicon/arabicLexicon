# -*- coding: utf-8 -*-
"""Package the Arabic Lexicon NVDA add-on into an installable .nvda-addon archive."""

from __future__ import annotations

import os
import re
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST_PATH = os.path.join(ROOT_DIR, "manifest.ini")
ADDON_DIR = os.path.join(ROOT_DIR, "addon")

EXCLUDED_DIRS = {"__pycache__", "user_packs"}
EXCLUDED_EXTENSIONS = {".pyc", ".pyo"}
EXCLUDED_FILES = {"cache.sqlite", "cache.json", "user_data.sqlite", "user_data.json"}


def readAddonVersion() -> tuple[str, str]:
	"""Extract addon name and version from manifest.ini."""
	name = "arabicLexicon"
	version = "0.2.0"
	with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
		content = fh.read()
	nameMatch = re.search(r"^name\s*=\s*(.+)$", content, re.MULTILINE)
	verMatch = re.search(r"^version\s*=\s*(.+)$", content, re.MULTILINE)
	if nameMatch:
		name = nameMatch.group(1).strip().strip('"').strip("'")
	if verMatch:
		version = verMatch.group(1).strip().strip('"').strip("'")
	return name, version


def buildAddon() -> tuple[str, list[str]]:
	"""Create the .nvda-addon zip file and return (outputPath, archivedMembers)."""
	if not os.path.isfile(MANIFEST_PATH):
		raise FileNotFoundError(f"Missing manifest.ini at {MANIFEST_PATH}")
	if not os.path.isdir(ADDON_DIR):
		raise FileNotFoundError(f"Missing addon directory at {ADDON_DIR}")

	name, version = readAddonVersion()
	outputPath = os.path.join(ROOT_DIR, f"{name}-{version}.nvda-addon")
	if os.path.exists(outputPath):
		os.remove(outputPath)

	archived: list[str] = []
	with zipfile.ZipFile(outputPath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
		zf.write(MANIFEST_PATH, arcname="manifest.ini")
		archived.append("manifest.ini")

		for dirPath, dirNames, fileNames in os.walk(ADDON_DIR):
			dirNames[:] = [d for d in sorted(dirNames) if d not in EXCLUDED_DIRS]
			for fileName in sorted(fileNames):
				if fileName in EXCLUDED_FILES:
					continue
				if os.path.splitext(fileName)[1].lower() in EXCLUDED_EXTENSIONS:
					continue
				fullPath = os.path.join(dirPath, fileName)
				relPath = os.path.relpath(fullPath, ADDON_DIR).replace(os.sep, "/")
				zf.write(fullPath, arcname=relPath)
				archived.append(relPath)

	return outputPath, archived


def verifyArchive(archivePath: str) -> list[str]:
	"""Verify zip integrity and ensure required NVDA add-on files are present."""
	with zipfile.ZipFile(archivePath, "r") as zf:
		badFile = zf.testzip()
		if badFile is not None:
			raise RuntimeError(f"Corrupt file in archive: {badFile}")
		names = zf.namelist()
		required = [
			"manifest.ini",
			"doc/ar/readme.html",
			"doc/en/readme.html",
			"globalPlugins/arabicLexicon/__init__.py",
			"globalPlugins/arabicLexicon/citationSearch.py",
			"globalPlugins/arabicLexicon/configSpec.py",
			"globalPlugins/arabicLexicon/docxExporter.py",
			"globalPlugins/arabicLexicon/engine.py",
			"globalPlugins/arabicLexicon/historyStore.py",
			"globalPlugins/arabicLexicon/normalizer.py",
			"globalPlugins/arabicLexicon/phonetics.py",
			"globalPlugins/arabicLexicon/settings.py",
			"globalPlugins/arabicLexicon/textCapture.py",
			"globalPlugins/arabicLexicon/uiRenderer.py",
			"globalPlugins/arabicLexicon/webDictionaries.py",
			"globalPlugins/arabicLexicon/dialogs/historyDialog.py",
			"globalPlugins/arabicLexicon/dialogs/packManagerDialog.py",
			"globalPlugins/arabicLexicon/dialogs/packStoreDialog.py",
			"globalPlugins/arabicLexicon/providers/documentImporter.py",
			"globalPlugins/arabicLexicon/providers/packDownloader.py",
			"globalPlugins/arabicLexicon/providers/packManager.py",
			"globalPlugins/arabicLexicon/providers/sqliteProvider.py",
			"globalPlugins/arabicLexicon/providers/online/httpClient.py",
			"globalPlugins/arabicLexicon/providers/online/wiktionaryProvider.py",
			"globalPlugins/arabicLexicon/providers/online/wikipediaProvider.py",
			"globalPlugins/arabicLexicon/providers/online/riyadhProvider.py",
			"globalPlugins/arabicLexicon/providers/online/almaanyProvider.py",
			"globalPlugins/arabicLexicon/providers/online/bahethProvider.py",
			"globalPlugins/arabicLexicon/data/packs/mujam_alwasit.sqlite",
			"globalPlugins/arabicLexicon/data/packs/mujam_alwasit.json",
			"globalPlugins/arabicLexicon/data/packs/lisan_alarab.sqlite",
			"globalPlugins/arabicLexicon/data/packs/lisan_alarab.json",
			"globalPlugins/arabicLexicon/data/packs/maqayis_allugha.sqlite",
			"globalPlugins/arabicLexicon/data/packs/maqayis_allugha.json",
			"globalPlugins/arabicLexicon/data/packs/qamus_almuhit.sqlite",
			"globalPlugins/arabicLexicon/data/packs/qamus_almuhit.json",
		]
		for req in required:
			if req not in names:
				raise RuntimeError(f"Missing required archived file: {req}")
		return names


if __name__ == "__main__":
	outPath, files = buildAddon()
	verified = verifyArchive(outPath)
	print(f"Created {outPath} ({len(files)} files verified, {len(verified)} entries).")
	for item in verified:
		print(f"  - {item}")
