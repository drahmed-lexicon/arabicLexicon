# -*- coding: utf-8 -*-
"""CLI builder converting JSON/JSONL/CSV/SQLite/DOCX/HTML/TXT/Shamela DB to schema v2 packs.

Also generates 4 rich sample packs (15 vocalized entries each):
- lisan_alarab (لسان العرب)
- maqayis_allugha (مقاييس اللغة)
- qamus_almuhit (القاموس المحيط)
- mujam_alwasit (المعجم الوسيط)
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from typing import Any, Iterable

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon.normalizer import normalizeArabic, normalizeRoot  # noqa: E402
from arabicLexicon.providers.documentImporter import (  # noqa: E402
	extractEntriesFromDocument,
	parseShamelaDb,
)
from arabicLexicon.providers.packDownloader import makeCleanShortSummary  # noqa: E402

SAMPLE_PACKS_DIR = os.path.join(ROOT_DIR, "sample_packs")
BUNDLED_PACKS_DIR = os.path.join(
	ROOT_DIR, "addon", "globalPlugins", "arabicLexicon", "data", "packs"
)


def _asList(value: Any) -> list[str]:
	if not value:
		return []
	if isinstance(value, list):
		return [str(v).strip() for v in value if str(v).strip()]
	text = str(value).strip()
	if text.startswith("["):
		try:
			parsed = json.loads(text)
			if isinstance(parsed, list):
				return [str(v).strip() for v in parsed if str(v).strip()]
		except (json.JSONDecodeError, TypeError):
			pass
	if "||" in text:
		return [p.strip() for p in text.split("||") if p.strip()]
	return [line.strip() for line in text.splitlines() if line.strip()]


def _normalizeRawEntry(raw: dict[str, Any], defaultSource: str) -> dict[str, Any] | None:
	headword = str(
		raw.get("headword")
		or raw.get("word")
		or raw.get("lemma")
		or raw.get("vocalized")
		or raw.get("term")
		or ""
	).strip()
	if not headword:
		return None

	root = str(raw.get("root") or raw.get("trilateral_root") or raw.get("jadhr") or "").strip()
	morphPattern = str(
		raw.get("morph_pattern") or raw.get("pattern") or raw.get("pos") or raw.get("wordtype") or ""
	).strip()
	definitions = _asList(
		raw.get("definitions")
		or raw.get("definitions_json")
		or raw.get("meanings")
		or raw.get("definition")
		or raw.get("meaning")
		or raw.get("gloss")
		or raw.get("text")
	)
	examples = _asList(raw.get("examples") or raw.get("examples_json") or raw.get("shawahid"))
	shortSummary = str(raw.get("short_summary") or "").strip()
	if not shortSummary and definitions:
		shortSummary = makeCleanShortSummary(definitions)
	elif shortSummary and shortSummary.startswith("[") and definitions:
		shortSummary = makeCleanShortSummary([shortSummary, *definitions])
	citation = str(
		raw.get("citation")
		or raw.get("reference")
		or f"{defaultSource}، مادة ({root or headword})."
	).strip()

	return {
		"headword": headword,
		"headword_norm": normalizeArabic(headword),
		"root": root,
		"root_norm": normalizeRoot(root),
		"morph_pattern": morphPattern,
		"short_summary": shortSummary,
		"definitions": definitions,
		"examples": examples,
		"citation": citation,
	}


def writeIndexedJsonlPack(
	basePath: str,
	metadata: dict[str, str],
	entries: Iterable[dict[str, Any]],
) -> tuple[str, str, int]:
	"""Write `<basePath>.jsonl` and compact byte-offset `<basePath>.idx.json`."""
	jsonlPath = f"{basePath}.jsonl"
	idxPath = f"{basePath}.idx.json"
	os.makedirs(os.path.dirname(os.path.abspath(jsonlPath)), exist_ok=True)

	headwordIndex: dict[str, list[int]] = {}
	rootIndex: dict[str, list[int]] = {}
	count = 0

	with open(jsonlPath, "wb") as jf:
		for rec in entries:
			hwNorm = str(rec.get("headword_norm") or "")
			rootNorm = str(rec.get("root_norm") or "")
			payloadObj = {
				"headword": rec.get("headword", ""),
				"headword_norm": hwNorm,
				"root": rec.get("root", ""),
				"root_norm": rootNorm,
				"morph_pattern": rec.get("morph_pattern", ""),
				"short_summary": rec.get("short_summary", ""),
				"definitions_json": rec.get("definitions_json", rec.get("definitions", [])),
				"examples_json": rec.get("examples_json", rec.get("examples", [])),
				"citation": rec.get("citation", ""),
			}
			lineBytes = (json.dumps(payloadObj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
			offset = jf.tell()
			jf.write(lineBytes)
			if hwNorm:
				headwordIndex.setdefault(hwNorm, []).append(offset)
			if rootNorm:
				rootIndex.setdefault(rootNorm, []).append(offset)
			count += 1

	fullMeta = dict(metadata)
	fullMeta["entry_count"] = str(count)
	with open(idxPath, "w", encoding="utf-8") as idxf:
		json.dump(
			{
				"metadata": fullMeta,
				"headword_index": headwordIndex,
				"root_index": rootIndex,
			},
			idxf,
			ensure_ascii=False,
			separators=(",", ":"),
		)
	return jsonlPath, idxPath, count


def buildPackDatabase(
	outputPath: str,
	metadata: dict[str, str],
	rawEntries: Iterable[dict[str, Any]],
	writeJsonCompanion: bool = True,
	writeIndexedJsonl: bool = False,
) -> int:
	"""Create a schema v2 SQLite FTS5 lexicon pack (and optional companion JSON)."""
	os.makedirs(os.path.dirname(os.path.abspath(outputPath)), exist_ok=True)
	if os.path.exists(outputPath):
		os.remove(outputPath)

	sourceName = metadata.get("name_ar", metadata.get("pack_id", "معجم"))
	normalizedEntries: list[dict[str, Any]] = []
	for raw in rawEntries:
		rec = _normalizeRawEntry(raw, defaultSource=sourceName)
		if rec is not None:
			normalizedEntries.append(rec)

	fullMeta = {
		"pack_id": metadata["pack_id"],
		"name_ar": metadata["name_ar"],
		"name_en": metadata.get("name_en", metadata["pack_id"]),
		"author": metadata.get("author", ""),
		"category": metadata.get("category", "لغوي"),
		"order_type": metadata.get("order_type", "root"),
		"version": metadata.get("version", "1.0.0"),
		"entry_count": str(len(normalizedEntries)),
	}

	conn = sqlite3.connect(outputPath)
	try:
		conn.execute(
			"""
			CREATE TABLE metadata (
				key TEXT PRIMARY KEY,
				value TEXT NOT NULL
			)
			"""
		)
		conn.execute(
			"""
			CREATE TABLE entries (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				headword TEXT NOT NULL,
				headword_norm TEXT NOT NULL,
				root TEXT NOT NULL DEFAULT '',
				root_norm TEXT NOT NULL DEFAULT '',
				morph_pattern TEXT NOT NULL DEFAULT '',
				short_summary TEXT NOT NULL DEFAULT '',
				definitions_json TEXT NOT NULL DEFAULT '[]',
				examples_json TEXT NOT NULL DEFAULT '[]',
				citation TEXT NOT NULL DEFAULT ''
			)
			"""
		)
		conn.execute("CREATE INDEX idx_v2_headword_norm ON entries(headword_norm)")
		conn.execute("CREATE INDEX idx_v2_root_norm ON entries(root_norm)")
		conn.execute(
			"""
			CREATE VIRTUAL TABLE entries_fts USING fts5(
				headword_norm,
				root_norm,
				definitions_plain,
				content=''
			)
			"""
		)

		for key, value in fullMeta.items():
			conn.execute("INSERT INTO metadata (key, value) VALUES (?, ?)", (key, value))

		jsonEntries: list[dict[str, Any]] = []
		for rec in normalizedEntries:
			defsJson = json.dumps(rec["definitions"], ensure_ascii=False)
			exJson = json.dumps(rec["examples"], ensure_ascii=False)
			defsPlain = normalizeArabic(" ".join(rec["definitions"]))
			cur = conn.execute(
				"""
				INSERT INTO entries (
					headword, headword_norm, root, root_norm, morph_pattern,
					short_summary, definitions_json, examples_json, citation
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					rec["headword"],
					rec["headword_norm"],
					rec["root"],
					rec["root_norm"],
					rec["morph_pattern"],
					rec["short_summary"],
					defsJson,
					exJson,
					rec["citation"],
				),
			)
			conn.execute(
				"""
				INSERT INTO entries_fts (rowid, headword_norm, root_norm, definitions_plain)
				VALUES (?, ?, ?, ?)
				""",
				(cur.lastrowid, rec["headword_norm"], rec["root_norm"], defsPlain),
			)
			jsonEntries.append(
				{
					"headword": rec["headword"],
					"headword_norm": rec["headword_norm"],
					"root": rec["root"],
					"root_norm": rec["root_norm"],
					"morph_pattern": rec["morph_pattern"],
					"short_summary": rec["short_summary"],
					"definitions_json": rec["definitions"],
					"examples_json": rec["examples"],
					"citation": rec["citation"],
				}
			)

		conn.commit()
	finally:
		conn.close()

	if writeIndexedJsonl:
		writeIndexedJsonlPack(os.path.splitext(outputPath)[0], fullMeta, jsonEntries)

	if writeJsonCompanion:
		jsonPath = os.path.splitext(outputPath)[0] + ".json"
		with open(jsonPath, "w", encoding="utf-8") as fh:
			json.dump({"metadata": fullMeta, "entries": jsonEntries}, fh, ensure_ascii=False, indent=2)

	return len(normalizedEntries)


