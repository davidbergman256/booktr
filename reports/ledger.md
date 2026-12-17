# Fix ledger (claude/pdf-hardening)

Integrator appends one entry per merged fix: loop id, commit, root cause, files.


## 04-scan-good-hidden-ocr — 260b7c25c3c8d51e37c5658ce1374786bba1950e
- Root cause: ingest.py:run treated a page as a scan only when a raster covered >85% of it (full_scan) or >=35% with text over it (large_partial_scan). A pocket-size scan placed at actual size on Letter (31% coverage) carrying an invisible OCR layer went down the native extract_layout path. The page raster stayed an "illustration", the hidden OCR text was read as native text, and the scan's own folios (y≈457/792) leaked as headings, paragraphs and number-only pages.
- Files: src/booktr/engine/ingest.py, tests/test_searchable_scans.py
- Behaviour change: new _hidden_ocr_scans() helper. When invisible (render mode 3) characters over rasters make up >=50% of a page's text, those rasters become scan_background whatever their size, so the page goes through OCR. Pages with mostly visible text keep their pictures as illustrations.

## 02-tiled-scan-per-line — 61a9fffe3fa2173d7cafe2cc28778898f3824497
- Root cause: ingest.run only tested single-raster coverage (>85% full_scan, >=35% large_partial_scan). A text-free page printed as many small rasters (grid bands or one strip per text line) never met either test, took the native path with 0 chars, kept every English strip as an "illustration", made page 1 a raster cover, and reported success. The 35% rule also swallowed a real 40% photo as scan_background.
- Files: src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_tiled_scans.py
- Behaviour change: new _scan_tiles(); on text-free pages, >=3 line-shaped strips (or adjoining tiles covering >=35%) become scan_background and the page is OCR'd, while a picture much larger than its sibling tiles stays a native illustration. EXTRACTION_VERSION 10 -> 11 (v9 all-scan migration accepts 10 or 11).
- Integration: conflict with 04's _hidden_ocr_scans resolved by keeping both (hidden-OCR check runs only on pages with text, tiles only on text-free pages).

