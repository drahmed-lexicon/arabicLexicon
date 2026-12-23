# -*- coding: utf-8 -*-
"""Quick browser bridge for major Arabic web dictionaries (no API key needed)."""

from __future__ import annotations

from dataclasses import dataclass
import urllib.parse
import webbrowser

from .normalizer import stripDiacritics


def _safeTr(text: str) -> str:
	translator = globals().get("_")
	if callable(translator):
		return str(translator(text))
	return text


@dataclass(frozen=True)
class WebDictionary:
	"""Metadata and URL template for an Arabic web dictionary."""

	dictId: str
	nameAr: str
	urlTemplate: str


WEB_DICTIONARIES: tuple[WebDictionary, ...] = (
	WebDictionary(
		dictId="almaany",
		nameAr="معجم المعاني (عربي–عربي)",
		urlTemplate="https://www.almaany.com/ar/dict/ar-ar/{word}/",
	),
	WebDictionary(
		dictId="doha",
		nameAr="معجم الدوحة التاريخي",
		urlTemplate="https://www.dohadictionary.org/dictionary/{word}",
	),
	WebDictionary(
		dictId="riyadh_web",
		nameAr="معجم الرياض للغة العربية المعاصرة (الواجهة العامة)",
		urlTemplate="https://dictionary.ksaa.gov.sa/result/{word}",
	),
	WebDictionary(
		dictId="sharjah",
		nameAr="المعجم التاريخي للغة العربية (الشارقة)",
		urlTemplate="https://almojam.org/",
	),
)

_WEB_DICT_BY_ID: dict[str, WebDictionary] = {d.dictId: d for d in WEB_DICTIONARIES}


def getWebDictionaryChoices() -> list[tuple[str, str]]:
	"""Return (id, Arabic label) pairs for settings dropdown."""
	choices: list[tuple[str, str]] = [("ask", _safeTr("اسألني في كل مرة"))]
	for item in WEB_DICTIONARIES:
		choices.append((item.dictId, item.nameAr))
	return choices


def getWebDictionaryById(dictId: str) -> WebDictionary | None:
	return _WEB_DICT_BY_ID.get((dictId or "").strip())


def buildWebDictionaryUrl(dictId: str, word: str) -> str:
	"""Generate a UTF-8 percent-encoded browser URL for the given dictionary and Arabic word."""
	entry = getWebDictionaryById(dictId)
	if entry is None:
		raise KeyError(f"Unknown web dictionary id: {dictId}")
	cleanWord = stripDiacritics(word or "").strip()
	encoded = urllib.parse.quote(cleanWord, safe="")
	if "{word}" in entry.urlTemplate:
		return entry.urlTemplate.format(word=encoded)
	return entry.urlTemplate


def getAllWebDictionaryLinks(word: str) -> list[tuple[str, str, str]]:
	"""Return list of (dictId, nameAr, url) for all four web dictionaries."""
	return [
		(item.dictId, item.nameAr, buildWebDictionaryUrl(item.dictId, word))
		for item in WEB_DICTIONARIES
	]


def openWebDictionary(dictId: str, word: str) -> bool:
	"""Open the given word inside a specific web dictionary in the default browser."""
	url = buildWebDictionaryUrl(dictId, word)
	try:
		return bool(webbrowser.open(url))
	except Exception:
		return False


def openAllWebDictionaries(word: str) -> int:
	"""Open all four major Arabic web dictionaries for the given word."""
	opened = 0
	for _dictId, _name, url in getAllWebDictionaryLinks(word):
		try:
			if webbrowser.open(url):
				opened += 1
		except Exception:
			continue
	return opened


def openWebDictionaryPickerDialog(word: str, parent=None) -> None:
	"""Open a lightweight keyboard-accessible wx.Dialog to pick a web dictionary."""
	import gui  # type: ignore[import-not-found]
	import ui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	def _show() -> None:
		dialog = wx.Dialog(
			parent or gui.mainFrame,
			title=_safeTr("فتح «{word}» في معجم ويب").format(word=word),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		mainSizer = wx.BoxSizer(wx.VERTICAL)

		label = wx.StaticText(
			dialog,
			label=_safeTr("اختر المعجم بالأسهم ثم Enter للفتح، أو Escape للإغلاق:"),
		)
		mainSizer.Add(label, flag=wx.ALL | wx.EXPAND, border=10)

		listBox = wx.ListBox(dialog, style=wx.LB_SINGLE)
		for item in WEB_DICTIONARIES:
			listBox.Append(item.nameAr)
		listBox.SetSelection(0)
		mainSizer.Add(listBox, proportion=1, flag=wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, border=10)

		btnSizer = wx.BoxSizer(wx.HORIZONTAL)
		openBtn = wx.Button(dialog, id=wx.ID_OK, label=_safeTr("&فتح المعجم المحدد"))
		openBtn.SetDefault()
		openAllBtn = wx.Button(dialog, label=_safeTr("فتح في &جميع المعاجم الأربعة"))
		cancelBtn = wx.Button(dialog, id=wx.ID_CANCEL, label=_safeTr("إ&لغاء"))
		btnSizer.Add(openBtn, flag=wx.RIGHT, border=6)
		btnSizer.Add(openAllBtn, flag=wx.RIGHT, border=6)
		btnSizer.Add(cancelBtn)
		mainSizer.Add(btnSizer, flag=wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, border=10)

		def _openSelected(_event=None) -> None:
			idx = listBox.GetSelection()
			if 0 <= idx < len(WEB_DICTIONARIES):
				chosen = WEB_DICTIONARIES[idx]
				dialog.EndModal(wx.ID_OK)
				openWebDictionary(chosen.dictId, word)
				ui.message(_safeTr("جارٍ فتح «{word}» في {name}.").format(word=word, name=chosen.nameAr))

		def _openAll(_event=None) -> None:
			dialog.EndModal(wx.ID_OK)
			openAllWebDictionaries(word)
			ui.message(_safeTr("جارٍ فتح «{word}» في جميع المعاجم الأربعة.").format(word=word))

		openBtn.Bind(wx.EVT_BUTTON, _openSelected)
		openAllBtn.Bind(wx.EVT_BUTTON, _openAll)
		listBox.Bind(wx.EVT_LISTBOX_DCLICK, _openSelected)
		cancelBtn.Bind(wx.EVT_BUTTON, lambda _e: dialog.EndModal(wx.ID_CANCEL))

		dialog.SetSizerAndFit(mainSizer)
		dialog.SetMinSize((460, 260))
		dialog.CentreOnScreen()
		listBox.SetFocus()

		try:
			dialog.ShowModal()
		finally:
			dialog.Destroy()

	wx.CallAfter(_show)