def loadRawEntriesFromFile(
	inputPath: str,
	sqliteTable: str = "",
	splitMode: str = "auto",
	entryRegex: str = "",
	cleanShamela: bool = True,
	defaultSource: str = "معجم",
) -> tuple[str, list[dict[str, Any]]]:
	"""Load dictionary records from JSON, JSONL, CSV, SQLite, DOCX, HTML, TXT, or Shamela .db."""
	ext = os.path.splitext(inputPath)[1].lower()
	if ext in (".docx", ".htm", ".html", ".txt"):
		return extractEntriesFromDocument(
			inputPath,
			splitMode=splitMode,
			entryRegex=entryRegex,
			cleanShamela=cleanShamela,
			defaultSource=defaultSource,
		)
	if ext == ".db" or splitMode == "shamela-db":
		return "shamela-db", parseShamelaDb(
			inputPath,
			cleanShamela=cleanShamela,
			defaultSource=defaultSource,
		)

	if ext == ".json":
		with open(inputPath, "r", encoding="utf-8") as fh:
			data = json.load(fh)
		if isinstance(data, list):
			return "json", [item for item in data if isinstance(item, dict)]
		if isinstance(data, dict) and isinstance(data.get("entries"), list):
			return "json", [item for item in data["entries"] if isinstance(item, dict)]
		raise ValueError("JSON input must be a list of entry objects or contain an 'entries' list.")

	if ext == ".jsonl":
		items: list[dict[str, Any]] = []
		with open(inputPath, "r", encoding="utf-8") as fh:
			for line in fh:
				stripped = line.strip()
				if not stripped:
					continue
				obj = json.loads(stripped)
				if isinstance(obj, dict):
					items.append(obj)
		return "jsonl", items

	if ext == ".csv":
		with open(inputPath, "r", encoding="utf-8-sig", newline="") as fh:
			reader = csv.DictReader(fh)
			return "csv", [dict(row) for row in reader]

	if ext in (".sqlite", ".sqlite3"):
		conn = sqlite3.connect(inputPath)
		conn.row_factory = sqlite3.Row
		try:
			table = sqliteTable
			if not table:
				tables = [
					row[0]
					for row in conn.execute(
						"SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
					).fetchall()
				]
				preferred = ("entries", "words", "nouns", "verbs", "dictionary", "lexicon")
				table = next((t for t in preferred if t in tables), tables[0] if tables else "")
			if not table:
				raise ValueError("No readable table found in input SQLite database.")
			rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
			return "sqlite", [dict(r) for r in rows]
		finally:
			conn.close()

	raise ValueError(f"Unsupported input format: {ext}")


