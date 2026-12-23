# -*- coding: utf-8 -*-
"""Comparative semantic RTL HTML rendering, citations, and wxPython search dialog."""

from __future__ import annotations

import html
import re
from typing import Callable

from .normalizer import applyDiacriticsMode
from .phonetics import hasDiacritics, spellWithDiacritics
from .providers.base import LexiconEntry
from .webDictionaries import getAllWebDictionaryLinks


def _safeTr(text: str) -> str:
	"""Use NVDA's translation function if installed; otherwise return text as-is."""
	translator = globals().get("_")
	if callable(translator):
		return str(translator(text))
	return text


def _makeAnchorId(providerId: str, index: int) -> str:
	slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (providerId or "").strip()).strip("-")
	return f"dict-{slug or index}"


def formatCitation(entry: LexiconEntry, diacriticsMode: str = "full") -> str:
	"""Format a ready-to-copy scholarly citation for a lexical entry."""
	source = entry.source.strip() or _safeTr("المعجم العربي")
	headword = applyDiacriticsMode(entry.headword, diacriticsMode, isHeadword=True).strip()
	root = applyDiacriticsMode(entry.root, diacriticsMode, isHeadword=False).strip()
	summary = applyDiacriticsMode(
		entry.shortSummary or (entry.meanings[0] if entry.meanings else ""),
		diacriticsMode,
		isHeadword=False,
	).strip()

	matter = root or headword
	parts = [f"{source}، مادة ({matter}):"]
	if headword and headword != matter:
		parts.append(f"{headword} —")
	if summary:
		parts.append(summary)
	text = " ".join(parts).strip()

	if entry.reference and entry.reference.strip() and entry.reference.strip() not in text:
		ref = applyDiacriticsMode(entry.reference.strip(), diacriticsMode, isHeadword=False)
		text = f"{text} [{ref}]"
	return text


def formatQuickSpeech(
	entries: list[LexiconEntry],
	maxChars: int = 280,
	diacriticsMode: str = "full",
) -> str:
	"""Build a concise spoken summary from the highest-priority matching entry."""
	if not entries:
		return _safeTr("لم يُعثر على نتائج مطابقة.")

	entry = entries[0]
	headword = applyDiacriticsMode(entry.headword, diacriticsMode, isHeadword=True)
	source = html.unescape(entry.source)
	rawSummary = entry.shortSummary or (entry.meanings[0] if entry.meanings else "")
	meaningText = applyDiacriticsMode(rawSummary, diacriticsMode, isHeadword=False)

	parts = [f"{headword} ({source})"]
	if entry.root:
		parts.append(f"الجذر: {applyDiacriticsMode(entry.root, diacriticsMode, isHeadword=False)}")
	if meaningText:
		parts.append(meaningText)

	message = " — ".join(parts)
	if len(message) > maxChars:
		return message[: maxChars - 1].rstrip() + "…"
	return message


def _renderBrowserContinuationSection(query: str, diacriticsMode: str = "full") -> list[str]:
	cleanQuery = (query or "").strip()
	if not cleanQuery:
		return []
	displayQuery = applyDiacriticsMode(cleanQuery, diacriticsMode, isHeadword=True)
	heading = _safeTr("تابع البحث عن «{word}» في المتصفح").format(word=displayQuery)
	lines = [
		'<section aria-label="تابع البحث في المعاجم الكبرى">',
		f"<h2>{html.escape(heading)}</h2>",
		"<ul>",
	]
	for _dictId, nameAr, url in getAllWebDictionaryLinks(cleanQuery):
		lines.append(
			f'<li><a href="{html.escape(url, quote=True)}">{html.escape(nameAr)}</a></li>'
		)
	lines.extend(["</ul>", "</section>"])
	return lines