## 01-tiled-raster-scan — 8d6c5a1034835ea4aa46f25b39ef35716095c884
- Root cause: (1) same single-raster coverage test as 02: "Microsoft Print to PDF" tiles jointly covering the page were never a scan; (2) publication.audit compared logical-order manuscript with visual-order PDFium text, so any multi-word Hebrew/Arabic output failed "Rendered PDF text differs"; (3) nothing rejected a book with zero body text, so a title-only book was reported done.
- Files: src/booktr/engine/ingest.py, src/booktr/engine/publication.py, src/booktr/engine/segment.py, src/booktr/engine/__init__.py, tests/test_tiled_scans.py, tests/test_translation_pipeline.py
- Behaviour change: _union_coverage(); rasters whose union covers >85% of a page are all scan_background (one OCR'd page). Audit compares non-RTL text in order and RTL letters as an order-free multiset. segment.run raises bad_pdf when no page yields any heading/paragraph/footnote.
- Integration: combined with 02 — union check runs first; _scan_tiles runs only on text-free pages that have no scan_background yet. Tests from both fixers merged into tests/test_tiled_scans.py.

## 06-rotated-pages — 2348c7774472daa40a67be0aa75be88e9c5c8d0c (+ 79daf0a5f79621a26cc7d190680a84ef3cc9c850)
- Root cause: (1) document extract_layout grouped glyphs by page-space baseline regardless of writing direction, so text drawn with a 90/180/270-degree CTM became one-letter lines (letter salad, 44 false chapters, false success); (2) ingest mixed PDFium user-space object bounds with displayed (/Rotate) page size/renders/pdfplumber chars, so /Rotate figures were exported sideways and a sideways-stored /Rotate 90 scan got 0.667 coverage and was reprinted as an English illustration.
- Files: src/booktr/engine/document.py, src/booktr/engine/ingest.py, tests/test_rotated_pages.py
- Behaviour change: extract_oriented_layout groups glyphs by direction and reads each group upright; _display_box maps user-space rects into the displayed frame and exported bitmaps are turned to match /Rotate. Integrator follow-up 79daf0a maps _hidden_ocr_scans char boxes through _display_box too, so 04's hidden-OCR check uses the same frame as raster bboxes.
- Case status: NOT marked FIXED. The stock harness mock (TRANSLATE -> "CZ: <English>") is rejected by validation.suspect_entries for any English digital book, so check.py fails at validation. With corpus/06-rotated-pages/local_run.py (pseudo-Czech mock) on the integ tip, check.py prints "OK: all rotated pages translated, no garbage, upright figure once". Needs a harness fix (scratchpad/harness/run_pdf.py HarnessApi.translate) before it can be gated.

## Markers
- FIXED added for 01-tiled-raster-scan, 02-tiled-scan-per-line, and 04-scan-good-hidden-ocr (04 was merged earlier but never marked; it passes on tip 79daf0a).

## 33-annotation-form-text — ca61997afffa6fbbcdcf9824ce2c57ad62c1eb2a
- Root cause: ingest.run read only the page content stream (pdfium get_text_bounded, pdfplumber chars; renders had no form environment), so FreeText (typewriter) annotations and filled AcroForm field values living in annotation appearance streams were never extracted or drawn; visible paragraphs were dropped with success reported, and annotation-only pages hit bad_pdf "No readable text". Latent: _vector_images used form-space bounds for paths nested in form XObjects.
- Files: src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_annotation_text.py
- Behaviour change: when FreeText/Widget annotations exist, a pdfium copy keeps only visible FreeText and text/combo/list fields, is flattened (FLAT_NORMALDISPLAY) and used for text, OCR renders, covers and crops (footnote links still resolved from the original); annotation boxes are excluded from vector-illustration export; nested path bounds mapped to page space; EXTRACTION_VERSION 11 -> 12 (v9 all-scan migration accepts 12 but refuses pages with FreeText/Widget annots).
- Integrated cleanly on 79daf0a; pytest 376 passed/24 skipped, smoke OK, case 33 OK, gate 4/4.

## 35-overprint-fake-bold — 58a69a058d138b48ba8d4cc7bd3dd4d06e469511
- Root cause: ingest.run passed raw pdfplumber chars into document.extract_oriented_layout/extract_layout; overprinted glyph copies (fake bold ~0.3 pt right, drop shadows ~1.5-2.2 pt right/down) were grouped onto one baseline by _lines, sorted by x0 and interleaved with no gap, producing letter salad ("CCChhhaaapppttteeerrr") that was translated and reported as success.
- Files: src/booktr/engine/document.py, tests/test_overprint.py
- Behaviour change: new document.without_overprints() runs at the top of extract_layout (so also every oriented group, in the upright frame); keeps the topmost copy and drops a same-text/same-size glyph on the same baseline within 0.6 advance or on a baseline within 0.3 em and one advance; genuine "ll"/"ee" and next-line repeats stay. EXTRACTION_VERSION unchanged.
- Integrated cleanly on ca61997; pytest 378 passed/24 skipped, smoke OK, case 35 OK, gate 5/5 (01, 02, 04, 06, 33).
- Harness note: regress.py's docstring advertises --gate but argparse rejects it; gate is the default, run without the flag.

## 34-hidden-text-tricks — b97d5d0ac025288a2da495000e456fa901640ac0
- Root cause: ingest.run fed pdfplumber chars (and the PDFium _simple_text fast path) into layout without visibility checks: pdfminer ignores optional-content state (/OC OFF layers), clip paths, and nothing filtered off-page, sub-point or white-on-paper glyphs, so a hidden German layer was merged into English lines (letter salad, false success) and white SEO keywords/clipped notes/off-page slugs became paragraphs.
- Files: src/booktr/engine/visibility.py (new), src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_hidden_text.py
- Behaviour change: visibility.reader_page() re-parses each page dropping glyphs/paths/images in hidden OC groups (BaseState, ON/OFF, OCMD policies, nested/forms), outside rectangular clips, off-page, sub-point, or white with no ink beneath (PDFium render); used for covers_text, narration and main native path; pdfium_text_may_hide() routes such pages off the _simple_text fast path; interpreter failure falls back to normal parse; EXTRACTION_VERSION 12 -> 13 (v9 all-scan migration accepts 13).
- Integrated cleanly on 58a69a0; pytest 379 passed/24 skipped, smoke OK, case 34 OK, gate 6/6 (01, 02, 04, 06, 33, 35).

## 36-dropcaps-letterspacing — 99b3aa4774449973afa9952b314806b3b6d9b949
- Root cause: in document.py, (1) _lines groups largest glyphs first, so a drop cap began its own line and its superscript clause (size < 0.85, within the vertical band) swallowed every body glyph inside the cap's tall box, merging body lines 1-3 into one x0-sorted letter salad that was translated and reported as success; (2) _line_text inserted a space at every gap > 0.08 em absolute, so Tc/TJ tracked text ("C H A P T E R  O N E", pull quotes) reached the translator as single letters, and a tracked running header never matched PDFium's margin key so without_running_margins kept it as a chapter on every page.
- Files: src/booktr/engine/document.py, tests/test_dropcaps_tracking.py
- Behaviour change: a single-glyph line no longer absorbs glyphs under half its size as superscripts; new _with_drop_caps prefixes a lone letter (>= 2x size, beside >= 2 top-aligned lines) to its first line at body size and re-aligns the beside-lines to the cap's x0; new _tracking(line) (lower-quartile letter gap above the old threshold) raises the word-gap threshold only for tracked lines, so untracked text is unchanged and tracked headers now match margin keys. EXTRACTION_VERSION unchanged.
- Integrated cleanly on b97d5d0; pytest 382 passed/24 skipped, smoke OK, case 36 OK, gate 7/7 (01, 02, 04, 06, 33, 34, 35).

## 37-already-czech — 25300fbc906014a2137332ec9f2fa9bb78e0b5a7
- Root cause: validation.suspect_entries flagged unchanged paragraphs as copied English when they shared two _ENGLISH_GRAMMAR words; Czech homographs (to, no, do, by, on) tripped it, and the "<2 distinctive English words" guard only applied when the book language was "unknown". A Czech or Czech/English parallel book sampled as "en" failed with an unfixable 'validation' error.
- Files: src/booktr/engine/validation.py, tests/test_fast_translation.py
- Behaviour: paragraphs with <2 distinctive English words and substantial accented prose (>=2 and >=15% non-ASCII words) are no longer flagged regardless of book label; English with names like "Dvořák" and English pasted into translations are still caught.
- Integrated cleanly on 99b3aa4; pytest 384 passed/24 skipped, smoke OK, case 37 OK, gate 8/8 (01, 02, 04, 06, 33, 34, 35, 36).

## 05-scan-garbage-hidden-ocr — e7553bcfc3c7502819c18f1336d02085c8afbf8a (cherry-pick of 1b4bbf4)
- Root cause: _hidden_ocr_scans (loop 04) only counted invisible (Tr 3) characters centred over a raster; a DPI-buggy OCR layer shrunk into the bottom-left margin never overlapped the 51%-of-page scan, and covers_text then rejected large_partial_scan (no text over the picture, text in the body band), so the garbage layer was translated as native prose, no OCR ran, the English scan rasters were reprinted as illustrations, and the job reported success.
- Files: src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_searchable_scans.py
- Behaviour change: if the aligned-layer rule does not match, a page whose non-space text is >= 90% invisible and whose rasters cover >= 25% of the page gets all rasters as scan_background (OCR'd from the image); pages with visible prose keep their pictures. EXTRACTION_VERSION 13 -> 14 (conflict resolved against 33/34: version comments kept, old-scan migration now accepts current v10-v14 and matches v9-v13 all-scan signatures; matches_old_scan still refuses annotation pages).
- Integrated with conflict resolution on 25300fb; pytest 386 passed/24 skipped, smoke OK, case 05 OK, gate 9/9 (01, 02, 04, 06, 33, 34, 35, 36, 37).

## 38-non-english-sources
- New commit: 6e78b2f (cherry-pick of b9e473e)
- Root cause: native text extraction never checked that the text made sense: legacy "Cyr" fonts (Cyrillic glyphs at cp1251 positions in a WinAnsi font) came out as cp1252 mojibake and went straight to TRANSLATE with success reported; TeX/OT1 spacing accents were not composed ("e´tude"); _join_lines did not re-join at Fraktur U+2E17 / U+2010 hyphens; A5 folios ~12 mm from the edge survived as paragraphs and became chapter headings.
- Files: src/booktr/engine/legacy_encoding.py (new), src/booktr/engine/document.py, src/booktr/engine/ingest.py, tests/test_non_english_sources.py
- Behaviour: legacy Cyrillic fonts are decoded per font as Windows-1251 (garbled text that cannot be decoded falls back to OCR), spacing accents merge into their letters, Fraktur/U+2010 hyphenation re-joins, and isolated body-size folios in the outer 10% band are dropped.

## 40-metadata-title-chaos
- New commit: 066a949471083645e16432491bd991854c6455e4 (cherry-pick of ba1fd45)
- Root cause: the book title came only from the file name (Job.from_pdf stores source_path.stem; segment.run passed it unchanged to build_book). Nothing checked for producer boilerplate or read Info /Title or XMP dc:title, so "Microsoft Word - Document1" became the title page, the output /Title and the output file name, and the printed page-1 title was pushed to page 2 as a plain paragraph (title_page_entries folds only when it equals book.title).
- Files: src/booktr/engine/segment.py, src/booktr/engine/__init__.py, tests/test_book_title.py
- Behaviour: new segment.book_title(job, pages); a placeholder file name (Microsoft Word - ..., Document1, Untitled-1, scan0001, IMG_..., hex/digit names) is replaced by a page-1 title line confirmed by metadata, else the largest such line, else a sane Info/XMP title, else the cleaned stem; titles are stripped of control/bidi/zero-width chars. Real stems (1984, Catch-22) are kept. Engine._migrate_text_cover accepts either the old or new title.
- Integrated cleanly on 6e78b2f; pytest 394 passed/24 skipped, smoke OK, case 40 OK, gate 11/11 (01, 02, 04, 05, 06, 33, 34, 35, 36, 37, 38).

## 03-ccitt-jbig2-scan — 5d106fa (cherry-pick of 41b9c00)
- Root cause: ingest.run only OCR'd rasters that looked like scans (>85%/>=35% coverage, hidden OCR layer, print-driver tiles); JBIG2/CCITT/MRC masks cropped to ink left sparse pages (title, copyright, dedication) of a text-free PDF below every threshold, so they kept English masks as "illustrations", page 1 became a raster cover, and the job reported success.
- Files: src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_bilevel_scans.py
- Behaviour change: new _has_text_layer(); in a PDF with no text layer every image page goes to OCR and its bilevel rasters / line-shaped strips (w >= 3h) become scan_background, other pictures stay illustrations. EXTRACTION_VERSION 14 -> 15 (conflict resolved: scanned_document computed after the FreeText flattening; migration tuple extended).

## 07-two-up-spreads — ab2b521 (cherry-pick of 85fc922)
- Root cause: two-up landscape sheets were read as one page, so left/right lines on shared baselines were joined, the folio pair became anchorless footnotes (bad_pdf after vision anchor repair), gutter shading was exported as an illustration and per-half running headers were not recognised.
- Files: src/booktr/engine/__init__.py, src/booktr/engine/document.py, src/booktr/engine/ingest.py, src/booktr/engine/segment.py, tests/test_two_up_spreads.py
- Behaviour change: document.spread_gutter + ingest._native_layout read each half separately (headers/folios stripped per half, fold-crossing paragraph joined, right half stacked below left); narrow full-height gradient/vector bands are not illustrations; _running_margins reads halves. EXTRACTION_VERSION 15 -> 16 (conflict resolved: kept 38's _isolated_folio and looks_garbled OCR fallback after _native_layout).

## 08-two-column-academic — 72ed16e (cherry-pick of a142f5d)
- Root cause: extract_layout grouped glyphs per baseline across the full page width, so justified two-column papers interleaved columns, column footnotes swallowed prose, wrapped titles became two chapters and side-switching folio headers escaped margin_key.
- Files: src/booktr/engine/document.py, src/booktr/engine/segment.py, src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_two_column_pages.py
- Behaviour change: _column_gutter/_column_lines read band by band, left column first; per-column note separators (y, x0, x1); paragraphs continue across the column break and full-width float captions; wrapped heading lines join (short labels stay separate); margin_key ignores folio at either end. EXTRACTION_VERSION 16 -> 17 (conflict resolved: loop keeps 07's opens_indented/indented_starts and 38's enumerate/_isolated_folio).

## 09-no-tounicode-font — 034a6e4 (cherry-pick of 94ca46c)
- Root cause: ingest.run trusted any extracted text; renumbered subset / Type3 / Identity-H fonts without /ToUnicode render as English but extract as letter salad, (cid:N) or control characters, which was translated with 0 OCR calls and reported as success.
- Files: src/booktr/engine/ingest.py, tests/test_undecodable_text.py
- Behaviour change: _opaque_font_names/_undecodable_text_layer route such pages (opaque fonts >= 50% of glyphs and >5% broken chars or letter-salad statistics) to OCR with empty source_text; native narration refused; pdfplumber page closed per page. No own version bump (covered by later bumps in this batch).

## 11-ligatures-hyphenation — 57bd3ac (cherry-pick of 2622ace)
- Root cause: _join_lines/segment page-turn joins ignored U+2010 line-end hyphens and compound breaks before capitals, ligature presentation forms U+FB00..FB06 were never expanded, and a raised 9pt folio (5.8% above the edge) survived and became a chapter heading.
- Files: src/booktr/engine/document.py, src/booktr/engine/segment.py, src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_ligatures_hyphenation.py
- Behaviour change: join_wrapped/ends_wrapped (also used for page-turn and footnote continuations) rejoin "-", U+2010, U+00AD (and 38's U+2E17 before lower case; U+2E17 before a capital still keeps "Hans⸗ Peter"); plain_text expands ligatures; extra raised-folio rule beside 38's _isolated_folio. EXTRACTION_VERSION 17 -> 18.

## 10-type3-fonts — 5f96d47 (cherry-pick of e417283)
- Root cause: pdfminer sizes Type3 glyphs by Tf alone (dvips Tf 1 + FontMatrix -> 0.24pt), collapsing extract_layout thresholds so every line became a paragraph; Ghostscript opaque-name Type3 pages without ToUnicode decoded to (cid:N)/control chars and were translated as native text.
- Files: src/booktr/engine/document.py, src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_type3_fonts.py (+ corpus/10-type3-fonts/check.py)
- Behaviour change: repair_type3_sizes inside extract_oriented_layout rescales mis-sized glyphs; undecodable_share >= 10% OR 09's _undecodable_text_layer (merged into one `undecodable` flag, both guarded by not full/large scan) sends the page to OCR with empty source_text; _simple_text refuses rows wider than 3 em per glyph. EXTRACTION_VERSION 18 -> 19.
- Batch integrated on 066a949 with conflict resolution; pytest 415 passed/24 skipped, smoke OK, cases 03/07/08/09/10/11 OK, gate 12/12 (01, 02, 04, 05, 06, 33, 34, 35, 36, 37, 38, 40).

## 12-rtl-embedded — af6aa5e (cherry-pick of 23cb418)
- Root cause: nothing handled bidi text. _simple_text used PDFium's own bidi-reordered/mirrored output for Hebrew/Arabic pages (English words around a quote reversed); on the glyph path pdfplumber chars sorted by x0 read RTL text in visual order (backwards); pdfminer ignores /ActualText so pointed Hebrew clusters came out doubled or (cid:N); publication.audit read the Czech output through PDFium reordering and falsely refused ordinary books with Hebrew/Arabic quotes ("Rendered PDF text differs").
- Files: src/booktr/engine/ingest.py, src/booktr/engine/document.py, src/booktr/engine/publication.py, src/booktr/engine/__init__.py, tests/test_rtl_text.py (+ corpus/12-rtl-embedded/check.py)
- Behaviour change: RTL pages skip _simple_text; ingest.with_actual_text (PDFium marks, blob accessor) replaces glyphs under single-baseline /ActualText spans and drops bidi controls (native + narration paths, RTL pages only); document.reading_order (run in _lines after drop caps, before 08's column split) attaches marks, inserts explicit gaps, reverses RTL runs keeping numbers/brackets; audit reads RTL pages via the same path. EXTRACTION_VERSION 19 -> 20 (conflict resolved: kept 07's _native_layout, 08's _column_gutter/_column_lines, 38's _with_composed_accents (runs before reading_order) and 09/10's undecodable/looks_garbled native gate; migration tuple extended).

## 13-polytonic-greek — 09b2f78 (cherry-pick of f8d0b4a)
- Root cause: (1) visibility.reader_page ignored /ActualText marked content, so LibreOffice/Word stacked-diacritic clusters (polytonic Greek, Latin macron+breve) came out as per-glyph codes with stray "`", "a", "d" and broken Greek, reported as success; (2) Typst prints a mark cluster with no precomposed glyph as base (with /ActualText) + mark whose ToUnicode is the whole cluster, PDFium reads it twice and publication._characters (dropping marks) saw "ōō" -> false "Rendered PDF text differs" refusal.
- Files: src/booktr/engine/visibility.py, src/booktr/engine/publication.py, src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_actual_text.py
- Behaviour change: reader_page merges the glyphs of an /ActualText span (inline or /Properties; UTF-16/PDFDoc/UTF-8) into one char when they share one matrix and baseline; audit's _single_clusters collapses an immediately repeated non-precomposable mark cluster symmetrically. EXTRACTION_VERSION 20 -> 21 (conflict resolved: version comments kept, migration tuple accepts v10-v21 and matches v9-v20 all-scan signatures). Coexists with 12's PDFium-based with_actual_text on RTL pages (already-merged chars are simply re-tagged).
- Batch integrated on 5f96d47 with conflict resolution; pytest 428 passed/24 skipped, smoke OK, cases 12/13 OK, gate 18/18 (01-11, 33-38, 40).

## 39-windows-filenames — 6b62498 (cherry-pick of 22e8f86)
- Root cause: book title came from the raw file stem (Job._from_source -> segment.book_title keeps any non-boilerplate stem verbatim), so Windows download names ("The_Lighthouse_..._%5BEbook%5D_..._LIGHTH~1", "- Copy (2)") became book['title']; their underscore-joined English function words tripped validation.suspect_entries (unfixable 'validation' error) or printed filename junk on the title page and /Title; title_page_entries folded the printed title only on exact match, so a straight apostrophe gave two title pages.
- Files: src/booktr/engine/segment.py, tests/test_windows_filenames.py
- Behaviour change: new filename_title cleans stems (NFC, %XX unescape, underscores->spaces, clean_title, strips Copy/kopie/(N)/[N]/8.3 ~N tails) and _names_title matches loosely; book_title prefers the largest printed page-1 title when the cleaned name contains it, bare 8.3 short names take the placeholder path (metadata-confirmed printed title > largest printed line > metadata > cleaned name); placeholder detection also uses the cleaned name.
- Integrated cleanly on 09b2f78; pytest 443 passed/24 skipped, smoke OK, case 39 OK, gate 20/20.

## 14-cjk-vertical — bf2e65f (cherry-pick of a84270c)
- Root cause: vertical (Identity-V, WMode 1) Japanese glyphs keep an upright text matrix, so text_orientation returned 0 and _lines grouped them by page baseline: every vertical block became rows of one glyph per column, each 14-22pt row passed the heading test (29 chapters, 30-page output), and largest-size-first line building pulled neighbouring 11pt English into those CJK rows (letter salad with stray kanji), reported as success.
- Files: src/booktr/engine/document.py, src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_vertical_cjk.py
- Behaviour change: vertical_writing (upright glyph with negative advance) is split off in extract_oriented_layout; _vertical_blocks drops ruby, reads columns top-to-bottom right-to-left (text frame quarter 3), joins same-size neighbouring columns into non-heading paragraphs placed before the first overlapping paragraph below (else after the page text); join_wrapped joins CJK-CJK wraps without a space. EXTRACTION_VERSION 21 -> 22 (conflict resolved against 12/13's v20/v21: comments kept, migration tuple accepts v10-v22 and matches v9-v21 all-scan signatures).
- Integrated on 6b62498 with conflict resolution; pytest 445 passed/24 skipped, smoke OK, case 14 OK, gate 21/21.

## 15-weird-codepoints — 8fbec74 (cherry-pick of a7dea74)
- Root cause: ingest copied each glyph's text verbatim, so symbol-flagged fonts (U+F020-F0FF private-use, treated as nonlinguistic so never translated and printed as unbreakable hex tofu), Word Symbol/Wingdings bullets (U+F0B7/F0FC), cp1252 C1 quotes/dashes (U+0091-0096), and NUL/ESC blank glyphs (not isspace, so no word space) reached Typst; _lines sorted by x0 alone so a zero-advance ZWJ landed after the next emoji; nothing stripped leftover PUA/control text before Typst.
- Files: src/booktr/engine/codepoints.py (new), src/booktr/engine/document.py, src/booktr/engine/ingest.py, src/booktr/engine/typeset.py, src/booktr/engine/__init__.py, tests/test_weird_codepoints.py
- Behaviour change: readable_glyphs decodes per-font U+F0xx word runs as cp1252 (never for Symbol/Wingdings/Webdings/Dingbats-named fonts), maps known Word bullets/check boxes to Unicode, decodes C1 as cp1252, drops C0/BOM/noncharacters/surrogates (blank control glyph keeps its gap -> word space) and unmapped PUA; undecodable_share counts unmapped PUA so all-symbol pages go to OCR; _simple_text defers PUA/control pages to the glyph reader; _lines breaks x0 ties by content order; escape_typst strips residual control/PUA/noncharacters. EXTRACTION_VERSION 22 -> 23 (migration tuple accepts v10-v23, matches v9-v22 all-scan signatures).
- Integrated cleanly on bf2e65f; pytest 450 passed/24 skipped, smoke OK, case 15 OK, gate 22/22.

## 41-outline-chaos — b29bbd3 (cherry-pick of 9652f7f) + 76f6257 (integrator: EXTRACTION_VERSION 23 -> 24)
- Root cause: (1) pdfplumber page.annots recursed forever on link actions/destinations cycling into the /Outlines tree (/Parent,/Prev,/Next), raising MalformedPDFException inside ingest.run so a readable book was refused as bad_pdf (publication._check_notes shares the path); (2) extract_layout took body_size as the most common glyph size by characters, so on heading-dense FAQ pages the 14pt two-line questions became "body", headings were lost and numbered 11pt answers in the lower page matched _NOTE_START as anchorless footnotes -> OCR_ANCHORS fallback -> bad_pdf; (3) render_typ emitted every chapter heading as level-1 '=' and book.typ page-breaks before each, so a heading-per-paragraph manual printed a page per heading (64 pages for 12).
- Files: src/booktr/engine/ingest.py, src/booktr/engine/document.py, src/booktr/engine/typeset.py, src/booktr/assets/book.typ, src/booktr/engine/__init__.py (integrator), tests/test_outline_chaos.py
- Behaviour change: _page_annots falls back to per-key resolution dropping only unresolvable (cyclic) keys, and note-link matching skips /XYZ dests with null coordinates; _prose_size picks the smaller full-line size when the modal size only appears in short alternating runs (>=1.24x larger); heading-dense books (>=6 headed chapters, median section <1500 chars) emit '==' headings (centred bold, sticky, no page break) except after long/illustrated sections; ordinary books unchanged. Integrator bumped EXTRACTION_VERSION 23 -> 24 (native-only; migration tuple accepts v10-v24, matches v9-v23 all-scan signatures) so cached v23 extractions with wrong headings are rebuilt.
- Integrated cleanly on 8fbec74; pytest 454 passed/24 skipped, smoke OK, case 41 OK (12 pages), gate 24/24.

## 16-encrypted-user-password — d864439 (cherry-pick of 70ddded)
- Root cause: ingest.run (and errors.categorize for PdfiumError) mapped every open failure, including PDFium FPDF_ERR_PASSWORD/FPDF_ERR_SECURITY (4/5) and pdfminer PDFPasswordIncorrect, to generic bad_pdf, so a password-locked book looked corrupt; Engine.run left refused jobs in status 'running', so state.list_unfinished re-offered them on every app start.
- Files: src/booktr/engine/__init__.py, src/booktr/engine/ingest.py, src/booktr/errors.py, src/booktr/strings_cs.py, tests/test_encrypted_pdf.py
- Behaviour change: new error code 'encrypted' (Czech "locked with a password, save it without the password" message, PICK_OTHER) via ingest._open_error / errors.PDFIUM_LOCKED; BookTrError.permanent (encrypted, not-a-PDF, no pages) makes Engine._refuse set job status 'refused' so it is not resumed; transient errors stay resumable; PDFium doc closed if pdfplumber open fails.
- Integrated cleanly on 76f6257; pytest 458 passed/24 skipped, smoke OK, case 16 OK, gate 24/24.

## 42-footnote-edge — e186eed (cherry-pick of 583e6f0)
- Root cause: (1) document.note_separators kept only rules <70% page width (dropping Word's text-wide continuation separator) and ingest passed only pl_page.lines, never rects (missing pdfTeX's filled \footnoterule), so continued notes fell into body prose and were spliced into the page-turn paragraph; (2) _NOTE_START symbol class lacked ‖ ¶ #, so those notes merged into the previous note and markers stayed glued to words; (3) Word end-of-document endnotes (raised i/ii/iii markers on earlier pages) were read as a continuation of the previous page's last footnote, and the raised markers fell through _line_text as letters glued to words ("sound.i").
- Files: src/booktr/engine/document.py, src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_footnote_edges.py
- Behaviour change: text-wide rules (70-95% width, lower half, previous note unterminated) open a note continuation only; ingest._thin_rules feeds filled hairline rects as rules; ‖ ¶ (and doubled ** ††) and '# ' accepted as note labels; raised markers with no note on their page become [[REF:label]], linked by ingest._link_endnotes to the next uncited note with that label on the same/later page (unlinked ones printed back as before); EXTRACTION_VERSION 24 -> 25 with migration tuple extended.
- Integrated cleanly on d864439; pytest 461 passed/24 skipped, smoke OK, case 42 OK, gate 25/25.

## 43-image-caption-edge — 318bf24 (cherry-pick of e794c02)
- Root cause: ingest decided a raster was a scan from its size/position, not from whether visible text was painted over it: _extract_images marked any raster >85% of the page as scan_background (full_scan -> OCR), so an Afterword over a full-page parchment JPEG and a full-page plate with a native caption became OCR'd scans (prose/caption replaced, plate never printed); the large_partial_scan/covers_text check counted any char inside a >=35% raster as scan evidence (map with live labels -> whole page scanned); faint pictures under body text (Word watermarks) became illustrations on every page.
- Files: src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_pictures_under_text.py
- Behaviour change: new _painted_text walks PDFium objects in paint order (incl. form XObjects) counting visible-over/hidden/beside glyphs per raster; rasters >=35% with no hidden text and >=100 visible chars over them (page-sized or with prose beside), or a lone page-sized plate with >=10 native caption chars beside, are settled illustrations (no OCR); covers_text ignores visible labels over a figure when native prose is beside it; _faint() washed-out pictures under prose become scan_background (not reproduced), and byte-identical copies at the same position on other digital pages too. Scans with hidden/underneath OCR layers, no text, or only a short title still OCR.
- Conflict with 42-footnote-edge (both bumped EXTRACTION_VERSION 24 -> 25 and edited the run() post-pass loop): resolved as EXTRACTION_VERSION 26 (25 = notes, 26 = pictures under text), all-scan migration tuple accepts v10-v26 and matches v9-v25 signatures; post-pass keeps `changed = index in linked` from _link_endnotes plus the watermark re-marking.
- Integrated on e186eed; pytest 463 passed/24 skipped, smoke OK, case 43 OK, gate 26/26.

## 17-owner-restricted — 5565e12 (cherry-pick of b70a0af)
- Root cause: (1) ingest handed the encrypted original to pdfplumber/pdfminer, which AES-decrypts clear-text strings added by encryption-ignoring incremental updates: strings <16 bytes ("(Margaret Ross)" in a new Info dict) raise ValueError "Invalid IV size" (bad_pdf at open, or an uncategorized 'unknown' error from lazy page.annots on a clear link /Contents), longer ones decrypt to garbage; (2) document.extract_layout only joined a heading line onto the heading above when that one had >=4 words, so a 3-word wrapped title ("The Lighthouse Keeper's" / "Daughter") became two chapter headings (also for unencrypted files).
- Files: src/booktr/engine/ingest.py, src/booktr/engine/document.py, tests/test_owner_restricted_pdf.py
- Behaviour change: encrypted sources (FPDF_GetSecurityHandlerRevision != -1) are saved once by PDFium with FPDF_REMOVE_SECURITY into an in-memory decrypted copy used by PDFium, pdfplumber and _flatten_text_annotations (falls back to the original with a warning; unencrypted path unchanged); a same-size heading line with >=2 words now absorbs the next line when neither is a chapter label/number (_HEADING_LABEL) and the next line's first word would not have fitted on the line above (_wrapped_title, frame = widest line, >=70% page width). EXTRACTION_VERSION not bumped (stays 26).
- Integrated cleanly on 318bf24; pytest 467 passed/24 skipped, smoke OK, case 17 OK, gate 27/27.

## 19-not-really-pdf — 0a32ef6 (cherry-pick of 978d0fa)
- Root cause: Job._from_source copied the user's file to source.pdf byte for byte; a PDF with >1 KB of junk (PHP warning HTML) before %PDF- falls outside PDFium's 1024-byte header search, so ingest's pdfium.PdfDocument raised FPDF_ERR_FORMAT and _open_error made it a permanent bad_pdf refusal although the full book follows the junk.
- Files: src/booktr/state.py, tests/test_junk_before_header.py
- Behaviour change: for PDFs, a '%PDF-<digit>' header found within the first 64 KB but not at offset 0 makes source.pdf a copy starting at the header (idempotency/verification against the stripped bytes' SHA-1; job folder still keyed by the picked file's SHA-1); clean PDFs copied unchanged; HTML/DOCX/empty files still get the permanent bad_pdf refusal.
- Integrated cleanly on 5565e12; validated together with 18 below.

## 18-corrupt-xref — b85cd70 (cherry-pick of dac0de3, integrator conflict resolution)
- Root cause: ingest.run opened PDFium and pdfplumber on the same raw bytes assuming page-for-page agreement; with damaged xref data PDFium rebuilds it like viewers, while pdfminer trusts stale offsets (title/illustrated pages read empty, false success) or uses PDFXRefFallback keeping the first object definition (6 vs 7 pages, wrong text pairing, IndexError reported as 'unknown', job left 'running').
- Files: src/booktr/engine/ingest.py, src/booktr/engine/__init__.py, tests/test_damaged_xref.py
- Behaviour change: ingest._xref_damaged (PDFXRefFallback, in-file xref offsets not at their "N G obj" header, or page-count mismatch) switches both readers and _flatten_text_annotations to PDFium's saved repaired copy; any remaining reader page-count mismatch is a permanent bad_pdf refusal.
- Conflict with 17-owner-restricted (both rewrote the reader-opening block of ingest.run) and 42/43 (EXTRACTION_VERSION): decrypt first; xref check runs only when the source is still the on-disk file (the decrypted copy is already a PDFium save with a fresh xref table); EXTRACTION_VERSION 26 -> 27, all-scan migration tuple accepts v10-v27 and matches v9-v26 signatures.
- Validated tip b85cd70: pytest 478 passed/24 skipped, smoke OK, cases 18 and 19 OK, gate 28/28.
