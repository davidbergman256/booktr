"""Content for a Classics commentary: English prose, long polytonic Greek
block quotations, and Latin verse with macrons. Greek is stored here in NFC;
the generator decides how it is encoded (NFD for the niche)."""

TITLE = "Wrath and Return: A Reader's Commentary on the Proems of Homer and Virgil"

ILIAD = [
    "μῆνιν ἄειδε θεὰ Πηληϊάδεω Ἀχιλῆος",
    "οὐλομένην, ἣ μυρί᾽ Ἀχαιοῖς ἄλγε᾽ ἔθηκε,",
    "πολλὰς δ᾽ ἰφθίμους ψυχὰς Ἄϊδι προΐαψεν",
    "ἡρώων, αὐτοὺς δὲ ἑλώρια τεῦχε κύνεσσιν",
    "οἰωνοῖσί τε πᾶσι, Διὸς δ᾽ ἐτελείετο βουλή,",
    "ἐξ οὗ δὴ τὰ πρῶτα διαστήτην ἐρίσαντε",
    "Ἀτρεΐδης τε ἄναξ ἀνδρῶν καὶ δῖος Ἀχιλλεύς.",
]
ODYSSEY = [
    "ἄνδρα μοι ἔννεπε, Μοῦσα, πολύτροπον, ὃς μάλα πολλὰ",
    "πλάγχθη, ἐπεὶ Τροίης ἱερὸν πτολίεθρον ἔπερσεν·",
    "πολλῶν δ᾽ ἀνθρώπων ἴδεν ἄστεα καὶ νόον ἔγνω,",
    "πολλὰ δ᾽ ὅ γ᾽ ἐν πόντῳ πάθεν ἄλγεα ὃν κατὰ θυμόν,",
    "ἀρνύμενος ἥν τε ψυχὴν καὶ νόστον ἑταίρων.",
]
AENEID = [
    "Arma virumque canō, Trōiae quī prīmus ab ōrīs",
    "Ītaliam, fātō profugus, Lāvīniaque vēnit",
    "lītora, multum ille et terrīs iactātus et altō",
    "vī superum saevae memorem Iūnōnis ob īram.",
]

