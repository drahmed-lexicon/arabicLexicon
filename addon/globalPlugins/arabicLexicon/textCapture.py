# -*- coding: utf-8 -*-
"""Capture the active Arabic word from selection, caret, review cursor, or clipboard."""

from __future__ import annotations

from .normalizer import extractFirstArabicWord


def _getSelectionText(focusObj) -> str:
	import textInfos  # type: ignore[import-not-found]

	info = focusObj.makeTextInfo(textInfos.POSITION_SELECTION)
	if info and not info.isCollapsed:
		return info.text or ""
	return ""


def _getCaretWordText(focusObj) -> str:
	import textInfos  # type: ignore[import-not-found]

	info = focusObj.makeTextInfo(textInfos.POSITION_CARET)
	if info:
		info.expand(textInfos.UNIT_WORD)
		return info.text or ""
	return ""


def _getReviewWordText() -> str:
	import api  # type: ignore[import-not-found]
	import textInfos  # type: ignore[import-not-found]

	reviewPos = api.getReviewPosition()
	if reviewPos:
		info = reviewPos.copy()
		info.expand(textInfos.UNIT_WORD)
		return info.text or ""
	return ""


def captureWord() -> str:
	"""Capture the best Arabic word from the current NVDA context.

	Priority order:
	1. Active selection (POSITION_SELECTION) on the focus object.
	2. Word at the caret (POSITION_CARET + UNIT_WORD).
	3. Word at the review cursor (api.getReviewPosition() + UNIT_WORD).
	"""
	try:
		import api  # type: ignore[import-not-found]
	except ImportError:
		return ""

	focusObj = None
	try:
		focusObj = api.getFocusObject()
	except Exception:
		focusObj = None

	if focusObj is not None:
		try:
			selected = extractFirstArabicWord(_getSelectionText(focusObj))
			if selected:
				return selected
		except Exception:
			pass

		try:
			caretWord = extractFirstArabicWord(_getCaretWordText(focusObj))
			if caretWord:
				return caretWord
		except Exception:
			pass

	try:
		reviewWord = extractFirstArabicWord(_getReviewWordText())
		if reviewWord:
			return reviewWord
	except Exception:
		pass

	return ""


def captureClipboardWord() -> str:
	"""Capture the first valid Arabic word from the system clipboard."""
	try:
		import api  # type: ignore[import-not-found]

		clipText = api.getClipData()
	except Exception:
		return ""

	if not isinstance(clipText, str):
		return ""
	return extractFirstArabicWord(clipText)
