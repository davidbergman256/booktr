# Real PDF regression set

These are historical observations from December 2026. See the [Windows handoff](../windows-handoff.md) for later fixes. Original public URLs were recorded at test time and can change. Verify the SHA-256 before comparing results. Obtain files only where permitted. Page numbers refer to PDF positions. No PDFs or translations are included.

## Mixed layout · e5ea1d4

### 01 · [Grumman service bulletin](https://raw.githubusercontent.com/pdfminer/pdfminer.six/master/samples/nonfree/175.pdf)

Readable in spot checks · 2 pages · Typewritten parts list and symbol notes

All six parts rows remain in a grid, including AN380-4-8 and MS24665-353. The two marked quantities link to the same translated note. At 20 pt the table and note move together to page 2. Check the faint company letterhead on source page 1.

SHA-256 `5492c01fd472a7b5b35fb03bc20b2afeb136722193e1c78fbceb84f0c84f5643`

### 02 · [BLEU research paper](https://aclanthology.org/P02-1040.pdf)

Readable in spot checks · 8 pages · Two columns and captions above charts

All seven plots and eight notes passed the PDF audit. Figures 3 and 4 now appear with the matching plots on page 10, followed by Figures 5 and 6 on page 11. The two tables remain grids. Axis labels inside cropped charts stay in English.

SHA-256 `c0ee6aedcb674da26a640578ead33f66eb5bec87daa2656d4f845da37e096997`

### 03 · [What Vusi’s sister said](https://storybookscanada.ca/pdf/en/en-0291_vusi.pdf)

Readable in spot checks · 15 pages · Cover lettering and illustrated dialogue

The original cover is followed by the Czech title and the story on the same page. The filename page is gone. The PDF contains all 13 story illustrations, the cover and two credits graphics.

SHA-256 `d3a3c0dceddc3815b4c7e7cf587c88b3c9edd429b04ecb673cc653902026fb40`

### 04 · [Einstein on mass and energy](https://www.fourmilab.ch/etexts/einstein/E_mc2/e_mc2.pdf)

Needs review · 3 pages · Displayed formulas and inline units

The mass-change sentence no longer adds erg after the expression. Standalone equations were copied from the transcription and the note is linked. Fractions use linear Unicode notation. Check the scope of denominators against the print before using the mathematics.

SHA-256 `f050c1f352803141fc2535984613bffd28afdeec627f0aa1d059eeaff209ce5b`

### 05 · [Fort Vancouver](https://www.nps.gov/fova/planyourvisit/upload/FOVA_July9_RevisedFinal-accessible.pdf)

Needs review · 2 pages · Foldout poster with text over artwork

Both source pages now export, with 21 crops and 20 attached captions. This is a reading copy of a poster. Some credits force the corresponding artwork far from its original location, including the opening panorama on page 5. Some source lettering remains inside pictures.

SHA-256 `98ad03bc088dddee5f4ec721faaa4fa0c99ed31def4c4480b587bf58b084ea9e`

### 06 · [Sainte-Adèle committee minutes](https://raw.githubusercontent.com/jsvine/pdfplumber/stable/tests/pdfs/2023-06-20-PV.pdf)

Readable in spot checks · 2 pages · French municipal proceedings

The vote no longer starts a separate chapter. The resolution, estimate of over $1,200,000 and 43 units are present. The translation still uses a registry-office term for the municipal clerk’s office.

SHA-256 `8e01f32e6a40f956aad593b0e54c5cec7684285ff4be0c7b754dce3711c67bb4`

### 07 · [US Copyright Office summary](https://raw.githubusercontent.com/pdfminer/pdfminer.six/master/samples/nonfree/dmca.pdf)

Readable in spot checks · 18 pages · Long sections, lists and notes

All five titles use the same section level. Three printed notes are linked. The first page retains the seal and opens with the introduction. This was a structural spot check, with no legal review.

SHA-256 `931f4374c255bcf28690c0567ba7be8e53513bce682e3db8086a831b92fcdfb6`

### 08 · [Japanese government gazette](https://raw.githubusercontent.com/pdfminer/pdfminer.six/master/samples/nonfree/kampo.pdf)

Needs review · 1 pages · Vertical columns and replacement clauses

The replacement clauses retain two separate boxed grids. The source-layer comparison matched 99.45% of counted tokens. That count ignores order and does not establish that the Czech clauses have the same legal meaning.

SHA-256 `7c2dcadaa18195e631e1eb3d6994f9714c79852168516524b61ee33b7b34d0b3`

### 09 · [National Archives correspondence](https://www.archives.gov/files/research/jfk/releases/2022/104-10165-10123.pdf)

Needs review · 14 pages · Noisy photocopies and handwritten forms

The file shrank from 26 pages to six at 14 pt. Page 3 reads COPY and Harrison T. Barrow, and the surname is consistent across the repeated letters. The second team’s name after Jedburgh still varies across copies. Source pages 1, 2, 3, 7, 9, 10, 11 and 12 were flagged by the reader. Check codes and names directly.

SHA-256 `d73b10d59726a5894cd762b458bc073beb102bfc91fc8ff0f20437a6a989cd35`

### 10 · [Rip Van Winkle](https://ibiblio.org/ebooks/Irving/Winkle/Irving_Winkle.pdf)

Readable in spot checks · 28 pages · Engravings around verse and uppercase lists

Contents and illustration entries now fit on page 1. All ten engravings appear. The inset poem remains visible in English inside the first image, with the Czech verse directly below it. The English byline prefix also survives.

