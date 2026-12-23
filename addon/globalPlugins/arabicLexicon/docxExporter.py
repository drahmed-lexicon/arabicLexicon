# -*- coding: utf-8 -*-
"""Zero-dependency RTL Arabic Microsoft Word (.docx) exporter for personal favorites.

Builds a valid OOXML `.docx` archive using Python stdlib `zipfile` and escaped XML
only (no `python-docx`). Uses genuine `Heading1` / `Heading2` Word styles and
full RTL (`<w:bidi/>`, `<w:rtl/>`, `<w:jc w:val="right"/>`) formatting.
"""

from __future__ import annotations

import os
from typing import Iterable
from xml.sax.saxutils import escape as xmlEscape
import zipfile

from .historyStore import FavoriteRecord

_CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>
"""

_ROOT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

_DOCUMENT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Segoe UI" w:hAnsi="Segoe UI" w:cs="Traditional Arabic"/>
        <w:sz w:val="26"/>
        <w:szCs w:val="28"/>
        <w:rtl/>
        <w:lang w:bidi="ar-SA"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:bidi/>
        <w:jc w:val="right"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:pPr><w:bidi/><w:jc w:val="right"/></w:pPr>
    <w:rPr><w:rtl/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr>
      <w:bidi/>
      <w:jc w:val="right"/>
      <w:outlineLvl w:val="0"/>
      <w:spacing w:before="240" w:after="100"/>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:bCs/>
      <w:color w:val="1B4D3E"/>
      <w:sz w:val="34"/>
      <w:szCs w:val="36"/>
      <w:rtl/>
    </w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr>
      <w:bidi/>
      <w:jc w:val="right"/>
      <w:outlineLvl w:val="1"/>
      <w:spacing w:before="160" w:after="60"/>
    </w:pPr>
    <w:rPr>
      <w:b/>
      <w:bCs/>
      <w:color w:val="2E6F5E"/>
      <w:sz w:val="28"/>
      <w:szCs w:val="30"/>
      <w:rtl/>
    </w:rPr>
  </w:style>
</w:styles>
"""


def _paragraphXml(text: str, style: str = "Normal", bold: bool = False) -> str:
	safeText = xmlEscape(str(text or ""), {'"': "&quot;"})
	bXml = "<w:b/><w:bCs/>" if bold else ""
	return (
		f"<w:p>"
		f"<w:pPr><w:pStyle w:val=\"{style}\"/><w:bidi/><w:jc w:val=\"right\"/></w:pPr>"
		f"<w:r><w:rPr>"
		f'<w:rFonts w:ascii="Segoe UI" w:hAnsi="Segoe UI" w:cs="Traditional Arabic"/>'
		f"{bXml}<w:rtl/><w:lang w:bidi=\"ar-SA\"/></w:rPr>"
		f"<w:t xml:space=\"preserve\">{safeText}</w:t></w:r>"
		f"</w:p>"
	)


def exportFavoritesToDocx(
	favorites: Iterable[FavoriteRecord],
	outputPath: str,
	title: str = "المعجم الشخصي (المفضلة)",
) -> int:
	"""Export saved favorite entries to an accessible RTL `.docx` document.

	Returns:
		Number of favorite entries written.
	"""
	items = list(favorites)
	bodyParts: list[str] = [
		_paragraphXml(title, style="Heading1", bold=True),
		_paragraphXml(f"عدد الكلمات المحفوظة: {len(items)}", style="Normal"),
	]

	if not items:
		bodyParts.append(_paragraphXml("لا توجد كلمات محفوظة في المفضلة حالياً.", style="Normal"))
	else:
		for fav in items:
			bodyParts.append(_paragraphXml(fav.word, style="Heading1", bold=True))
			if fav.root:
				bodyParts.append(_paragraphXml(f"الجذر: {fav.root}", style="Normal", bold=True))
			if fav.summary:
				bodyParts.append(_paragraphXml("المعنى والخلاصة", style="Heading2", bold=True))
				bodyParts.append(_paragraphXml(fav.summary, style="Normal"))
			if fav.citation:
				bodyParts.append(_paragraphXml("التوثيق المرجعي", style="Heading2", bold=True))
				bodyParts.append(_paragraphXml(fav.citation, style="Normal"))
			bodyParts.append(_paragraphXml(f"تاريخ الإضافة: {fav.formattedTime()}", style="Normal"))

	sectPr = (
		"<w:sectPr>"
		"<w:pgSz w:w=\"11906\" w:h=\"16838\"/>"
		"<w:pgMar w:top=\"1440\" w:right=\"1440\" w:bottom=\"1440\" w:left=\"1440\"/>"
		"<w:bidi/>"
		"</w:sectPr>"
	)
	documentXml = (
		'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
		'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
		f"<w:body>{''.join(bodyParts)}{sectPr}</w:body>"
		"</w:document>"
	)

	parent = os.path.dirname(os.path.abspath(outputPath))
	if parent:
		os.makedirs(parent, exist_ok=True)

	with zipfile.ZipFile(outputPath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
		zf.writestr("[Content_Types].xml", _CONTENT_TYPES_XML.encode("utf-8"))
		zf.writestr("_rels/.rels", _ROOT_RELS_XML.encode("utf-8"))
		zf.writestr("word/_rels/document.xml.rels", _DOCUMENT_RELS_XML.encode("utf-8"))
		zf.writestr("word/styles.xml", _STYLES_XML.encode("utf-8"))
		zf.writestr("word/document.xml", documentXml.encode("utf-8"))

	return len(items)