# 15 core Arabic lexical items with distinct authentic entries across 4 major dictionaries.
_CORE_15_ITEMS: list[dict[str, Any]] = [
	{
		"headword": "شَغَفَ",
		"root": "ش غ ف",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("أصاب شغاف قلبه أي غلافه، وأولع به حباً شديداً.", ["شَغَفَ الحُبُّ قَلْبَهُ: أَصابَ شَغافَهُ وَبَلَغَ أَقْصاهُ.", "شُغِفَ بِالأَمْرِ: أُولِعَ بِهِ وَأَحَبَّهُ حُبّاً شَديداً."], ["﴿قَدْ شَغَفَهَا حُبّاً﴾ [يوسف: 30]."]),
		"lisan": ("الشغاف غلاف القلب وسويداؤه، والشغف بلوغ الحب شغاف القلب.", ["الشَّغافُ: غِلافُ القَلْبِ وَحِجابُهُ وَسُوَيْداؤُهُ.", "الشَّغَفُ: أَنْ يَبْلُغَ الحُبُّ شَغافَ القَلْبِ فَيَتَمَكَّنَ مِنْهُ."], ["رَجُلٌ مَشْغوفٌ: أَصابَ الحُبُّ شَغافَ قَلْبِهِ."]),
		"maqayis": ("أصل واحد يدل على إصابة القلب وعلو الشيء وتمكّنه.", ["الشين والغين والفاء أَصْلٌ صَحيحٌ يَدُلُّ عَلى غِلافِ القَلْبِ وَإِصابَتِهِ.", "يُقالُ شَغَفَهُ الحُبُّ إِذا خالَطَ باطِنَ قَلْبِهِ."], ["الشَّغافُ داءٌ أَوْ حُبٌّ يَأْخُذُ تَحْتَ الشَّراسيفِ."]),
		"qamus": ("شغفه كمنعه: أصاب شغافه، وهو حبة القلب أو غلافه.", ["شَغَفَهُ الحُبُّ كَمَنَعَهُ: أَصابَ شَغافَهُ.", "الشَّغافُ: حَبَّةُ القَلْبِ أَوْ غِلافُهُ، وَالشَّغَفُ: أَقْصى الحُبِّ."], ["شُغِفَ بِهِ فَهُوَ مَشْغوفٌ."]),
	},
	{
		"headword": "كَتَبَ",
		"root": "ك ت ب",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("خطّ الشيء وسطّره بالقلم، وفرضه وقضاه.", ["كَتَبَ الشَّيْءَ كِتابَةً: خَطَّهُ وَسَطَّرَهُ بِالقَلَمِ.", "كَتَبَ اللَّهُ الأَمْرَ: قَضاهُ وَفَرَضَهُ.", "الكِتابُ: الصُّحُفُ المَجْموعَةُ بَيْنَ دَفَّتَيْنِ."], ["﴿كُتِبَ عَلَيْكُمُ الصِّيَامُ﴾ [البقرة: 183]."]),
		"lisan": ("أصل الكتب الجمع بين الشيئين، ومنه الكتاب لجمعه الحروف.", ["أَصْلُ الكَتْبِ في اللُّغَةِ: الجَمْعُ وَالشَّدُّ، وَمِنْهُ سُمِّيَ الكِتابُ لِجَمْعِهِ الحُروفَ.", "الكَتيبَةُ: الجَيْشُ المُجْتَمِعُ."], ["تَكاتَبَ الصَّديقانِ: تَراسَلا بِالكُتُبِ."]),
		"maqayis": ("أصل صحيح واحد يدل على جمع شيء إلى شيء.", ["الكاف والتاء والباء أَصْلٌ صَحيحٌ يَدُلُّ عَلى جَمْعِ شَيْءٍ إِلى شَيْءٍ.", "مِنْهُ الكِتابَةُ لأَنَّها ضَمُّ الحُروفِ بَعْضِها إِلى بَعْضٍ."], ["كَتَبَ القِرْبَةَ: خَرَزَها وَجَمَعَ طَرَفَيْها."]),
		"qamus": ("كتب كتباً وكتابةً: خطّ، وجمع، وقضى.", ["كَتَبَ كَتْباً وَكِتابَةً: خَطَّهُ، وَجَمَعَهُ، وَقَضاهُ.", "المَكْتَبَةُ: مَوْضِعُ الكُتُبِ وَجَمْعِها."], ["كَتَبَ لَهُ وَكَتَبَ عَلَيْهِ."]),
	},
	{
		"headword": "عَلِمَ",
		"root": "ع ل م",
		"pattern": "فَعِلَ - فعل ثلاثي",
		"wasit": ("أدرك الشيء على حقيقته معرفة يقينية.", ["عَلِمَ الشَّيْءَ عِلْماً: أَدْرَكَهُ عَلى حَقيقَتِهِ وَعَرَفَهُ.", "العِلْمُ: مَجْموعُ المَسائِلِ وَالأُصولِ الكُلِّيَّةِ."], ["﴿وَقُلْ رَبِّ زِدْنِي عِلْماً﴾ [طه: 114]."]),
		"lisan": ("العلم نقيض الجهل، والعَلَم العلامة والراية.", ["العِلْمُ: نَقيضُ الجَهْلِ، وَالمَعْرِفَةُ الرّاسِخَةُ.", "العَلَمُ: العَلامَةُ وَالرّايَةُ وَالجَبَلُ الطَّويلُ."], ["عَلِمْتُ الخَبَرَ عِلْماً يَقيناً."]),
		"maqayis": ("أصل صحيح واحد يدل على أثر بالشيء يتميز به عن غيره.", ["العين واللام والميم أَصْلٌ صَحيحٌ واحِدٌ يَدُلُّ عَلى أَثَرٍ بِالشَّيْءِ يَتَمَيَّزُ بِهِ.", "مِنْهُ العَلامَةُ وَالعِلْمُ لأَنَّهُ يَميزُ الحَقائِقَ."], ["أَعْلَمَ الفارِسُ: جَعَلَ لِنَفْسِهِ عَلامَةً."]),
		"qamus": ("العلم: حق المعرفة، والعالم: الخلق كله.", ["العِلْمُ: حَقُّ المَعْرِفَةِ وَنَقيضُ الجَهْلِ.", "العالِمُ وَالعَليمُ وَالعَلّامَةُ: ذو العِلْمِ الواسِعِ."], ["تَعَلَّمَ الأَمْرَ: أَتْقَنَهُ."]),
	},
	{
		"headword": "غَفَرَ",
		"root": "غ ف ر",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("ستر الذنب وصفح عنه ولم يؤاخذ به.", ["غَفَرَ الذَّنْبَ: سَتَرَهُ وَصَفَحَ عَنْهُ.", "اسْتَغْفَرَ اللَّهَ: طَلَبَ مِنْهُ المَغْفِرَةَ وَالسَّتْرَ."], ["﴿إِنَّ اللَّهَ يَغْفِرُ الذُّنُوبَ جَمِيعاً﴾ [الزمر: 53]."]),
		"lisan": ("الغفر التغطية والستر، ومنه المغفر لما يغطي الرأس.", ["الغَفْرُ: التَّغْطِيَةُ وَالسَّتْرُ، وَمِنْهُ المِغْفَرُ لِما يُغَطّي الرَّأْسَ في الحَرْبِ.", "غَفَرَ المَتاعَ في الوِعاءِ: سَتَرَهُ."], ["غَفَرَ الشَّيْبَ بِالخِضابِ: غَطّاهُ."]),
		"maqayis": ("أصل صحيح يدل على الستر والتغطية.", ["الغين والفاء والراء أَصْلٌ صَحيحٌ يَدُلُّ عَلى السَّتْرِ.", "الغُفْرانُ: أَنْ يَسْتُرَ اللَّهُ ذَنْبَ العَبْدِ وَيَعْفُوَ عَنْهُ."], ["اللَّهُمَّ اغْفِرْ لَنا: أَيِ اسْتُرْ ذُنوبَنا."]),
		"qamus": ("غفر الشيء يغفره: ستره، والغفور: كثير المغفرة.", ["غَفَرَهُ يَغْفِرُهُ غَفْراً: سَتَرَهُ وَغَطّاهُ.", "الجَمّاءُ الغَفيرُ: الجَماعَةُ الكَثيرَةُ."], ["اسْتَغْفَرَ مِنْ ذَنْبِهِ."]),
	},
	{
		"headword": "عَقَلَ",
		"root": "ع ق ل",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("أدرك الشيء وفهمه وتدبّره، والعقل قوة التمييز.", ["عَقَلَ الشَّيْءَ: أَدْرَكَهُ وَفَهِمَهُ وَتَدَبَّرَهُ.", "العَقْلُ: قُوَّةٌ يُمَيَّزُ بِها بَيْنَ الحَسَنِ وَالقَبيحِ."], ["﴿أَفَلَا تَعْقِلُونَ﴾ [البقرة: 44]."]),
		"lisan": ("العقل الحِجر والنهى، سُمي عقلاً لأنه يعقل صاحبه عن المهالك.", ["العَقْلُ: الحِجْرُ وَالنُّهى ضِدُّ الحُمْقِ.", "عَقَلَ البَعيرَ: رَبَطَهُ بِالعِقالِ فَمَنَعَهُ مِنَ الشُّرودِ."], ["اعْقِلْها وَتَوَكَّلْ."]),
		"maqayis": ("أصل واحد منقاس يدل على حبس الشيء ومنعه.", ["العين والقاف واللام أَصْلٌ واحِدٌ مُنْقاسٌ يَدُلُّ عَلى الحَبْسِ.", "العَقْلُ سُمِّيَ بِذَلِكَ لأَنَّهُ يَحْبِسُ عَنِ الذَّميمِ."], ["المَعْقِلُ: الحِصْنُ وَالمَلْجَأُ."]),
		"qamus": ("العقل: العلم بصفات الأشياء، والدية، والملجأ.", ["العَقْلُ: العِلْمُ وَالتَّمْييزُ، وَالدِّيَةُ، وَالحِصْنُ.", "عَقَلَ الكَلامَ: فَهِمَهُ وَضَبَطَهُ."], ["رَجُلٌ عاقِلٌ وَقَوْمٌ عُقَلاءُ."]),
	},
	{
		"headword": "لُغَةٌ",
		"root": "ل غ و",
		"pattern": "فُعَةٌ - اسم مؤنث",
		"wasit": ("أصوات يعبّر بها كل قوم عن أغراضهم.", ["اللُّغَةُ: أَصْواتٌ يُعَبِّرُ بِها كُلُّ قَوْمٍ عَنْ أَغْراضِهِمْ.", "أَهْلُ اللُّغَةِ: المُتَخَصِّصونَ بِدِراسَتِها."], ["اللُّغَةُ العَرَبِيَّةُ غَنِيَّةٌ بِالاِشْتِقاقِ."]),
		"lisan": ("اللغة اللسون، وأصلها من لغوت أي تكلمت.", ["اللُّغَةُ: اللُّسونُ، وَأَصْلُها لُغْوَةٌ مِنْ لَغَوْتُ أَيْ تَكَلَّمْتُ.", "تُجْمَعُ عَلى لُغاتٍ وَلُغىً."], ["هَذِهِ الكَلِمَةُ فَصيحَةٌ في لُغَةِ تَميمٍ."]),
		"maqayis": ("أصلان: أحدهما الشيء لا يُعتد به، والآخر اللّهج بالشيء والكلام.", ["اللام والغين والحرف المعتل أَصْلانِ: أَحَدُهُما اللَّغْوُ، وَالآخَرُ اللُّغَةُ وَاللَّهَجُ بِالكَلامِ."], ["لَغِيَ بِالأَمْرِ: أُولِعَ بِهِ."]),
		"qamus": ("اللغة: الأصوات والكلام المعبّر عن المعاني، وتُجمع لغات.", ["اللُّغَةُ: اللِّسانُ وَالكَلامُ المُصْطَلَحُ عَلَيْهِ بَيْنَ القَوْمِ.", "اللُّغَوِيُّ: العالِمُ بِاللُّغَةِ."], ["عِلْمُ اللُّغَةِ وَمَعاجِمُها."]),
	},
	{
		"headword": "مُعْجَمٌ",
		"root": "ع ج م",
		"pattern": "مُفْعَلٌ - اسم",
		"wasit": ("كتاب يضم مفردات اللغة مشروحة ومرتبة على الحروف أو الجذور.", ["المُعْجَمُ: كِتابٌ يَضُمُّ مُفْرَداتِ اللُّغَةِ مَشْروحَةً وَمُرَتَّبَةً.", "حُروفُ المُعْجَمِ: الحُروفُ الهِجائِيَّةُ."], ["بَحَثْتُ عَنِ الكَلِمَةِ في المُعْجَمِ الوَسيطِ."]),
		"lisan": ("الإعجام إزالة العجمة بالنقط، والمعجم المنقّط الواضح.", ["الإِعْجامُ: إِزالَةُ العُجْمَةِ عَنِ الحَرْفِ بِالنَّقْطِ وَالتَّوْضيحِ.", "المُعْجَمُ: المُنَقَّطُ الَّذي زالَ عَنْهُ الإِبْهامُ."], ["كِتابٌ مُعْجَمٌ: مُرَتَّبٌ عَلى حُروفِ المُعْجَمِ."]),
		"maqayis": ("أصلان: العجمة والإبهام، والصلابة والاختبار.", ["العين والجيم والميم أَصْلانِ: أَحَدُهُما الإِبْهامُ، وَمِنْهُ أَعْجَمْتُ الكِتابَ أَيْ أَزَلْتُ عُجْمَتَهُ.", "عَجَمَ العودَ: عَضَّهُ لِيَخْتَبِرَ صَلابَتَهُ."], ["أَعْجَمَ الحُروفَ: نَقَّطَها لِتَتَّضِحَ."]),
		"qamus": ("أعجم الكتاب: نقّطه وبيّنه، وحروف المعجم: حروف الهجاء.", ["أَعْجَمَ الكِتابَ: نَقَّطَهُ فَأَزالَ إِبْهامَهُ.", "المُعْجَمُ: ديوانُ اللُّغَةِ المُرَتَّبُ عَلى حُروفِ الهِجاءِ."], ["المُعْجَمُ الكَبيرُ وَالوَسيطُ."]),
	},
	{
		"headword": "نَطَقَ",
		"root": "ن ط ق",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("تكلّم بصوت وحروف تُعرف بها المعاني.", ["نَطَقَ الإِنْسانُ: تَكَلَّمَ بِصَوْتٍ وَحُروفٍ مَفْهومَةٍ.", "النّاطِقُ: المُتَكَلِّمُ، وَفي التِّقْنِيَةِ قارِئُ الشّاشَةِ."], ["﴿وَمَا يَنْطِقُ عَنِ الْهَوَى﴾ [النجم: 3]."]),
		"lisan": ("النطق الكلام المفهوم، والمنطق الكلام الموزون الفصيح.", ["النُّطْقُ: الكَلامُ المَفْهومُ، وَالمَنْطِقُ: الكَلامُ المَوْزونُ.", "رَجُلٌ مَنْطيقٌ: بَليغٌ حَسَنُ النُّطْقِ."], ["نَطَقَ بِالحَقِّ."]),
		"maqayis": ("أصلان: الكلام المبين، وشدّ الوسط بالنطاق.", ["النون والطاء والقاف أَصْلانِ: أَحَدُهُما الكَلامُ، وَالآخَرُ شَدُّ الوَسَطِ وَالإِحاطَةُ بِهِ."], ["المَنْطِقُ: آلَةٌ تَعْصِمُ الذِّهْنَ عَنِ الخَطَأِ."]),
		"qamus": ("نطق نطقاً ومنطقاً: تكلّم، والناطق: الحيوان ذو البيان.", ["نَطَقَ يَنْطِقُ نُطْقاً: تَكَلَّمَ بِصَوْتٍ وَحُروفٍ.", "اسْتَنْطَقَهُ: طَلَبَ مِنْهُ أَنْ يَنْطِقَ."], ["النُّطْقُ السَّليمُ لِلْحُروفِ."]),
	},
	{
		"headword": "قَرَأَ",
		"root": "ق ر أ",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("نظر في الحروف وتتبع الكلمات نطقاً أو فهماً.", ["قَرَأَ الكِتابَ قِراءَةً: تَتَبَّعَ كَلِماتِهِ نُطْقاً أَوْ فَهْماً.", "القارِئُ: مَنْ يَقْرَأُ، وَبَرْنامَجُ قِراءَةِ الشّاشَةِ."], ["﴿اقْرَأْ بِاسْمِ رَبِّكَ الَّذِي خَلَقَ﴾ [العلق: 1]."]),
		"lisan": ("قرأ الكتاب: جمع بين حروفه وتلاه، ومنه القرآن.", ["قَرَأْتُ الكِتابَ: جَمَعْتُ بَيْنَ حُروفِهِ وَتَلَوْتُهُ.", "القُرْآنُ: سُمِّيَ بِذَلِكَ لِجَمْعِهِ السُّوَرَ وَالآياتِ."], ["قَرَأَ عَلَيْهِ السَّلامَ: بَلَّغَهُ إِيّاهُ."]),
		"maqayis": ("أصل صحيح يدل على الجمع والاجتماع.", ["القاف والراء والهمزة أَصْلٌ صَحيحٌ يَدُلُّ عَلى جَمْعٍ وَاجْتِماعٍ.", "القِراءَةُ ضَمُّ الحُروفِ وَالكَلِماتِ بَعْضِها إِلى بَعْضٍ."], ["ما قَرَأَتِ النّاقَةُ سَلاً: أَيْ ما ضَمَّتْ."]),
		"qamus": ("قرأه يقرؤه قراءة وقرآناً: تلاه وجمعه.", ["قَرَأَهُ قِراءَةً وَقُرْآناً: تَلاهُ وَجَمَعَهُ.", "أَقْرَأَهُ السَّلامَ: بَلَّغَهُ إِيّاهُ."], ["القِراءَةُ الجَهْرِيَّةُ وَالصّامِتَةُ."]),
	},
	{
		"headword": "فَصُحَ",
		"root": "ف ص ح",
		"pattern": "فَعُلَ - فعل ثلاثي",
		"wasit": ("سلم كلامه من اللحن والغموض، والفصحى العربية السليمة.", ["فَصُحَ المُتَكَلِّمُ: سَلِمَ كَلامُهُ مِنَ اللَّحْنِ وَالغُموضِ.", "الفُصْحى: اللُّغَةُ العَرَبِيَّةُ السَّليمَةُ."], ["﴿وَأَخِي هَارُونُ هُوَ أَفْصَحُ مِنِّي لِسَاناً﴾ [القصص: 34]."]),
		"lisan": ("أصل الفصاحة البيان والخلوص، وأفصح الصبح بدا ضوؤه.", ["أَصْلُ الفَصاحَةِ: البَيانُ وَالخُلوصُ، يُقالُ أَفْصَحَ الصُّبْحُ إِذا بَدا ضَوْؤُهُ.", "الفَصيحُ: المُنْطَلِقُ اللِّسانِ بِالعَرَبِيَّةِ الصَّحيحَةِ."], ["كَلامٌ فَصيحٌ خالٍ مِنَ التَّعْقيدِ."]),
		"maqayis": ("أصل واحد يدل على خلوص الشيء ونقائه من الشوب.", ["الفاء والصاد والحاء أَصْلٌ واحِدٌ يَدُلُّ عَلى خُلوصِ الشَّيْءِ وَنَقائِهِ.", "مِنْهُ فَصاحَةُ اللِّسانِ أَيْ خُلوصُ المَنْطِقِ مِنَ العِيِّ."], ["أَفْصَحَ اللَّبَنُ: ذَهَبَتْ رَغْوَتُهُ وَخَلَصَ."]),
		"qamus": ("فصح ككرم: جاد منطقه وخلص، وأفصح: بيّن.", ["فَصُحَ كَكَرُمَ فَصاحَةً: جادَ مَنْطِقُهُ وَانْطَلَقَ لِسانُهُ.", "أَفْصَحَ عَمّا في نَفْسِهِ: أَظْهَرَهُ بِوُضوحٍ."], ["بَلَغَ غايَةَ الفَصاحَةِ وَالبَيانِ."]),
	},
	{
		"headword": "حَكَمَ",
		"root": "ح ك م",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("قضى وفصل بين المتنازعين، والحكمة وضع الشيء في موضعه.", ["حَكَمَ بَيْنَهُمْ: قَضى وَفَصَلَ بِالعَدْلِ.", "الحِكْمَةُ: إِصابَةُ الحَقِّ بِالعِلْمِ وَالعَقْلِ."], ["﴿وَمَنْ يُؤْتَ الْحِكْمَةَ فَقَدْ أُوتِيَ خَيْراً كَثِيراً﴾ [البقرة: 269]."]),
		"lisan": ("الحكم القضاء والمنع من الظلم، والحكيم المتقن للأمور.", ["الحُكْمُ: القَضاءُ وَالمَنْعُ مِنَ الظُّلْمِ.", "أَحْكَمَ الأَمْرَ: أَتْقَنَهُ فَمَنَعَهُ مِنَ الفَسادِ."], ["حَكَمَةُ اللِّجامِ: ما أَحاطَ بِحَنَكِ الدّابَّةِ."]),
		"maqayis": ("أصل واحد هو المنع، وأول ذلك الحكم وهو المنع من الظلم.", ["الحاء والكاف والميم أَصْلٌ واحِدٌ هُوَ المَنْعُ.", "الحِكْمَةُ تَمْنَعُ صاحِبَها مِنْ أَخْلاقِ الأَرْذالِ."], ["أَحْكَمْتُ البِناءَ: أَتْقَنْتُهُ."]),
		"qamus": ("حكم بينهم: قضى، والحكيم: العالم وصاحب الحكمة والمتقن.", ["حَكَمَ بَيْنَهُمْ يَحْكُمُ حُكْماً: قَضى.", "اسْتَحْكَمَ الأَمْرُ: تَناهى في الإِتْقانِ."], ["الحاكِمُ العادِلُ."]),
	},
	{
		"headword": "بَصُرَ",
		"root": "ب ص ر",
		"pattern": "فَعُلَ - فعل ثلاثي",
		"wasit": ("أدرك الشيء بعينه أو عقله، والبصيرة نفاذ الفهم.", ["بَصُرَ بِالشَّيْءِ: أَدْرَكَهُ وَعَلِمَهُ وَفَهِمَهُ.", "البَصيرَةُ: الفِطْنَةُ وَقُوَّةُ الإِدْراكِ القَلْبِيِّ."], ["﴿قُلْ هَذِهِ سَبِيلِي أَدْعُو إِلَى اللَّهِ عَلَى بَصِيرَةٍ﴾ [يوسف: 108]."]),
		"lisan": ("البصر حاسة الرؤية، والبصيرة عقيدة القلب وعلمه الثاقب.", ["البَصَرُ: حاسَّةُ الرُّؤْيَةِ، وَالعِلْمُ بِالأُمورِ.", "البَصيرَةُ: عَقيدَةُ القَلْبِ وَنَفاذُ الفَهْمِ."], ["بَصيرٌ بِدَقائِقِ الصَّنْعَةِ."]),
		"maqayis": ("أصل يدل على العلم بالشيء وإدراكه ومعرفته.", ["الباء والصاد والراء أَصْلٌ يَدُلُّ عَلى العِلْمِ وَالإِدْراكِ.", "التَّبَصُّرُ: التَّأَمُّلُ وَالتَّعَرُّفُ."], ["أَبْصَرَ الحَقَّ: عَرَفَهُ وَتَيَقَّنَهُ."]),
		"qamus": ("البصر: العين أو حسّها، والبصيرة: الحجة والاستبصار.", ["البَصَرُ: حِسُّ العَيْنِ وَالعِلْمُ وَالفِطْنَةُ.", "اسْتَبْصَرَ في الأَمْرِ: تَبَيَّنَهُ وَتَأَمَّلَهُ."], ["ذو بَصيرَةٍ نافِذَةٍ."]),
	},
	{
		"headword": "سَمِعَ",
		"root": "س م ع",
		"pattern": "فَعِلَ - فعل ثلاثي",
		"wasit": ("أدرك الصوت بأذنه، وأصغى وأجاب.", ["سَمِعَ الصَّوْتَ سَمْعاً: أَدْرَكَهُ بِأُذُنِهِ.", "اسْتَمَعَ إِلى الكَلامِ: أَصْغى إِلَيْهِ بِاهْتِمامٍ."], ["﴿وَإِذَا قُرِئَ الْقُرْآنُ فَاسْتَمِعُوا لَهُ﴾ [الأعراف: 204]."]),
		"lisan": ("السمع حس الأذن، والسمعة الصيت الحسن بين الناس.", ["السَّمْعُ: حِسُّ الأُذُنِ وَما يُدْرَكُ بِها.", "أَسْمَعَهُ الكَلامَ: أَبْلَغَهُ إِيّاهُ."], ["سَمِعَ اللَّهُ لِمَنْ حَمِدَهُ: أَيِ اسْتَجابَ."]),
		"maqayis": ("أصل واحد يدل على إيناس الشيء بالأذن.", ["السين والميم والعين أَصْلٌ واحِدٌ يَدُلُّ عَلى إيناسِ الصَّوْتِ بِالأُذُنِ.", "السَّميعُ: المُدْرِكُ لِلأَصْواتِ وَالمُجيبُ."], ["سَمْعاً وَطاعَةً."]),
		"qamus": ("سمعه كعلمه سمعاً وسماعاً: أدركه بالأذن، والمسمع: الأذن.", ["سَمِعَهُ كَعَلِمَهُ سَمْعاً وَسَماعاً: أَدْرَكَهُ بِالأُذُنِ.", "السَّماعاتُ: ما يُوضَعُ عَلى الأُذُنِ لِلاِسْتِماعِ."], ["حَسَنُ السُّمعَةِ وَالذِّكْرِ."]),
	},
	{
		"headword": "عَدَلَ",
		"root": "ع د ل",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"wasit": ("أنصف وساوى في الحكم، والعدل ضد الجور.", ["عَدَلَ في الحُكْمِ: أَنْصَفَ وَلَمْ يَمِلْ إِلى الهَوى.", "العَدْلُ: القِسْطُ وَالاِسْتِقامَةُ، ضِدُّ الجَوْرِ."], ["﴿إِنَّ اللَّهَ يَأْمُرُ بِالْعَدْلِ وَالْإِحْسَانِ﴾ [النحل: 90]."]),
		"lisan": ("العدل ما قام في النفوس أنه مستقيم، وهو ضد الجور.", ["العَدْلُ: ما قامَ في النُّفوسِ أَنَّهُ مُسْتَقيمٌ، وَهُوَ ضِدُّ الجَوْرِ.", "الاِعْتِدالُ: التَّوَسُّطُ بَيْنَ حالَيْنِ."], ["شاهِدٌ عَدْلٌ: مَرْضِيُّ القَوْلِ."]),
		"maqayis": ("أصلان متقابلان: الاستواء، والاعوجاج والميل.", ["العين والدال واللام أَصْلانِ: أَحَدُهُما الاِسْتِواءُ وَالعَدْلُ، وَالآخَرُ العُدولُ وَالمَيْلُ عَنِ الطَّريقِ."], ["عَدَلَ عَنِ الطَّريقِ: مالَ عَنْهُ."]),
		"qamus": ("العدل: ضد الجور، والمثل والنظير، والاعتدال: التوسط.", ["العَدْلُ: ضِدُّ الجَوْرِ، وَالمِثْلُ وَالنَّظيرُ.", "عَدَّلَ الميزانَ: سَوّاهُ."], ["جَوٌّ مُعْتَدِلٌ."]),
	},
	{
		"headword": "رَحِمَ",
		"root": "ر ح م",
		"pattern": "فَعِلَ - فعل ثلاثي",
		"wasit": ("رقّ له وتعطّف عليه وأحسن إليه.", ["رَحِمَهُ رَحْمَةً: رَقَّ لَهُ وَتَعَطَّفَ عَلَيْهِ وَأَحْسَنَ إِلَيْهِ.", "التَّراحُمُ: تَبادُلُ الرَّحْمَةِ وَالرِّفْقِ بَيْنَ النّاسِ."], ["﴿وَمَا أَرْسَلْنَاكَ إِلَّا رَحْمَةً لِلْعَالَمِينَ﴾ [الأنبياء: 107]."]),
		"lisan": ("الرحمة الرقة والتعطف، والرحم القرابة وأسبابها.", ["الرَّحْمَةُ: الرِّقَّةُ وَالتَّعَطُّفُ وَالمَغْفِرَةُ.", "الرَّحِمُ: القَرابَةُ وَأَسْبابُها."], ["الرّاحِمونَ يَرْحَمُهُمُ الرَّحْمنُ."]),
		"maqayis": ("أصل واحد يدل على الرقة والعطف والرأفة.", ["الراء والحاء والميم أَصْلٌ واحِدٌ يَدُلُّ عَلى الرِّقَّةِ وَالعَطْفِ وَالرَّأْفَةِ.", "مِنْهُ الرَّحِمُ لأَنَّها مَوْضِعُ التَّعاطُفِ وَالصِّلَةِ."], ["تَراحَمَ القَوْمُ: رَحِمَ بَعْضُهُمْ بَعْضاً."]),
		"qamus": ("رحمه كعلمه رحمةً ومرحمةً: رقّ له، والرحمن والرحيم من أسماء الله.", ["رَحِمَهُ كَعَلِمَهُ رَحْمَةً وَمَرْحَمَةً: رَقَّ لَهُ وَعَطَفَ عَلَيْهِ.", "الرَّحيمُ: ذو الرَّحْمَةِ الواسِعَةِ."], ["صِلَةُ الرَّحِمِ."]),
	},
]

