"""Synthetic Czech/English parallel text (original story, written for this case)."""

TITLE_CS = "Mlynářova dcera"
TITLE_EN = "The Miller's Daughter"

# (kind, czech, english); kind "h" = chapter heading, "p" = paragraph
UNITS = [
    ("h", "Kapitola první", "Chapter One"),
    ("p",
     "Na samém konci vesnice, tam, kde se řeka stáčí k lesu, stál starý mlýn. Jeho kolo se točilo "
     "od jara do podzimu a v zimě, když voda zamrzla, se v něm rozhostilo zvláštní ticho. Mlynář "
     "Šimon Dvořák v něm žil se svou dcerou Bárou, která uměla číst lépe než farář a počítat rychleji "
     "než obchodník z města. Lidé k nim chodili nejen s obilím, ale také s dopisy, které sami "
     "nedokázali přečíst.",
     "At the very end of the village, where the river turns towards the forest, there stood an old mill. "
     "Its wheel turned from spring until autumn, and in winter, when the water froze, a strange silence "
     "settled over it. The miller, Šimon Dvořák, lived there with his daughter Bára, who could read better "
     "than the parish priest and count faster than any merchant from the town. People came to them not only "
     "with their grain but also with the letters they could not read themselves."),
    ("p",
     "Jednoho podzimního rána přinesl pošťák obálku s červenou pečetí. Byla adresována mlynáři, ale "
     "písmo bylo tak drobné a úhledné, že ho Šimon nedokázal rozluštit ani s brýlemi. Bára vzala dopis "
     "do kuchyně, posadila se k oknu a četla nahlas. Psal jim strýc z Brna, kterého nikdo neviděl "
     "dvacet let. Oznamoval, že je nemocný, že nemá dědice a že by rád viděl svou neteř dřív, než "
     "nastane zima.",
     "One autumn morning the postman brought an envelope with a red seal. It was addressed to the miller, "
     "but the handwriting was so small and neat that Šimon could not make it out even with his spectacles. "
     "Bára took the letter into the kitchen, sat down by the window and read it aloud. It came from an uncle "
     "in Brno whom nobody had seen for twenty years. He wrote that he was ill, that he had no heir, and that "
     "he would like to see his niece before the winter came."),
    ("p",
     "Šimon dlouho mlčel. Díval se na mlýnské kolo, které se pomalu otáčelo v šedé vodě, a přemýšlel, "
     "kdo mu bude pomáhat s pytli, až Bára odejde. Nakonec řekl, že cesta do Brna je dlouhá a že "
     "listopadové silnice jsou plné bláta. Bára se jen usmála. Věděla, že otec nemluví o silnicích, "
     "ale o tom, jak tichý bude dům, až v něm zůstane sám se svými hodinami a se svým kolem.",
     "Šimon was silent for a long time. He watched the mill wheel turning slowly in the grey water and "
     "wondered who would help him with the sacks once Bára had gone. At last he said that the road to Brno "
     "was long and that the November roads were full of mud. Bára only smiled. She knew that her father was "
     "not talking about roads, but about how quiet the house would be when he was left alone in it with his "
     "clock and his wheel."),
    ("p",
     "Ten večer seděli u kamen déle než obvykle. Šimon vyprávěl o bratrovi, se kterým se kdysi "
     "pohádal kvůli kusu pole u potoka. Ani jeden z nich už si nepamatoval, kdo měl tehdy pravdu. "
     "Pamatovali si jen, že se od té doby neviděli a že každý rok na Vánoce jeden z nich málem napsal "
     "dopis. Bára poslouchala a v duchu si balila kufr: teplý kabát, dvě knihy, matčin šátek a "
     "malý nůž na chleba.",
     "That evening they sat by the stove longer than usual. Šimon talked about his brother, with whom he had "
     "once quarrelled over a strip of field by the brook. Neither of them could remember any longer who had "
     "been right. They remembered only that they had not seen each other since, and that every year at "
     "Christmas one of them had almost written a letter. Bára listened and in her mind she packed her "
     "suitcase: a warm coat, two books, her mother's shawl and a small knife for bread."),
    ("h", "Kapitola druhá", "Chapter Two"),
    ("p",
     "Vlak do Brna odjížděl z městečka za kopcem každé ráno v sedm hodin. Bára vyšla z domu ještě za "
     "tmy, s lucernou v ruce a s kufrem, který byl těžší, než čekala. Na mostě se otočila. V okně "
     "mlýna svítila jediná lampa a za sklem stál otec. Nemával. Jen tam stál, dokud nezmizela za "
     "zatáčkou, a pak se vrátil ke kolu, protože kolo nečeká na nikoho.",
     "The train to Brno left the little town beyond the hill at seven o'clock every morning. Bára set out from "
     "the house while it was still dark, with a lantern in her hand and a suitcase that was heavier than she "
     "had expected. On the bridge she turned round. A single lamp was burning in the window of the mill, and "
     "her father stood behind the glass. He did not wave. He only stood there until she had disappeared round "
     "the bend, and then he went back to the wheel, because the wheel waits for no one."),
    ("p",
     "Ve vagonu bylo chladno a vonělo to kouřem a mokrou vlnou. Naproti Báře seděla stará paní s "
     "košíkem vajec, která se jí hned zeptala, kam jede a ke komu. Když Bára vyslovila strýcovo jméno, "
     "paní zvedla obočí. Řekla, že ho zná, že má dům na náměstí s kamennými lvy u vchodu a že prý "
     "nikoho nepouští dál než do předsíně. Pak už mluvila jen o slepicích a o počasí.",
     "It was cold in the carriage, and it smelled of smoke and wet wool. Opposite Bára sat an old woman with a "
     "basket of eggs, who at once asked her where she was going and to whom. When Bára spoke her uncle's name, "
     "the woman raised her eyebrows. She said that she knew him, that he had a house on the square with stone "
     "lions by the door, and that he was said to let nobody further than the hall. After that she talked only "
     "about her hens and about the weather."),
    ("p",
     "Brno ji přivítalo deštěm. Ulice byly plné vozů, zvonících tramvají a lidí, kteří spěchali, "
     "jako by je někdo honil. Bára šla pomalu a četla nápisy nad obchody: knihkupectví, cukrárna, "
     "hodinář, lékárna. Na náměstí opravdu stál dům s kamennými lvy. Jeden z nich měl uražené ucho "
     "a na hřívě mu rostl mech. Zaklepala na těžké dveře a čekala tak dlouho, že si začala "
     "myslet, že dům je prázdný.",
     "Brno welcomed her with rain. The streets were full of carts, ringing trams and people who hurried as if "
     "someone were chasing them. Bára walked slowly and read the signs above the shops: bookseller, "
     "confectioner, clockmaker, chemist. On the square there really was a house with stone lions. One of them "
     "had a broken ear, and moss was growing on its mane. She knocked on the heavy door and waited so long "
     "that she began to think the house was empty."),
    ("p",
     "Otevřela jí hospodyně v černých šatech a s klíči u pasu. Prohlédla si Báru od zablácených bot "
     "až po mokrý šátek a beze slova ji vedla nahoru po schodech. Strýc ležel v posteli pod oknem, "
     "hubený a bledý, ale oči měl živé a zvědavé. Dlouho se na ni díval. Pak řekl, že má matčin "
     "nos a otcovu tvrdohlavou bradu, a poprvé za mnoho let se zasmál.",
     "She was let in by a housekeeper in a black dress with keys at her waist. The woman looked Bára over from "
     "her muddy boots to her wet shawl and led her up the stairs without a word. Her uncle lay in a bed beneath "
     "the window, thin and pale, but his eyes were lively and curious. He looked at her for a long time. Then "
     "he said that she had her mother's nose and her father's stubborn chin, and for the first time in many "
     "years he laughed."),
    ("h", "Kapitola třetí", "Chapter Three"),
    ("p",
     "Následující týdny trávila Bára u strýcovy postele. Předčítala mu noviny, psala za něj dopisy "
     "a pomáhala mu třídit staré účty, kterých byly plné tři skříně. Strýc se vyptával na mlýn, na "
     "řeku, na to, jestli ještě stojí vrba u brodu. Na bratra se nikdy nezeptal přímo. Ale když "
     "Bára jednou zmínila, že otec v zimě kašle, strýc se odvrátil ke zdi a dlouho nic neříkal.",
     "Bára spent the following weeks at her uncle's bedside. She read the newspapers to him, wrote letters for "
     "him and helped him sort the old accounts, which filled three whole cupboards. Her uncle asked about the "
     "mill, about the river, and whether the willow still stood by the ford. He never asked about his brother "
     "directly. But when Bára once mentioned that her father coughed in the winter, her uncle turned his face "
     "to the wall and said nothing for a long while."),
    ("p",
     "Před Vánoci si strýc zavolal notáře. Bára čekala na chodbě a slyšela jen tlumené hlasy a "
     "šustění papíru. Když notář odešel, strýc ji zavolal k sobě a podal jí obálku s červenou pečetí, "
     "stejnou, jakou kdysi přinesl pošťák do mlýna. Řekl, že tentokrát ji nemá číst ona. Má ji "
     "odvézt domů a dát otci, a pokud otec nebude umět přečíst písmo, má mu ji přečíst nahlas, "
     "ale až po večeři.",
     "Before Christmas her uncle sent for the notary. Bára waited in the corridor and heard only muffled voices "
     "and the rustling of paper. When the notary had gone, her uncle called her to him and handed her an "
     "envelope with a red seal, the same kind the postman had once brought to the mill. He said that this "
     "time she was not to read it herself. She was to take it home and give it to her father, and if her "
     "father could not read the handwriting, she was to read it to him aloud, but only after supper."),
    ("p",
     "Na Štědrý den se Bára vrátila domů. Řeka byla zamrzlá, kolo stálo a v mlýně bylo to zvláštní "
     "zimní ticho, které znala od dětství. Otec seděl u kamen a spravoval síto. Po večeři mu podala "
     "obálku. Šimon ji dlouho obracel v rukou, pak si nasadil brýle a začal číst sám, pomalu, slovo "
     "po slově. Když došel na konec, sundal brýle a řekl jen: „Na jaře pojedeme do Brna oba.“",
     "On Christmas Eve Bára came home. The river was frozen, the wheel stood still, and the mill held that "
     "strange winter silence she had known since childhood. Her father sat by the stove mending a sieve. After "
     "supper she handed him the envelope. Šimon turned it over in his hands for a long time, then put on his "
     "spectacles and began to read by himself, slowly, word by word. When he reached the end he took off his "
     "spectacles and said only: \u201cIn the spring we shall both go to Brno.\u201d"),
]
