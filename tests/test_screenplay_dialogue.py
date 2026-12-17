"""Screenplay and stage-play layout (corpus 29-screenplay-dialogue).

A shooting script centres each CHARACTER cue above a narrow dialogue column
at normal leading, sets two simultaneous speeches side by side (dual
dialogue), carries a speech over a page turn with "(MORE)" / "NAME (CONT'D)",
cuts scenes with "(CONTINUED)" / "N CONTINUED: N", prints page numbers as
"2." top right and revision asterisks in the right margin. BookTr ran the cue
into the speech ("MARTA Is this the last crossing"), interleaved the dual
dialogue row by row, printed the pagination as headings that tore the speech
apart and read the asterisks mid-sentence. Fixtures are hand-written PDF
bytes in Courier, as screenwriting software exports them.
"""
from booktr.engine import ingest
from booktr.engine.segment import build_book

WIDTH, HEIGHT = 612.0, 792.0
CW = 7.2  # Courier 12 pt advance


def _text(x: float, top: float, text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"BT /F1 12 Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (x, HEIGHT - top - 10, escaped.encode("latin-1"))


def _centred(top: float, text: str) -> bytes:
    return _text((WIDTH - len(text) * CW) / 2, top, text)


def _pdf(pages: list[bytes]) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (WIDTH, HEIGHT, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _script() -> bytes:
    title = (_centred(300, "THE LAST FERRY") + _centred(336, "Written by") + _centred(360, "Hana Novak")
             + b"".join(_text(108, 632 + 12 * n, line) for n, line in enumerate(
                 ["Shooting Script - Blue Revision", "Lighthouse Pictures", "14 Quay Street, Leith",
                  "+44 131 555 0199"])))
    one = bytearray()
    one += _text(108, 62, "EXT. HARBOUR FERRY TERMINAL - NIGHT")
    for n, line in enumerate(["Rain needles the floodlights. A single ferry, the ST. AGNES,",
                              "idles against the pier, her engines coughing grey smoke into",
                              "the dark."]):
        one += _text(108, 86 + 12 * n, line)
    one += _text(564, 110, "*")  # revision mark beside "the dark."
    one += _text(266, 134, "MARTA")
    for n, line in enumerate(["Is this the last crossing tonight?", "I was told there would be one more",
                              "after midnight, but the timetable", "has been torn down."]):
        one += _text(180, 146 + 12 * n, line)
    one += _text(564, 170, "*")
    # Dual dialogue: two speeches side by side under their cues.
    one += _text(168, 218, "MARTA") + _text(384, 218, "OLD CAPTAIN")
    left = ["You never wrote. Not one", "letter in all those", "years, not even when my", "father died."]
    right = ["I wrote every week. Your", "mother burned them", "before you could read a", "single line."]
    for n, (a, b) in enumerate(zip(left, right)):
        one += _text(108, 230 + 12 * n, a) + _text(324, 230 + 12 * n, b)
    one += _text(108, 290, "Silence. The engines shudder.")
    one += _text(266, 314, "OLD CAPTAIN")
    for n, line in enumerate(["She came to the harbour the morning", "you left. I believed her, and I",
                              "sailed"]):
        one += _text(180, 326 + 12 * n, line)
    one += _text(266, 362, "(MORE)") + _text(461, 374, "(CONTINUED)")
    two = bytearray()
    two += _text(526, 26, "2.") + _text(72, 62, "1 CONTINUED: 1")
    two += _text(266, 86, "OLD CAPTAIN (CONT'D)")
    for n, line in enumerate(["south that same week and did not", "come back for eleven years."]):
        two += _text(180, 98 + 12 * n, line)
    two += _text(108, 134, "Marta sits heavily on a bench.")
    return _pdf([title, bytes(one), bytes(two)])


def test_script_reads_as_who_says_what(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_script())

    pages = ingest.run(fake_engine)
    book = build_book(pages, "The Last Ferry", "en")

    assert fake_engine.api.call_count("OCR") == 0
    units = []
    for chapter in book["chapters"]:
        if chapter["heading"]:
            units.append(chapter["heading"])
        units.extend(paragraph["text"] for paragraph in chapter["paragraphs"])
    assert units[:5] == ["THE LAST FERRY", "Written by", "Hana Novak", "Shooting Script - Blue Revision",
                         "Lighthouse Pictures"], units
    assert units[5:7] == ["14 Quay Street, Leith", "+44 131 555 0199"], units
    rest = units[7:]
    # Each cue on its own, each speech whole; no revision asterisks.
    assert rest[rest.index("EXT. HARBOUR FERRY TERMINAL - NIGHT") + 1] == (
        "Rain needles the floodlights. A single ferry, the ST. AGNES, idles against the pier, "
        "her engines coughing grey smoke into the dark.")
    marta = rest.index("MARTA")
    assert rest[marta + 1] == ("Is this the last crossing tonight? I was told there would be one more "
                               "after midnight, but the timetable has been torn down.")
    # Dual dialogue: one speech after the other, never interleaved.
    dual = rest.index("MARTA", marta + 1)
    assert rest[dual:dual + 4] == [
        "MARTA", "You never wrote. Not one letter in all those years, not even when my father died.",
        "OLD CAPTAIN", "I wrote every week. Your mother burned them before you could read a single line."]
    # The speech carried over the page turn is one paragraph under its cue;
    # (MORE), (CONTINUED), "1 CONTINUED: 1", "2." and the repeated cue are gone.
    assert rest[dual + 4:] == [
        "Silence. The engines shudder.", "OLD CAPTAIN",
        "She came to the harbour the morning you left. I believed her, and I sailed south that same "
        "week and did not come back for eleven years.",
        "Marta sits heavily on a bench."], rest
    assert not any("*" in unit for unit in units), units


def test_continued_cue_without_more_keeps_the_speaker(fake_engine):
    # A "NAME (CONT'D)" cue opening a page after an action paragraph is the
    # speaker's cue (he speaks again after the action), not pagination.
    one = _text(108, 62, "The captain lights his pipe.") + _text(108, 74, "Gulls cry above the deck.")
    two = (_text(266, 62, "OLD CAPTAIN (CONT'D)") + _text(180, 74, "Nowhere. It comes back.")
           + _text(108, 98, "Marta smiles."))
    fake_engine.job.source_pdf.write_bytes(_pdf([one, two]))

    pages = ingest.run(fake_engine)
    book = build_book(pages, "Scene", "en")

    units = []
    for chapter in book["chapters"]:
        if chapter["heading"]:
            units.append(chapter["heading"])
        units.extend(paragraph["text"] for paragraph in chapter["paragraphs"])
    assert "OLD CAPTAIN (CONT'D)" in units, units
    assert "Nowhere. It comes back." in units, units


def test_ragged_prose_is_not_split_at_line_ends(fake_engine):
    # Ragged-right prose ends each line only because the next word does not
    # fit: the paragraph stays whole.
    lines = ["The ferry left the harbour at seven and the gulls",
             "followed it out past the breakwater into the grey",
             "morning water. Nora stood at the rail and watched",
             "the town grow small until only the church tower",
             "showed above the roofs of the harbour."]
    content = b"".join(_text(108, 100 + 14 * n, line) for n, line in enumerate(lines))
    fake_engine.job.source_pdf.write_bytes(_pdf([content]))

    pages = ingest.run(fake_engine)

    assert [block["text"] for block in pages[0]["blocks"]] == [" ".join(lines)]
