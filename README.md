# المعجم العربي الشامل — Arabic Lexicon Suite (`1.0.0`)

إضافة لقارئ الشاشة **NVDA** (`2024.1`–`2026.1`) صُممت خصيصاً للقارئ والباحث العربي الكفيف لتوفير بحث معجمي مقارن وسريع يجمع بين **أمهات المعاجم العربية أوفلاين** (بأداء أقل من 1 مللي ثانية دون الاعتماد على `sqlite3`)، و**المزوّدات الأونلاين المجانية**، و**جسر المتصفح السريع**، مع الاعتماد الصفري على أي مكتبات خارجية.

## المميزات الرئيسية

- **نظام أوامر طبقية ذكي (`NVDA+Alt+D`)** يمنع تسرّب المفاتيح إلى التطبيق النشط:
  - `S` استعلام صوتي فوري | `D` عرض تفصيلي مقارن (HTML) | `R` بحث بالجذر والمشتقات (`ISRI`)
  - `F` بحث حر | `C` بحث في الحافظة | `V` نطق الكلمة مشكولة حرفاً بحرف مع الحركات
  - `Q` بحث مستقل في الشواهد القرآنية والحديثية والشعرية والأمثال
  - `O` فتح في المتصفح (المعاني، الدوحة، الشارقة، الرياض العام)
  - `Y` نسخ التوثيق المرجعي | `B` حفظ في المفضلة | `L` السجل والمفضلة وتصدير HTML وWord `.docx`
  - `P` مدير حزم المعاجم ومتجر تنزيل المعاجم الكاملة | `H` مساعدة | `Escape` إلغاء
- **أمهات المعاجم الستة أوفلاين** بصيغة `.jsonl` + `.idx.json` فائقة السرعة (`66,646` مادة معجمية).
- **استيراد مباشر** من ملفات Word (`.docx`) ومخرجات المكتبة الشاملة (`.docx`, `.htm/.html`, `.txt`, `.db`).
- **تصدير المفضلة** كصفحة HTML أو ملف Microsoft Word (`.docx`) عربي RTL بـ أنماط عناوين `Heading1`/`Heading2` حقيقية.
- **مقارنة معجمية مهيكلة** بفهرس تنقل سريع وجدول مقارنة موجز وشريط متابعة في المتصفح.
- **اعتماد صفري على المكتبات الخارجية**: مكتبات Python القياسية وواجهات NVDA و`wxPython` فقط.

## التثبيت

1. حمّل ملف `arabicLexicon-1.0.0.nvda-addon` من صفحة **Releases**.
2. انقر عليه نقراً مزدوجاً، وافق على التثبيت، ثم أعد تشغيل NVDA.
3. لتثبيت أمهات المعاجم الستة الكاملة أوفلاين: اضغط `NVDA+Alt+D` ثم `P` ثم **«تنزيل معاجم عربية كاملة من الإنترنت...»**.

## ربط حزم `release_packs/` على GitHub Releases

1. أنشئ إصداراً (Release) على GitHub بالوسم `packs-v1` وارفع ملفات `release_packs/*.zip` الستة مع `release_packs/catalog.json`.
2. حدّث روابط الفهرس باستخدام:
   ```powershell
   python scripts/package_release_packs.py --catalog-only --base-url "https://github.com/OWNER/arabicLexicon/releases/download/packs-v1"
   ```
3. ضع رابط `catalog.json` في إعداد `packsCatalogUrl` داخل قسم `[arabicLexicon]` في `nvda.ini` (أو كقيمة افتراضية في `configSpec.py`).

## الاختبارات

```powershell
python tests/test_mvp.py
python tests/test_phase2.py
python tests/test_word_shamela_import.py
python tests/test_riyadh_siwar.py
python tests/test_web_dictionaries.py
python tests/test_indexed_jsonl.py
python tests/test_pack_downloader.py
python tests/test_release_packs.py
python tests/test_phase3.py
python tests/test_release_audit.py
```

---

## English Summary

**Arabic Lexicon Suite (`arabicLexicon` 1.0.0)** is a zero-dependency NVDA add-on (`2024.1`–`2026.1`) providing instant comparative Arabic dictionary lookup across offline byte-offset indexed packs (`.jsonl` + `.idx.json`, `< 1 ms` lookup without `sqlite3`), free online sources (Arabic Wiktionary, Arabic Wikipedia, and optional Riyadh/Siwar v1 API), letter-by-letter vocalized phonetic spelling (`V`), streaming Quranic/Hadith/poetic/proverb citation search (`Q`), browser quick-bridge (`O`), scholarly citation copy (`Y`), search history & favorites (`L`) with HTML and RTL OOXML Word (`.docx`) export, and a built-in dictionary pack manager & store (`P`).

## License

Released under the **GNU General Public License v2.0 (GPL-2.0)**. See [LICENSE](LICENSE).