def renderEntriesHtml(
	entries: list[LexiconEntry],
	query: str,
	mode: str = "entry",
	diacriticsMode: str = "full",
) -> str:
	"""Generate accessible comparative semantic HTML with RTL direction.

	When multiple dictionaries return results, includes:
	- Quick jump <nav aria-label="فهرس المعاجم"> with #dict-<id> links.
	- Concise comparison <table> with <thead/scope="col">.
	- Per-dictionary detailed sections using h1 -> h2 -> h3 hierarchy.
	"""
	modeLabel = _safeTr("البحث بالجذر") if mode == "root" else _safeTr("البحث بالمدخل")
	escapedQuery = html.escape(applyDiacriticsMode(query, diacriticsMode, isHeadword=True))

	sections: list[str] = [
		'<div dir="rtl" lang="ar">',
		f"<p><strong>{html.escape(modeLabel)}:</strong> {escapedQuery} "
		f"({len(entries)} {_safeTr('نتيجة')})</p>",
	]

	if not entries:
		sections.append(f"<p>{html.escape(_safeTr('لم يُعثر على نتائج مطابقة في المعاجم المتاحة.'))}</p>")
		sections.extend(_renderBrowserContinuationSection(query, diacriticsMode=diacriticsMode))
		sections.append("</div>")
		return "\n".join(sections)

	# Group entries by dictionary source while preserving provider priority order.
	grouped: list[tuple[str, str, list[LexiconEntry]]] = []
	indexBySource: dict[str, int] = {}
	for entry in entries:
		if entry.source not in indexBySource:
			anchorId = _makeAnchorId(entry.providerId or f"src{len(grouped) + 1}", len(grouped) + 1)
			indexBySource[entry.source] = len(grouped)
			grouped.append((entry.source, anchorId, [entry]))
		else:
			grouped[indexBySource[entry.source]][2].append(entry)

	# Comparative navigation & summary table when more than one dictionary matched.
	if len(grouped) > 1:
		sections.append(f'<nav aria-label="{html.escape(_safeTr("فهرس المعاجم"))}">')
		sections.append(f"<h2>{html.escape(_safeTr('فهرس المعاجم'))}</h2>")
		sections.append("<ul>")
		for sourceName, anchorId, sourceEntries in grouped:
			sections.append(
				f'<li><a href="#{html.escape(anchorId)}">'
				f"{html.escape(sourceName)} ({len(sourceEntries)})</a></li>"
			)
		sections.append("</ul>")
		sections.append("</nav>")

		sections.append(f"<h2>{html.escape(_safeTr('مقارنة موجزة بين المعاجم'))}</h2>")
		sections.append("<table>")
		sections.append("<thead><tr>")
		sections.append(f'<th scope="col">{html.escape(_safeTr("المعجم"))}</th>')
		sections.append(f'<th scope="col">{html.escape(_safeTr("المدخل المشكول"))}</th>')
		sections.append(f'<th scope="col">{html.escape(_safeTr("الجذر"))}</th>')
		sections.append(f'<th scope="col">{html.escape(_safeTr("خلاصة المعنى"))}</th>')
		sections.append("</tr></thead>")
		sections.append("<tbody>")
		for sourceName, _anchorId, sourceEntries in grouped:
			primary = sourceEntries[0]
			headword = applyDiacriticsMode(primary.headword, diacriticsMode, isHeadword=True)
			root = applyDiacriticsMode(primary.root, diacriticsMode, isHeadword=False) if primary.root else "—"
			summaryRaw = primary.shortSummary or (primary.meanings[0] if primary.meanings else "")
			summary = applyDiacriticsMode(summaryRaw, diacriticsMode, isHeadword=False)
			sections.append(
				"<tr>"
				f"<td>{html.escape(sourceName)}</td>"
				f"<td>{html.escape(headword)}</td>"
				f"<td>{html.escape(root)}</td>"
				f"<td>{html.escape(summary)}</td>"
				"</tr>"
			)
		sections.append("</tbody>")
		sections.append("</table>")

	# Detailed semantic sections per dictionary.
	for sourceName, anchorId, sourceEntries in grouped:
		sections.append(f'<h1 id="{html.escape(anchorId)}">{html.escape(sourceName)}</h1>')
		for entry in sourceEntries:
			headword = applyDiacriticsMode(entry.headword, diacriticsMode, isHeadword=True)
			root = applyDiacriticsMode(entry.root, diacriticsMode, isHeadword=False) if entry.root else ""
			pattern = (
				applyDiacriticsMode(entry.pattern, diacriticsMode, isHeadword=False) if entry.pattern else ""
			)

			headerParts = [headword]
			if root:
				headerParts.append(f"الجذر: {root}")
			if pattern:
				headerParts.append(f"الوزن/التصنيف: {pattern}")

			sections.append(f"<h2>{html.escape(' | '.join(headerParts))}</h2>")
			if hasDiacritics(entry.headword):
				spelling = spellWithDiacritics(entry.headword)
				if spelling:
					sections.append(
						f"<p><strong>{html.escape(_safeTr('الضبط الحرفي:'))}</strong> "
						f"{html.escape(spelling)}</p>"
					)

			if entry.meanings:
				sections.append(f"<h3>{html.escape(_safeTr('الدلالات والمعاني'))}</h3>")
				sections.append("<ul>")
				for meaning in entry.meanings:
					text = applyDiacriticsMode(meaning, diacriticsMode, isHeadword=False)
					sections.append(f"<li>{html.escape(text)}</li>")
				sections.append("</ul>")

			if entry.examples:
				sections.append(f"<h3>{html.escape(_safeTr('الشواهد والأمثلة'))}</h3>")
				sections.append("<ul>")
				for example in entry.examples:
					text = applyDiacriticsMode(example, diacriticsMode, isHeadword=False)
					sections.append(f"<li>{html.escape(text)}</li>")
				sections.append("</ul>")

			if entry.reference:
				sections.append(f"<h3>{html.escape(_safeTr('التوثيق المرجعي'))}</h3>")
				refText = applyDiacriticsMode(entry.reference, diacriticsMode, isHeadword=False)
				sections.append(f"<p>{html.escape(refText)}</p>")

	sections.extend(_renderBrowserContinuationSection(query, diacriticsMode=diacriticsMode))
	sections.append("</div>")
	return "\n".join(sections)