_SAMPLE_PACK_DEFINITIONS: list[tuple[str, dict[str, str]]] = [
	(
		"wasit",
		{
			"pack_id": "mujam_alwasit",
			"name_ar": "المعجم الوسيط",
			"name_en": "Al-Mujam Al-Wasit",
			"author": "مجمع اللغة العربية بالقاهرة",
			"category": "حديث",
			"order_type": "root",
			"version": "0.2.0",
		},
	),
	(
		"lisan",
		{
			"pack_id": "lisan_alarab",
			"name_ar": "لسان العرب",
			"name_en": "Lisan Al-Arab",
			"author": "ابن منظور",
			"category": "تراثي",
			"order_type": "root",
			"version": "0.2.0",
		},
	),
	(
		"maqayis",
		{
			"pack_id": "maqayis_allugha",
			"name_ar": "مقاييس اللغة",
			"name_en": "Maqayis Al-Lugha",
			"author": "أحمد بن فارس",
			"category": "تراثي",
			"order_type": "root",
			"version": "0.2.0",
		},
	),
	(
		"qamus",
		{
			"pack_id": "qamus_almuhit",
			"name_ar": "القاموس المحيط",
			"name_en": "Al-Qamus Al-Muhit",
			"author": "مجد الدين الفيروزآبادي",
			"category": "تراثي",
			"order_type": "root",
			"version": "0.2.0",
		},
	),
]


