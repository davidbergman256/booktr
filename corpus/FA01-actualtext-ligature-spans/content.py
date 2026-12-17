"""Text of the synthetic book: English prose with fi/fl/ffi ligature words,
Sanskrit terms in Devanagari (conjunct clusters) and one Sufi chapter with
Arabic phrases (contextual / lam-alef forms)."""

TITLE = "The Breath and the Word"
SUBTITLE = "Notes on Practice from the Himalaya to Konya"
AUTHOR = "Margaret Fifield"

CHAPTERS = [
    ("Chapter One: The Field of Breath", [
        "The first teachers of yoga did not write manuals. They offered a practice, and the practice was "
        "the breath. In the classical texts the discipline of breathing is called prāṇāyāma (प्राणायाम), "
        "a word that fuses the life force with its restraint, and the student who wished to master it was "
        "asked first to sit still, efficiently and without fuss, for an hour before dawn.",
        "Patanjali names the body itself a field, kṣetra (क्षेत्र), and the knower of the field the one who "
        "watches without grasping. The difficulty, he suggests, is not in the effort but in the affliction "
        "of restless attention, which flits from thought to thought like a firefly in a dark office.",
        "Faith, śraddhā (श्रद्धा), is listed before effort, and knowledge, jñāna (ज्ञान), only after both. "
        "The sequence is deliberate. A student who demands proof before practice will never find the "
        "flow that the practice offers; the proof is in the fifth or the fiftieth morning, not the first.",
        "The pairs of opposites, dvandva (द्वन्द्व), heat and cold, praise and blame, are not abolished by "
        "this discipline. They are survived. The teacher in Rishikesh who first showed me the breath "
        "laughed at my difficulty and said that the flame flickers only until it forgets the wind.",
        "Self-study, svādhyāya (स्वाध्याय), closes the list of observances. It means reading, but it also "
        "means reflection on what was read, and the most affluent library is worthless to the reader "
        "who will not sit with a single sentence until it opens like a flower.",
    ]),
    ("Chapter Two: The Remembrance", [
        "Eleven years later I found the same instruction in a very different room. The dervishes of Konya "
        "begin their gathering with the words بسم الله الرحمن الرحيم and then fall silent, and the silence "
        "is not empty but filled with the breath, counted and offered as remembrance.",
        "Remembrance, dhikr (ذِكْر), is the Sufi name for the practice. A single phrase, لا إله إلا الله, is "
        "repeated until the tongue falls quiet and the heart continues alone. My first sheikh insisted that "
        "the phrase was not a spell but a reflection: the repetition polishes the mirror.",
        "Trust, tawakkul (تَوَكُّل), is the station that follows. It is not passivity. The finest "
        "description I know is the proverb of the camel: trust in God, but tie your camel first. "
        "The affirmation and the effort are one gesture, and the efficient student learns both at once.",
        "What the two traditions share is less a doctrine than a posture. Both ask the student to stay "
        "in the difficult place, to breathe there, and to find that the field, the flame and the mirror "
        "were never separate from the one who looks.",
    ]),
]


def units():
    out = [TITLE, SUBTITLE, AUTHOR]
    for h, ps in CHAPTERS:
        out += [h] + ps
    return out