def showBrowseableResults(
	entries: list[LexiconEntry],
	query: str,
	mode: str = "entry",
	diacriticsMode: str = "full",
) -> None:
	"""Display rendered HTML results in NVDA's browseable message window."""
	import ui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	htmlContent = renderEntriesHtml(entries, query, mode=mode, diacriticsMode=diacriticsMode)
	title = f"{_safeTr('المعجم العربي الشامل')} - {query}"
	wx.CallAfter(ui.browseableMessage, htmlContent, title=title, isHtml=True)


def openSearchDialog(
	onSubmit: Callable[[str, str], None],
	initialQuery: str = "",
) -> None:
	"""Open a keyboard-accessible wx.Dialog for free-text Arabic lexicon search."""
	import gui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	def _show() -> None:
		parent = gui.mainFrame
		dialog = wx.Dialog(
			parent,
			title=_safeTr("البحث في المعجم العربي الشامل"),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		mainSizer = wx.BoxSizer(wx.VERTICAL)

		queryLabel = wx.StaticText(dialog, label=_safeTr("أدخل الكلمة أو الجذر للبحث:"))
		mainSizer.Add(queryLabel, flag=wx.ALL | wx.EXPAND, border=10)

		queryCtrl = wx.TextCtrl(dialog, value=initialQuery, style=wx.TE_PROCESS_ENTER)
		mainSizer.Add(queryCtrl, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, border=10)

		modeLabel = wx.StaticText(dialog, label=_safeTr("نمط البحث:"))
		mainSizer.Add(modeLabel, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, border=10)

		modeChoices = [_safeTr("بالمدخل"), _safeTr("بالجذر")]
		modeChoice = wx.Choice(dialog, choices=modeChoices)
		modeChoice.SetSelection(0)
		mainSizer.Add(modeChoice, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, border=10)

		btnSizer = dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
		okButton = dialog.FindWindowById(wx.ID_OK)
		if okButton:
			okButton.SetLabel(_safeTr("بحث"))
			okButton.SetDefault()
		cancelButton = dialog.FindWindowById(wx.ID_CANCEL)
		if cancelButton:
			cancelButton.SetLabel(_safeTr("إلغاء"))
		mainSizer.Add(btnSizer, flag=wx.ALL | wx.EXPAND, border=10)

		dialog.SetSizerAndFit(mainSizer)
		dialog.SetMinSize((380, dialog.GetSize().height))
		dialog.CentreOnScreen()

		queryCtrl.SetFocus()

		def _handleEnter(_event: wx.CommandEvent) -> None:
			dialog.EndModal(wx.ID_OK)

		queryCtrl.Bind(wx.EVT_TEXT_ENTER, _handleEnter)

		try:
			if dialog.ShowModal() == wx.ID_OK:
				query = queryCtrl.GetValue().strip()
				mode = "root" if modeChoice.GetSelection() == 1 else "entry"
				if query:
					onSubmit(query, mode)
		finally:
			dialog.Destroy()

	wx.CallAfter(_show)
