# -*- coding: utf-8 -*-
"""Verify accuracy and measure lookup latency across all installed full Arabic packs."""

from __future__ import annotations

import os
import sys
import tempfile
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon.engine import LexiconEngine  # noqa: E402
from arabicLexicon.providers import sqliteProvider as sp  # noqa: E402
from arabicLexicon.providers.packManager import PackManager  # noqa: E402

BUILT_DIR = os.path.join(ROOT_DIR, "built_packs")


def _benchPack(packInfo, useSqlite: bool) -> tuple[float, dict[str, list]]:
	orig = sp.sqlite3
	if not useSqlite:
		sp.sqlite3 = None
	try:
		prov = sp.SqliteProvider([packInfo.path], packInfo=packInfo)
		# Warm up index cache once (simulating NVDA startup).
		prov.search("علم", mode="entry", limit=3)

		queries = [
			("شغف", "entry"),
			("يستغفرون", "entry"),
			("مكتبة", "root"),
			("ثرب", "entry"),
			("لغة", "entry"),
			("فصح", "entry"),
			("خوارزمية", "entry"),
		]
		found: dict[str, list] = {}
		t0 = time.perf_counter()
		for word, mode in queries:
			found[f"{word}:{mode}"] = prov.search(word, mode=mode, limit=3)
		elapsedMs = (time.perf_counter() - t0) * 1000.0 / len(queries)
		return elapsedMs, found
	finally:
		sp.sqlite3 = orig


def main() -> int:
	pm = PackManager(userPacksDir=BUILT_DIR, bundledPacksDir=os.path.join(ROOT_DIR, "empty"))
	packs = pm.discoverPacks()
	print(f"Found {len(packs)} full packs in {BUILT_DIR}\n")

	print(f"{'Pack ID':<18} {'Name':<22} {'Entries':>8} {'SQLite MB':>10} {'JSONL MB':>9} {'Idx MB':>7} {'SQL ms':>7} {'NVDA ms':>8}")
	print("-" * 100)

	shaghafSnippets: list[tuple[str, str, str]] = []
	for p in packs:
		base = os.path.splitext(p.path)[0]
		sqlMb = os.path.getsize(f"{base}.sqlite") / (1024 * 1024) if os.path.isfile(f"{base}.sqlite") else 0.0
		jsonlMb = os.path.getsize(f"{base}.jsonl") / (1024 * 1024) if os.path.isfile(f"{base}.jsonl") else 0.0
		idxMb = os.path.getsize(f"{base}.idx.json") / (1024 * 1024) if os.path.isfile(f"{base}.idx.json") else 0.0

		sqlMs, resSql = _benchPack(p, useSqlite=True)
		nvdaMs, resNvda = _benchPack(p, useSqlite=False)

		print(
			f"{p.packId:<18} {p.nameAr:<22} {p.entryCount:>8} {sqlMb:>10.2f} {jsonlMb:>9.2f} {idxMb:>7.2f} {sqlMs:>7.2f} {nvdaMs:>8.2f}"
		)

		hits = resNvda.get("شغف:entry") or []
		if hits:
			shaghafSnippets.append((p.nameAr, hits[0].headword, hits[0].shortSummary[:200]))

		# Sanity check: classical dictionaries must NOT return random results for خوارزمية.
		if p.category == "تراثي":
			randHits = resNvda.get("خوارزمية:entry") or []
			if randHits:
				print(f"  [WARN] {p.packId} returned {len(randHits)} for خوارزمية: {[h.headword for h in randHits]}")

	print("\n=== FULL OFFLINE ENGINE TEST (no sqlite3, NVDA simulation) ===")
	with tempfile.TemporaryDirectory() as tmp:
		orig = sp.sqlite3
		sp.sqlite3 = None
		try:
			engine = LexiconEngine(packManager=pm, cacheDbPath=os.path.join(tmp, "cache.sqlite"))
			for word, mode in (("شغف", "entry"), ("يستغفرون", "entry"), ("مكتبة", "root"), ("ثرب", "entry"), ("لغة", "entry"), ("فصح", "entry"), ("خوارزمية", "entry")):
				t0 = time.perf_counter()
				entries = engine.lookup(word, mode=mode, enableOffline=True, enableOnline=False, enableCache=False)
				dt = (time.perf_counter() - t0) * 1000.0
				sources = list(dict.fromkeys(e.source for e in entries))
				print(f"  {word} ({mode}): {len(entries)} entries in {dt:.2f} ms -> {sources}")
		finally:
			sp.sqlite3 = orig

	print("\n=== ACTUAL 'شغف' SNIPPETS ===")
	for nameAr, hw, summary in shaghafSnippets:
		print(f"- {nameAr} ({hw}): {summary}")

	return 0


if __name__ == "__main__":
	raise SystemExit(main())
