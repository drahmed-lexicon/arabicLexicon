# -*- coding: utf-8 -*-
"""Build the bundled sample SQLite FTS5 Arabic lexicon database."""

from __future__ import annotations

import json
import os
import sqlite3
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins", "arabicLexicon")
if PLUGIN_DIR not in sys.path:
	sys.path.insert(0, os.path.dirname(PLUGIN_DIR))

from arabicLexicon.normalizer import normalizeArabic, normalizeRoot  # noqa: E402

SAMPLE_ENTRIES: list[dict[str, object]] = [
	# 1. شغف
	{
		"source": "المعجم الوسيط",
		"headword": "شَغَفَ",
		"root": "ش غ ف",
		"pattern": "فَعَلَ - فعل ثلاثي متعدٍّ",
		"meanings": [
			"شَغَفَ الحُبُّ قَلْبَهُ: أَصابَ شَغافَهُ أَي غِلافَ قَلْبِهِ، وَبَلَغَ أَقْصاهُ.",
			"شُغِفَ بِالأَمْرِ: أُولِعَ بِهِ وَأَحَبَّهُ حُبّاً شَديداً.",
		],
		"examples": [
			"﴿قَدْ شَغَفَهَا حُبّاً﴾ [يوسف: 30].",
			"شُغِفَ الطّالِبُ بِالمُطالَعَةِ وَالبَحْثِ العِلْمِيِّ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (شغف).",
	},
	{
		"source": "لسان العرب",
		"headword": "شَغَفَ",
		"root": "ش غ ف",
		"pattern": "فَعَلَ / شَغَفٌ - مصدر واسم",
		"meanings": [
			"الشَّغافُ: غِلافُ القَلْبِ، وَسُوَيْداؤُهُ.",
			"الشَّغَفُ: أَنْ يَبْلُغَ الحُبُّ شَغافَ القَلْبِ فَيَتَمَكَّنَ مِنْهُ.",
		],
		"examples": [
			"رَجُلٌ مَشْغوفٌ: أَصابَ الحُبُّ شَغافَ قَلْبِهِ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الفاء، فصل الشين، مادة (شغف).",
	},
	# 2. كتب
	{
		"source": "المعجم الوسيط",
		"headword": "كَتَبَ",
		"root": "ك ت ب",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"meanings": [
			"كَتَبَ الشَّيْءَ كِتابَةً: خَطَّهُ وَسَطَّرَهُ بِالقَلَمِ أَوْ نَحْوِهِ.",
			"كَتَبَ اللَّهُ الأَمْرَ: قَضاهُ وَقَدَّرَهُ وَفَرَضَهُ.",
			"الكِتابُ: الصُّحُفُ المَجْموعَةُ بَيْنَ دَفَّتَيْنِ.",
		],
		"examples": [
			"﴿كُتِبَ عَلَيْكُمُ الصِّيَامُ﴾ [البقرة: 183].",
			"كَتَبَ الباحِثُ مَقالاً مُفَصَّلاً في المَعاجِمِ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (كتب).",
	},
	{
		"source": "لسان العرب",
		"headword": "كَتَبَ",
		"root": "ك ت ب",
		"pattern": "فَعَلَ / كِتَابَةٌ - مصدر",
		"meanings": [
			"أَصْلُ الكَتْبِ في اللُّغَةِ: الجَمْعُ بَيْنَ الشَّيْئَيْنِ، وَمِنْهُ سُمِّيَ الكِتابُ لِجَمْعِهِ الحُروفَ.",
			"الكاتِبُ: مَنْ يَحْتَرِفُ الكِتابَةَ أَوْ يُجيدُها.",
		],
		"examples": [
			"تَكاتَبَ الصَّديقانِ: تَراسَلا بِالكُتُبِ وَالرَّسائِلِ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الباء، فصل الكاف، مادة (كتب).",
	},
	# 3. علم
	{
		"source": "المعجم الوسيط",
		"headword": "عَلِمَ",
		"root": "ع ل م",
		"pattern": "فَعِلَ - فعل ثلاثي",
		"meanings": [
			"عَلِمَ الشَّيْءَ عِلْماً: أَدْرَكَهُ عَلى حَقيقَتِهِ وَعَرَفَهُ مَعْرِفَةً يَقينِيَّةً.",
			"العِلْمُ: إِدْراكُ الشَّيْءِ بِحَقيقَتِهِ، وَمَجْموعُ المَسائِلِ وَالأُصولِ الكُلِّيَّةِ.",
		],
		"examples": [
			"﴿وَقُلْ رَبِّ زِدْنِي عِلْماً﴾ [طه: 114].",
			"تَعَلَّمَ الصِّنَاعَةَ حَتّى أَتْقَنَها.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (علم).",
	},
	{
		"source": "لسان العرب",
		"headword": "عَلِمَ",
		"root": "ع ل م",
		"pattern": "فَعِلَ / عِلْمٌ - مصدر",
		"meanings": [
			"العِلْمُ: نَقيضُ الجَهْلِ، وَالمَعْرِفَةُ الرّاسِخَةُ بِالشَّيْءِ.",
			"العَلَمُ: الرّايَةُ أَوِ العَلامَةُ الَّتي يُهْتَدى بِها.",
		],
		"examples": [
			"عَلِمْتُ الخَبَرَ عِلْماً يَقيناً.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الميم، فصل العين، مادة (علم).",
	},
	# 4. غفر
	{
		"source": "المعجم الوسيط",
		"headword": "غَفَرَ",
		"root": "غ ف ر",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"meanings": [
			"غَفَرَ الذَّنْبَ: سَتَرَهُ وَصَفَحَ عَنْهُ وَلَمْ يُؤاخِذْ بِهِ.",
			"اسْتَغْفَرَ اللَّهَ: طَلَبَ مِنْهُ المَغْفِرَةَ وَالسَّتْرَ.",
		],
		"examples": [
			"﴿إِنَّ اللَّهَ يَغْفِرُ الذُّنُوبَ جَمِيعاً﴾ [الزمر: 53].",
			"اللَّهُ غَفورٌ رَحيمٌ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (غفر).",
	},
	{
		"source": "لسان العرب",
		"headword": "غَفَرَ",
		"root": "غ ف ر",
		"pattern": "فَعَلَ / مَغْفِرَةٌ - مصدر",
		"meanings": [
			"الغَفْرُ: التَّغْطِيَةُ وَالسَّتْرُ، وَمِنْهُ المِغْفَرُ لِما يُغَطّي الرَّأْسَ.",
			"غَفَرَ المَتاعَ في الوِعاءِ: أَدْخَلَهُ وَسَتَرَهُ.",
		],
		"examples": [
			"غَفَرَ الشَّيْبَ بِالخِضابِ: غَطّاهُ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الراء، فصل الغين، مادة (غفر).",
	},
	# 5. عقل
	{
		"source": "المعجم الوسيط",
		"headword": "عَقَلَ",
		"root": "ع ق ل",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"meanings": [
			"عَقَلَ الشَّيْءَ: أَدْرَكَهُ وَفَهِمَهُ بِعَقْلِهِ وَتَدَبَّرَهُ.",
			"العَقْلُ: قُوَّةٌ يُدْرَكُ بِها الحَسَنُ مِنَ القَبيحِ، وَيُمَيَّزُ بِها الصَّوابُ مِنَ الخَطَأِ.",
		],
		"examples": [
			"﴿أَفَلَا تَعْقِلُونَ﴾ [البقرة: 44].",
			"العاقِلُ مَنْ يَضْبِطُ انْفِعالاتِهِ عِنْدَ الشِّدَّةِ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (عقل).",
	},
	{
		"source": "لسان العرب",
		"headword": "عَقَلَ",
		"root": "ع ق ل",
		"pattern": "فَعَلَ / عَقْلٌ - مصدر",
		"meanings": [
			"العَقْلُ: الحِجْرُ وَالنُّهى، ضِدُّ الحُمْقِ، وَسُمِّيَ عَقْلاً لأَنَّهُ يَعْقِلُ صاحِبَهُ عَنِ التَّوَرُّطِ في المَهالِكِ.",
			"عَقَلَ البَعيرَ: رَبَطَهُ بِالعِقالِ.",
		],
		"examples": [
			"اعْقِلْها وَتَوَكَّلْ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف اللام، فصل العين، مادة (عقل).",
	},
	# 6. لغة
	{
		"source": "المعجم الوسيط",
		"headword": "لُغَةٌ",
		"root": "ل غ و",
		"pattern": "فُعَةٌ - اسم مؤنث",
		"meanings": [
			"اللُّغَةُ: أَصْواتٌ يُعَبِّرُ بِها كُلُّ قَوْمٍ عَنْ أَغْراضِهِمْ.",
			"أَهْلُ اللُّغَةِ: المُتَخَصِّصونَ بِدِراسَةِ أَلْفاظِها وَقَواعِدِها.",
		],
		"examples": [
			"اللُّغَةُ العَرَبِيَّةُ مِنْ أَغْنى اللُّغاتِ الحَيَّةِ بِالمُفْرَداتِ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (لغو).",
	},
	{
		"source": "لسان العرب",
		"headword": "لُغَةٌ",
		"root": "ل غ و",
		"pattern": "فُعَةٌ - اسم",
		"meanings": [
			"اللُّغَةُ: اللُّسونُ، وَأَصْلُها مِنْ لَغَوْتُ أَيْ تَكَلَّمْتُ.",
			"تُجْمَعُ اللُّغَةُ عَلى لُغاتٍ وَلُغىً.",
		],
		"examples": [
			"هَذِهِ الكَلِمَةُ فَصيحَةٌ في لُغَةِ تَميمٍ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الواو والياء، فصل اللام، مادة (لغا).",
	},
	# 7. معجم
	{
		"source": "المعجم الوسيط",
		"headword": "مُعْجَمٌ",
		"root": "ع ج م",
		"pattern": "مُفْعَلٌ - اسم مكان/مصدر ميمي",
		"meanings": [
			"المُعْجَمُ: كِتابٌ يَضُمُّ مُفْرَداتِ اللُّغَةِ مَشْروحَةً وَمُرَتَّبَةً عَلى حُروفِ الهِجاءِ أَوِ الجُذورِ.",
			"حُروفُ المُعْجَمِ: الحُروفُ الهِجائِيَّةُ المَنقوطَةُ.",
		],
		"examples": [
			"بَحَثْتُ عَنِ الكَلِمَةِ في المُعْجَمِ الوَسيطِ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (عجم).",
	},
	{
		"source": "لسان العرب",
		"headword": "مُعْجَمٌ",
		"root": "ع ج م",
		"pattern": "مُفْعَلٌ - اسم مفعول",
		"meanings": [
			"الإِعْجامُ: إِزالَةُ العُجْمَةِ عَنِ الحَرْفِ بِالنَّقْطِ وَالتَّوْضيحِ.",
			"المُعْجَمُ: المُنَقَّطُ الَّذي زالَ عَنْهُ الإِبْهامُ.",
		],
		"examples": [
			"كِتابٌ مُعْجَمٌ: مُرَتَّبٌ عَلى حُروفِ المُعْجَمِ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الميم، فصل العين، مادة (عجم).",
	},
	# 8. نطق
	{
		"source": "المعجم الوسيط",
		"headword": "نَطَقَ",
		"root": "ن ط ق",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"meanings": [
			"نَطَقَ الإِنْسانُ: تَكَلَّمَ بِصَوْتٍ وَحُروفٍ تُعْرَفُ بِها المَعاني.",
			"النّاطِقُ: قارِئُ الشّاشَةِ أَوِ الشَّخْصُ المُتَكَلِّمُ.",
		],
		"examples": [
			"﴿وَمَا يَنْطِقُ عَنِ الْهَوَى﴾ [النجم: 3].",
			"نَطَقَ القارِئُ النَّصَّ بِوُضوحٍ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (نطق).",
	},
	{
		"source": "لسان العرب",
		"headword": "نَطَقَ",
		"root": "ن ط ق",
		"pattern": "فَعَلَ / نُطْقٌ - مصدر",
		"meanings": [
			"النُّطْقُ: الكَلامُ المَفْهومُ، وَالمَنْطِقُ: الكَلامُ المَوْزونُ.",
			"انْتَطَقَ بِالنِّطاقِ: شَدَّ بِهِ وَسَطَهُ.",
		],
		"examples": [
			"رَجُلٌ مَنْطيقٌ: بَليغٌ حَسَنُ النُّطْقِ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف القاف، فصل النون، مادة (نطق).",
	},
	# 9. قرأ
	{
		"source": "المعجم الوسيط",
		"headword": "قَرَأَ",
		"root": "ق ر أ",
		"pattern": "فَعَلَ - فعل ثلاثي",
		"meanings": [
			"قَرَأَ الكِتابَ قِراءَةً: نَظَرَ في حُروفِهِ وَتَتَبَّعَ كَلِماتِهِ نُطْقاً أَوْ فَهْماً.",
			"القارِئُ: مَنْ يَقْرَأُ، وَفي التِّقْنِيَةِ: بَرْنامَجٌ يَقْرَأُ مُحْتَوى الشّاشَةِ.",
		],
		"examples": [
			"﴿اقْرَأْ بِاسْمِ رَبِّكَ الَّذِي خَلَقَ﴾ [العلق: 1].",
			"أَقْرَأَ المُعَلِّمُ التِّلْميذَ النَّصَّ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (قرأ).",
	},
	{
		"source": "لسان العرب",
		"headword": "قَرَأَ",
		"root": "ق ر أ",
		"pattern": "فَعَلَ / قِرَاءَةٌ - مصدر",
		"meanings": [
			"قَرَأْتُ الكِتابَ: جَمَعْتُ بَيْنَ حُروفِهِ وَتَلَوْتُهُ.",
			"القُرْآنُ: يُسَمّى كَذَلِكَ لأَنَّهُ يَجْمَعُ السُّوَرَ وَيَضُمُّها.",
		],
		"examples": [
			"قَرَأَ عَلَيْهِ السَّلامَ: بَلَّغَهُ إِيّاهُ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الهمزة، فصل القاف، مادة (قرأ).",
	},
	# 10. فصح
	{
		"source": "المعجم الوسيط",
		"headword": "فَصُحَ",
		"root": "ف ص ح",
		"pattern": "فَعُلَ - فعل ثلاثي لازم",
		"meanings": [
			"فَصُحَ المُتَكَلِّمُ: سَلِمَ كَلامُهُ مِنَ اللَّحْنِ وَالْغُموضِ وَالْعُجْمَةِ.",
			"الفُصْحى: اللُّغَةُ العَرَبِيَّةُ السَّليمَةُ المَقْروءَةُ وَالمَكْتوبَةُ.",
		],
		"examples": [
			"﴿وَأَخِي هَارُونُ هُوَ أَفْصَحُ مِنِّي لِسَاناً﴾ [القصص: 34].",
			"أَفْصَحَ عَنْ رَأْيِهِ بِوُضوحٍ.",
		],
		"reference": "المعجم الوسيط، مجمع اللغة العربية بالقاهرة، مادة (فصح).",
	},
	{
		"source": "لسان العرب",
		"headword": "فَصُحَ",
		"root": "ف ص ح",
		"pattern": "فَعُلَ / فَصَاحَةٌ - مصدر",
		"meanings": [
			"أَصْلُ الفَصاحَةِ: البَيانُ وَالْخُلوصُ، يُقالُ: أَفْصَحَ الصُّبْحُ إِذا بَدا ضَوْؤُهُ.",
			"الفَصيحُ: المُنْطَلِقُ اللِّسانِ بِالعَرَبِيَّةِ الصَّحيحَةِ.",
		],
		"examples": [
			"كَلامٌ فَصيحٌ: خالٍ مِنَ التَّعْقيدِ وَالتَّنافُرِ.",
		],
		"reference": "لسان العرب، ابن منظور، حرف الحاء، فصل الفاء، مادة (فصح).",
	},
]


def buildDatabase(dbPath: str) -> int:
	"""Create and populate the SQLite FTS5 sample lexicon database."""
	os.makedirs(os.path.dirname(dbPath), exist_ok=True)
	if os.path.exists(dbPath):
		os.remove(dbPath)

	conn = sqlite3.connect(dbPath)
	try:
		conn.execute(
			"""
			CREATE TABLE entries (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				source TEXT NOT NULL,
				headword TEXT NOT NULL,
				headword_normalized TEXT NOT NULL,
				root TEXT NOT NULL DEFAULT '',
				root_normalized TEXT NOT NULL DEFAULT '',
				pattern TEXT NOT NULL DEFAULT '',
				meanings TEXT NOT NULL DEFAULT '[]',
				examples TEXT NOT NULL DEFAULT '[]',
				reference TEXT NOT NULL DEFAULT ''
			)
			"""
		)
		conn.execute("CREATE INDEX idx_entries_headword_norm ON entries(headword_normalized)")
		conn.execute("CREATE INDEX idx_entries_root_norm ON entries(root_normalized)")

		conn.execute(
			"""
			CREATE VIRTUAL TABLE entries_fts USING fts5(
				headword_normalized,
				root_normalized,
				meanings_plain,
				source,
				content=''
			)
			"""
		)

		for entry in SAMPLE_ENTRIES:
			headword = str(entry["headword"])
			root = str(entry["root"])
			source = str(entry["source"])
			pattern = str(entry["pattern"])
			meanings = list(entry["meanings"])  # type: ignore[arg-type]
			examples = list(entry["examples"])  # type: ignore[arg-type]
			reference = str(entry["reference"])

			headwordNorm = normalizeArabic(headword)
			rootNorm = normalizeRoot(root)
			meaningsPlain = normalizeArabic(" ".join(str(m) for m in meanings))

			cur = conn.execute(
				"""
				INSERT INTO entries (
					source, headword, headword_normalized, root, root_normalized,
					pattern, meanings, examples, reference
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					source,
					headword,
					headwordNorm,
					root,
					rootNorm,
					pattern,
					json.dumps(meanings, ensure_ascii=False),
					json.dumps(examples, ensure_ascii=False),
					reference,
				),
			)
			rowId = cur.lastrowid
			conn.execute(
				"""
				INSERT INTO entries_fts (rowid, headword_normalized, root_normalized, meanings_plain, source)
				VALUES (?, ?, ?, ?, ?)
				""",
				(rowId, headwordNorm, rootNorm, meaningsPlain, source),
			)

		conn.commit()

	finally:
		conn.close()

	# Also export a companion UTF-8 JSON file for NVDA builds that omit sqlite3.
	jsonPath = os.path.splitext(dbPath)[0] + ".json"
	jsonRecords = []
	for entry in SAMPLE_ENTRIES:
		headword = str(entry["headword"])
		root = str(entry["root"])
		jsonRecords.append(
			{
				"source": str(entry["source"]),
				"headword": headword,
				"headword_normalized": normalizeArabic(headword),
				"root": root,
				"root_normalized": normalizeRoot(root),
				"pattern": str(entry["pattern"]),
				"meanings": list(entry["meanings"]),  # type: ignore[arg-type]
				"examples": list(entry["examples"]),  # type: ignore[arg-type]
				"reference": str(entry["reference"]),
			}
		)
	with open(jsonPath, "w", encoding="utf-8") as fh:
		json.dump(jsonRecords, fh, ensure_ascii=False, indent=2)

	return len(SAMPLE_ENTRIES)


if __name__ == "__main__":
	outputPath = os.path.join(PLUGIN_DIR, "data", "sample_lexicon.sqlite")
	count = buildDatabase(outputPath)
	print(f"Built {outputPath} with {count} lexical entries.")
