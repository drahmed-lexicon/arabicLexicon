# -*- coding: utf-8 -*-
"""Live Siwar v1 verification script using SIWAR_API_KEY env var (never saved to disk)."""

from __future__ import annotations

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOBAL_PLUGINS_DIR = os.path.join(ROOT_DIR, "addon", "globalPlugins")
if GLOBAL_PLUGINS_DIR not in sys.path:
	sys.path.insert(0, GLOBAL_PLUGINS_DIR)

from arabicLexicon.providers.online.riyadhProvider import RiyadhProvider  # noqa: E402


def main() -> int:
	apiKey = os.environ.get("SIWAR_API_KEY", "").strip()
	if not apiKey:
		print(
			"SIWAR_API_KEY is not set in the current environment.\n"
			"Run in PowerShell:\n"
			'  $env:SIWAR_API_KEY = "YOUR_KEY_HERE"\n'
			f"  python {os.path.abspath(__file__)}"
		)
		return 1

	provider = RiyadhProvider(apiKey=apiKey, timeout=8.0)

	print("=== GET /public/lexicons ===")
	try:
		lexicons = provider.fetchPublicLexicons()
		print(f"Available lexicons: {len(lexicons)}")
		for lex in lexicons:
			name = lex.get("name") or lex.get("title") or lex.get("_id")
			count = lex.get("totalEntriesCount", "")
			print(f"  - {name} (entries={count})")
	except Exception as exc:
		print(f"Failed to fetch /public/lexicons: {exc}")
		return 2

	for word, mode in (("شغف", "entry"), ("خوارزمية", "entry"), ("يستغفرون", "root")):
		print(f"\n=== SEARCH: {word} (mode={mode}) ===")
		entries = provider.search(word, mode=mode, limit=5)
		print(f"Results: {len(entries)}")
		for idx, e in enumerate(entries, start=1):
			print(f"  [{idx}] المعجم: {e.source}")
			print(f"      المدخل: {e.headword} | الجذر: {e.root or '—'} | الوزن/النوع: {e.pattern or '—'}")
			print(f"      التعريف: {e.shortSummary}")
			if e.examples:
				print(f"      المثال: {e.examples[0]}")
			print(f"      التوثيق: {e.reference}")

	return 0


if __name__ == "__main__":
	raise SystemExit(main())