# Each item: ("h", heading) | ("p", English paragraph) | ("g", verse lines) | ("l", Latin verse)
BODY = [
    ("h", "Chapter One: The First Word of the Iliad"),
    ("p", "Every reader of Homer begins with the same seven lines, and every commentator has felt the "
          "weight of their first word. The poem does not open with a hero, a city or a war, but with an "
          "emotion, and the grammar of the sentence makes that emotion the object of the singer's request. "
          "We print the proem in full before discussing it line by line."),
    ("g", ILIAD),
    ("p", "The accusative μῆνιν stands first and unqualified. It is not ordinary anger: in early epic the "
          "noun is used of gods and of Achilles alone, and the poet asks the goddess, θεά, to sing it rather "
          "than to tell it. The patronymic Πηληϊάδεω, with its synizesis of the final syllables, fills the "
          "line and delays the name Ἀχιλῆος to the very end, where it lands with the full weight of the verse."),
    ("p", "Notice how the relative clause in the second line, ἣ μυρί᾽ Ἀχαιοῖς ἄλγε᾽ ἔθηκε, turns the "
          "emotion into an agent. The wrath itself sets countless pains upon the Achaeans; the elided "
          "vowels marked by the apostrophe are a reminder that the text was made to be heard, and that "
          "the reader should run the words together exactly as the singer did."),
    ("p", "Students who have learned their accents from a grammar will find that the breathings and "
          "circumflexes in the third and fourth lines repay close attention. The rough breathing of ἡρώων "
          "and ἑλώρια, the smooth breathing of αὐτούς, and the diaeresis in προΐαψεν each change how the "
          "word is pronounced and, in the last case, how the line scans."),
    ("h", "Chapter Two: The Man of Many Turns"),
    ("p", "The Odyssey answers the Iliad with a deliberate echo. Where the earlier poem began with an "
          "emotion, the later one begins with a man, and the epithet that follows him has been argued "
          "over for as long as the poem has been read. Here are the first five lines."),
    ("g", ODYSSEY),
    ("p", "The adjective πολύτροπον can mean a man of many turns of mind or a man much turned about by "
          "the sea, and the ambiguity is surely intended. The iota subscript in πόντῳ is easy to miss in a "
          "small edition, yet it marks the dative and tells us that the sufferings happened on the deep "
          "rather than to it. Readers who learned Greek from older books may see the same letter written "
          "beside the omega instead of beneath it."),
    ("p", "The final line names the purpose of all this wandering: ἀρνύμενος ἥν τε ψυχὴν καὶ νόστον "
          "ἑταίρων, striving to win his own life and the return of his companions. The word νόστος gives "
          "its name to a whole family of lost poems about the homecomings of the Greek heroes after Troy."),
    ("h", "Chapter Three: Virgil Rewrites Homer"),
    ("p", "Virgil knew both proems by heart and compressed them into a single sentence. The Aeneid opens "
          "with arms, which recall the battles of the Iliad, and a man, which recalls the wanderer of the "
          "Odyssey. We print the Latin with the long vowels marked, as many school editions do, so that "
          "the reader can hear the quantities of the hexameter."),
    ("l", AENEID),
    ("p", "The marked vowels in canō, Trōiae and prīmus are not decoration. Latin verse is built from long "
          "and short syllables, and a student who reads Ītaliam with a long first vowel has already "
          "noticed one of the licences that Virgil allows himself with proper names. The anger of Juno, "
          "Iūnōnis ob īram, closes the opening sentence just as μῆνιν opened the Iliad, and the echo is "
          "the best evidence we have that Virgil wanted his readers to hear Homer underneath his own voice."),
    ("p", "A careful reader should therefore keep both languages in view at once. The commentary that "
          "follows quotes the Greek and the Latin side by side whenever a phrase in one poem answers a "
          "phrase in the other, and it never translates a quotation without printing the original first."),
]

# Scansion: the first lines again with every vowel quantity marked (macron for
# long, breve for short) on top of breathings and accents, as school
# commentaries print them. Most of these stacks have no precomposed form.
M, B = "\u0304", "\u0306"


def quantities(text):
    """'ι^' -> iota with breve, 'α_' -> alpha with macron, stacked under the accent (NFD)."""
    import unicodedata
    out = []
    for ch in text:
        if ch in "^_" and out:
            base = unicodedata.normalize("NFD", out.pop())
            out.append(base[0] + (B if ch == "^" else M) + base[1:])
        else:
            out.append(ch)
    return "".join(out)


SCANNED_ILIAD = [quantities(line) for line in (
    "μῆνι^ν ἄ^ειδε θεὰ_ Πηληϊ^ά_δεω Ἀ^χι^λῆος",
    "οὐλομένην, ἣ μυ_ρί^᾽ Ἀ^χαιοῖς ἄ^λγε᾽ ἔθηκε,",
    "πολλὰ^ς δ᾽ ἰ_φθίμους ψυ_χὰ_ς Ἄ_ϊ^δι προΐ^α^ψεν",
)]
SCANNED_AENEID = [
    "Ărmă vĭrūmquĕ cănō, Trō̆|iāe quī prīmŭs ăb ōrīs",
    "Ītălĭ|ām, fā|tō prŏfŭ|gūs, Lā|vīnĭăquĕ | vēnĭt",
]
BODY[3:3] = [("p", "Before going further it is worth scanning the first two lines aloud. In the version "
                   "below every long vowel carries a macron and every short vowel a breve, printed above "
                   "the breathing and accent exactly as the singer would have held or clipped each syllable."),
             ("g", SCANNED_ILIAD)]
BODY[-2:-2] = [("p", "The same exercise for Virgil shows how often a Latin vowel that looks short is long by "
                     "position. Vertical bars mark the feet; the macrons and breves mark quantity."),
               ("l", SCANNED_AENEID)]