SHA-256 `8873f209974b06d5ccaa4bbcdda632bb59542aea624ed78564b21ff10227253b`

## Difficult scans · e5ea1d4

### 01 · [Docile Bodies](https://web.stanford.edu/class/sts175/NewFiles/Foucault%2C%20Docile%20Bodies.pdf)

Stopped · 19 pages · Sideways book spreads, dark gutter, marginalia

The first run rejected the coordinates on scan 3. Resume got farther but failed the same check on scan 17. Both are sideways spreads. No complete reading order to inspect.

SHA-256 `a5171b34dc29d849b8fdd925ebbef99d38fb1a98cd6f6207c0bff1d8ea2dac54`

### 02 · [Kodak Retina I](https://www.butkus.org/chinon/kodak/kodak_retina_i/kodak_retina_i.pdf)

Stopped · 15 pages · Facing pages, photographs and labeled diagrams

The reader rejected text inside an image on scan 7 and then on scan 5. The intermediate crops show why this matters. It cut off the photographer, and the supposed dial on scan 9 is a strip of prose. The numbered camera on scan 2 came through.

SHA-256 `31ebd3fd8cdb6e37d8516ddc22987025c318adcc6d55dd9ecf664a67eb5af8f2`

### 03 · [Book of Liang](https://digicoll.lib.berkeley.edu/record/73573/files/000000258641601577_1A004.pdf)

Stopped · 9 pages · Vertical Chinese, paper shadows and bleed-through

An apparently blank spread with a dark frame and faint print showing through stopped both attempts. The engine found ink and required content. It never reached translation.

SHA-256 `d06fa68f3da7d5bec82bc94652c3c170de1d816317b47cdf530e55b73f16d2a4`

### 04 · [Markov chain notes](https://faculty.bard.edu/~hhaggard/teaching/phys200Sp20/notes/CecchettoMarkovChainNotes.pdf)

Stopped · 10 pages · Handwriting, punched holes, corrections and state diagrams

The app found nine diagram crops. It marked two sentences containing formulas as equations, kept their English text, then blocked publication because the English remained. The triangle on scan 3 also lost the top of its label.

SHA-256 `022e9e0f2ce55ccb078e7ab7d99c638f1169905e4f631655f9d1381a3fd3c0d7`

### 05 · [Writing Analytically](https://blogs.dickinson.edu/secretlives/files/2018/09/WA_Chapter1.pdf)

Stopped · 20 pages · Two-page photocopies, skew, dark edges, painting and flowchart

The first run reported a missing figure on scan 19. Resume rejected text overlap on the same spread. It also cropped several text-only lists as pictures, which would leave the words in English.

SHA-256 `3365e47971ab1f38b12e8b0a3c54ae1ad246ae46f37d61bba0d4760a2afe24c7`

### 06 · [War Department correspondence](https://www.archives.gov/files/research/jfk/releases/2022/104-10165-10124.pdf)

Exported with caveats · 15 pages · Tilted photocopies, sparse forms, handwriting and edge noise

The dates and recipient in the letter on scan 9 survived. The envelope on scan 6 became a standalone picture, preserving the handwriting in the original language. Twelve of the fifteen scans were flagged as uncertain. Names and stamps need review.

SHA-256 `d54e7e43b50378682fa33d3fbfab1ac04f1f684c6ddc01fbabc9b9032582e978`

### 07 · [Engineering exam key](https://willson.cm.utexas.edu/Teaching/LithoClass2018/Files/Exam%20I%202018_Key_JYK.pdf)

Exported with caveats · 7 pages · Printed questions, colored handwritten answers and graphs

The three figure regions from scans 3–5 survived in the Czech copy. The three plots on scan 5 stayed together with their red annotations. Labels inside the crops remain in English. A handwritten answer on the last page was flagged as unclear.

SHA-256 `60c503901cc951df24c0a52543728e9dee3a050ee22826f0b1bbffeb60d5ee2e`

### 08 · [Graphic art and the Holocaust](https://marcuse.faculty.history.ucsb.edu/classes/33d/33dTexts/maus/Doherty1996MausGraphicArtHolocaust.pdf)

Stopped · 16 pages · Photocopied journal article and comic panels

Nine crops survived from scans 7–12, including both panels on scan 8. Both attempts stopped on scan 1 because the OCR response ended in the middle of a JSON string.

SHA-256 `aa7a2c55455976675d151869164cabd4471ba420d8bb0ff38224ca8042aea94b`

### 09 · [Syntactic Processing](https://aclanthology.org/P79-1001.pdf)

Stopped · 2 pages · Typewritten columns with corrupted embedded OCR

The app read coherent text from the image but matched only 16% against a badly garbled hidden text layer. The visible page begins with the same words the visual reader found. Both attempts stopped. This score measures agreement with the text layer, not OCR accuracy.

SHA-256 `ff468449f8f8dfe2bf16da9d82da27608f3995f9e6ff1892144637dcde1a26be`

### 10 · [Lecture 12, online gradient descent](https://cseweb.ucsd.edu/~yuxiangw/classes/CS292A-2019Spring/Lectures/Lecture12.pdf)

Stopped · 4 pages · Handwriting, split columns and a network sketch

The app detected the network sketch but clipped the edges. It protected a flow equation that included the words “into” and “out of”, then rejected that same line as untranslated on both attempts.

SHA-256 `7dabc1870cfb9cceb9ffb73ffdeddf5ef74e718503d702fbfedcf5734f7b4b5e`
