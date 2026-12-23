# -*- coding: utf-8 -*-
"""Accessible wx.Dialog for search history and personal lexicon favorites."""

from __future__ import annotations

import threading
from typing import Callable

from ..docxExporter import exportFavoritesToDocx
from ..historyStore import FavoriteRecord, HistoryRecord, HistoryStore


def _safeTr(text: str) -> str:
	translator = globals().get("_")
	if callable(translator):
		return str(translator(text))
	return text


def openHistoryDialog(
	historyStore: HistoryStore,
	onSearchWord: Callable[[str, str], None],
) -> None:
	"""Open the keyboard-accessible History & Favorites dialog via wx.CallAfter."""
	import gui  # type: ignore[import-not-found]
	from gui import guiHelper  # type: ignore[import-not-found]
	import ui  # type: ignore[import-not-found]
	import wx  # type: ignore[import-not-found]

	def _show() -> None:
		dialog = wx.Dialog(
			gui.mainFrame,
			title=_safeTr("السجل والمفضلة - المعجم العربي الشامل"),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		sHelper = guiHelper.BoxSizerHelper(dialog, orientation=wx.VERTICAL)

		notebook = wx.Notebook(dialog)

		# Tab 1: Search History
		historyPanel = wx.Panel(notebook)
		historySizer = wx.BoxSizer(wx.VERTICAL)
		historyList = wx.ListBox(historyPanel, style=wx.LB_SINGLE)
		historySizer.Add(historyList, proportion=1, flag=wx.EXPAND | wx.ALL, border=8)
		historyPanel.SetSizer(historySizer)
		notebook.AddPage(historyPanel, _safeTr("السجل"))

		# Tab 2: Personal Favorites
		favPanel = wx.Panel(notebook)
		favSizer = wx.BoxSizer(wx.VERTICAL)
		favList = wx.ListBox(favPanel, style=wx.LB_SINGLE)
		favSizer.Add(favList, proportion=1, flag=wx.EXPAND | wx.ALL, border=8)
		favPanel.SetSizer(favSizer)
		notebook.AddPage(favPanel, _safeTr("المفضلة"))

		sHelper.addItem(notebook, proportion=1, flag=wx.EXPAND)

		state: dict[str, list] = {"history": [], "favorites": []}

		def _refreshLists() -> None:
			historyItems: list[HistoryRecord] = historyStore.getHistory()
			favItems: list[FavoriteRecord] = historyStore.getFavorites()
			state["history"] = historyItems
			state["favorites"] = favItems

			historyList.Clear()
			for rec in historyItems:
				modeText = _safeTr("جذر") if rec.mode == "root" else _safeTr("مدخل")
				sourcesText = "، ".join(rec.sources[:3]) if rec.sources else _safeTr("بدون نتائج")
				historyList.Append(f"{rec.word} [{modeText}] — {sourcesText} ({rec.formattedTime()})")
			if historyItems:
				historyList.SetSelection(0)

			favList.Clear()
			for fav in favItems:
				summary = f" — {fav.summary[:70]}" if fav.summary else ""
				favList.Append(f"{fav.word}{summary} ({fav.formattedTime()})")
			if favItems:
				favList.SetSelection(0)

		def _getSelectedWordAndMode() -> tuple[str, str]:
			page = notebook.GetSelection()
			if page == 0:
				idx = historyList.GetSelection()
				if 0 <= idx < len(state["history"]):
					rec: HistoryRecord = state["history"][idx]
					return rec.word, rec.mode
			else:
				idx = favList.GetSelection()
				if 0 <= idx < len(state["favorites"]):
					fav: FavoriteRecord = state["favorites"][idx]
					return fav.word, "entry"
			return "", "entry"

		btnHelper = guiHelper.ButtonHelper(wx.HORIZONTAL)
		searchBtn = btnHelper.addButton(dialog, label=_safeTr("&بحث وعرض"))
		toggleFavBtn = btnHelper.addButton(dialog, label=_safeTr("&إضافة/إزالة من المفضلة"))
		exportBtn = btnHelper.addButton(dialog, label=_safeTr("&تصدير المفضلة كـ HTML"))
		exportDocxBtn = btnHelper.addButton(
			dialog, label=_safeTr("تصدير المفضلة كملف &Word (.docx)...")
		)
		clearHistBtn = btnHelper.addButton(dialog, label=_safeTr("&مسح السجل"))
		closeBtn = btnHelper.addButton(dialog, id=wx.ID_CANCEL, label=_safeTr("إ&غلاق"))
		sHelper.addDialogDismissButtons(btnHelper)

		def _onSearch(_event: wx.CommandEvent) -> None:
			word, mode = _getSelectedWordAndMode()
			if not word:
				ui.message(_safeTr("الرجاء اختيار كلمة من القائمة أولاً."))
				return
			dialog.EndModal(wx.ID_OK)
			onSearchWord(word, mode)

		def _onToggleFavorite(_event: wx.CommandEvent) -> None:
			word, _mode = _getSelectedWordAndMode()
			if not word:
				ui.message(_safeTr("الرجاء اختيار كلمة من القائمة أولاً."))
				return
			if historyStore.isFavorite(word):
				historyStore.removeFavorite(word)
				ui.message(_safeTr("تمت إزالة الكلمة من المفضلة: {word}").format(word=word))
			else:
				historyStore.addFavorite(word)
				ui.message(_safeTr("تمت إضافة الكلمة إلى المفضلة: {word}").format(word=word))
			_refreshLists()

		def _onExport(_event: wx.CommandEvent) -> None:
			with wx.FileDialog(
				dialog,
				message=_safeTr("حفظ المفضلة كملف HTML"),
				defaultFile="arabic_lexicon_favorites.html",
				wildcard="HTML (*.html)|*.html",
				style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
			) as fileDlg:
				if fileDlg.ShowModal() != wx.ID_OK:
					return
				targetPath = fileDlg.GetPath()
			try:
				historyStore.exportFavoritesHtml(targetPath)
				ui.message(_safeTr("تم تصدير المفضلة بنجاح."))
			except Exception:
				ui.message(_safeTr("تعذّر تصدير ملف المفضلة."))

		def _onExportDocx(_event: wx.CommandEvent) -> None:
			with wx.FileDialog(
				dialog,
				message=_safeTr("حفظ المفضلة كملف Microsoft Word"),
				defaultFile="معجمي_الشخصي.docx",
				wildcard="Word Document (*.docx)|*.docx",
				style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
			) as fileDlg:
				if fileDlg.ShowModal() != wx.ID_OK:
					return
				targetPath = fileDlg.GetPath()

			ui.message(_safeTr("جارٍ تصدير المفضلة إلى ملف Word..."))

			def _worker() -> None:
				try:
					favs = historyStore.getFavorites()
					count = exportFavoritesToDocx(favs, targetPath)
					wx.CallAfter(
						ui.message,
						_safeTr("تم تصدير {count} مادة إلى ملف Word بنجاح.").format(count=count),
					)
				except Exception:
					wx.CallAfter(ui.message, _safeTr("تعذّر تصدير ملف Word."))

			threading.Thread(target=_worker, daemon=True).start()

		def _onClearHistory(_event: wx.CommandEvent) -> None:
			if historyStore.clearHistory():
				_refreshLists()
				ui.message(_safeTr("تم مسح سجل البحث."))
			else:
				ui.message(_safeTr("حدث خطأ أثناء مسح سجل البحث."))

		searchBtn.Bind(wx.EVT_BUTTON, _onSearch)
		toggleFavBtn.Bind(wx.EVT_BUTTON, _onToggleFavorite)
		exportBtn.Bind(wx.EVT_BUTTON, _onExport)
		exportDocxBtn.Bind(wx.EVT_BUTTON, _onExportDocx)
		clearHistBtn.Bind(wx.EVT_BUTTON, _onClearHistory)
		historyList.Bind(wx.EVT_LISTBOX_DCLICK, _onSearch)
		favList.Bind(wx.EVT_LISTBOX_DCLICK, _onSearch)
		closeBtn.Bind(wx.EVT_BUTTON, lambda _e: dialog.EndModal(wx.ID_CANCEL))

		mainSizer.Add(sHelper.sizer, proportion=1, flag=wx.EXPAND | wx.ALL, border=10)
		dialog.SetSizerAndFit(mainSizer)
		dialog.SetMinSize((580, 420))
		dialog.CentreOnScreen()

		_refreshLists()
		historyList.SetFocus()

		try:
			dialog.ShowModal()
		finally:
			dialog.Destroy()

	wx.CallAfter(_show)
