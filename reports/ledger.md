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