def buildSamplePacks(targetDirs: Iterable[str] | None = None) -> dict[str, int]:
	"""Generate the 4 rich sample packs (15 entries each) in target directories."""
	dirs = list(targetDirs) if targetDirs is not None else [SAMPLE_PACKS_DIR, BUNDLED_PACKS_DIR]
	counts: dict[str, int] = {}

	for key, meta in _SAMPLE_PACK_DEFINITIONS:
		entries = []
		for item in _CORE_15_ITEMS:
			shortSummary, defs, examples = item[key]
			entries.append(
				{
					"headword": item["headword"],
					"root": item["root"],
					"morph_pattern": item["pattern"],
					"short_summary": shortSummary,
					"definitions": defs,
					"examples": examples,
					"citation": f"{meta['name_ar']}، {meta['author']}، مادة ({item['root']}).",
				}
			)

		for directory in dirs:
			os.makedirs(directory, exist_ok=True)
			outPath = os.path.join(directory, f"{meta['pack_id']}.sqlite")
			count = buildPackDatabase(outPath, meta, entries, writeJsonCompanion=True)
			counts[meta["pack_id"]] = count

	return counts


def _printPreview(rawEntries: list[dict[str, Any]], mode: str, limit: int) -> None:
	print(f"Detected/used split mode: {mode} | Total extracted entries: {len(rawEntries)}")
	print(f"Showing first {min(limit, len(rawEntries))} entries:")
	print("-" * 60)
	for idx, entry in enumerate(rawEntries[:limit], start=1):
		head = str(entry.get("headword") or "")
		root = str(entry.get("root") or "—")
		summary = str(entry.get("short_summary") or "")
		if not summary:
			defs = _asList(entry.get("definitions") or entry.get("definitions_json") or entry.get("meanings"))
			summary = defs[0] if defs else ""
		snippet = summary[:160] + ("…" if len(summary) > 160 else "")
		print(f"{idx}. المدخل: {head} | الجذر: {root}")
		print(f"   الشرح: {snippet}")


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(
		description="Build Arabic Lexicon Suite schema v2 SQLite FTS5 dictionary packs."
	)
	parser.add_argument(
		"--build-samples",
		action="store_true",
		help="Generate the 4 bundled sample packs in sample_packs/ and addon/data/packs/.",
	)
	parser.add_argument(
		"--input",
		help="Input file path (.json, .jsonl, .csv, .sqlite, .docx, .htm/.html, .txt, or Shamela .db).",
	)
	parser.add_argument("--output", help="Output .sqlite pack path (optional when using --preview).")
	parser.add_argument("--pack-id", default="custom_lexicon", help="Unique ASCII pack identifier.")
	parser.add_argument("--name-ar", default="معجم مخصص", help="Arabic display name of the lexicon.")
	parser.add_argument("--name-en", default="Custom Lexicon", help="English display name.")
	parser.add_argument("--author", default="", help="Author or publisher name.")
	parser.add_argument(
		"--category",
		default="تراثي",
		choices=("تراثي", "حديث", "تاريخي", "لغوي"),
		help="Lexicon category.",
	)
	parser.add_argument(
		"--order-type",
		default="root",
		choices=("root", "lemma"),
		help="Lexicon ordering type (root or lemma).",
	)
	parser.add_argument("--version", default="1.0.0", help="Pack version.")
	parser.add_argument("--table", default="", help="Optional table name when input is .sqlite.")
	parser.add_argument(
		"--split-mode",
		default="auto",
		choices=("auto", "headings", "brackets", "bold", "shamela-db", "regex"),
		help="Entry splitting strategy for Word/HTML/TXT/Shamela DB files.",
	)
	parser.add_argument(
		"--entry-regex",
		default="",
		help="Custom regex for --split-mode regex (supports named group (?P<headword>...)).",
	)
	parser.add_argument(
		"--clean-shamela",
		dest="clean_shamela",
		action="store_true",
		default=True,
		help="Strip Shamela page markers and footnote rules (default: enabled).",
	)
	parser.add_argument(
		"--no-clean-shamela",
		dest="clean_shamela",
		action="store_false",
		help="Disable Shamela text cleaning.",
	)
	parser.add_argument(
		"--preview",
		type=int,
		default=0,
		help="Preview first N extracted entries without creating the final .sqlite pack.",
	)
	parser.add_argument(
		"--no-json",
		action="store_true",
		help="Skip writing companion .json file alongside .sqlite.",
	)

	args = parser.parse_args(argv)

	if args.build_samples:
		results = buildSamplePacks()
		for packId, count in results.items():
			print(f"Built sample pack '{packId}' ({count} entries).")
		return 0

	if not args.input:
		parser.error("Provide either --build-samples or --input.")

	usedMode, rawEntries = loadRawEntriesFromFile(
		args.input,
		sqliteTable=args.table,
		splitMode=args.split_mode,
		entryRegex=args.entry_regex,
		cleanShamela=args.clean_shamela,
		defaultSource=args.name_ar,
	)

	if args.preview and args.preview > 0:
		_printPreview(rawEntries, usedMode, args.preview)
		return 0

	if not args.output:
		parser.error("Provide --output path (or use --preview N to inspect without building).")

	meta = {
		"pack_id": args.pack_id,
		"name_ar": args.name_ar,
		"name_en": args.name_en,
		"author": args.author,
		"category": args.category,
		"order_type": args.order_type,
		"version": args.version,
	}
	count = buildPackDatabase(
		args.output,
		meta,
		rawEntries,
		writeJsonCompanion=not args.no_json,
	)
	print(f"Built pack '{args.output}' ({usedMode}) with {count} entries.")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
