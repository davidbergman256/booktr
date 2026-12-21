# BookTr pro Windows

1. [Stáhnout BookTr pro Windows 10 a 11 (64 bitů)](https://github.com/davidbergman256/booktr/releases/latest/download/BookTr-Windows-x64.zip).
2. Na stažený soubor klikněte pravým tlačítkem a zvolte **Extrahovat vše**.
3. V rozbalené složce otevřete **BookTr.exe**. Složku **runtime** nechte vedle programu. Python ani další programy nemusíte instalovat.
4. V **Nastavení** si zdarma poslechněte hlasy přes **Poslechnout**. Vyberte hlas a klikněte na **Uložit nastavení**.

## Jak si poslat audioknihu v nastavené verzi 5.1.2

V části **Audiokniha** u nahrávky klikněte na **Poslat e-mailem** nebo **Poslat odkaz e-mailem**. Pro soubor uložený jinde použijte **Poslat soubor e-mailem**.

Do 25 MB se soubor přiloží přímo. U větší knihy potvrďte nahrání do Google Cloud. V otevřeném e-mailu vyplňte svou adresu a klikněte na **Odeslat**. Pokud se pošta neotevře, zvolte **Kopírovat odkaz** a vložte ho do zprávy.

Každý s odkazem může knihu stáhnout bez přihlášení po dobu sedmi dnů od vytvoření odkazu. Po vypršení vytvořte ze stejné nahrávky nový odkaz. Tlačítkem **Stáhnout** si kdykoli uložíte kopii do počítače.

## Jak připojit službu

Na hlavní obrazovce klikněte na **Klíče API**. Stačí klíč služby, kterou chcete použít.

| Co chcete dělat | Jaký klíč potřebujete |
| --- | --- |
| Přeložit knihu do češtiny nebo přečíst sken | [OpenAI](https://platform.openai.com/api-keys) |
| Namluvit českou knihu hlasem Flash v2.5, Eleven v4 nebo Eleven v4 Turbo | [ElevenLabs](https://elevenlabs.io/app/developers/api-keys) |
| Namluvit českou knihu hlasem Gacrux | [Google Cloud](https://console.cloud.google.com/apis/credentials) |
| Poslechnout si ukázku nebo uloženou audioknihu | Žádný |

Klikněte na název služby a **Získat klíč**. Na stránce služby si vytvořte vlastní klíč.

- **OpenAI** — zvolte **Create new secret key** v [projektu s přístupem k API](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform). Pro překlad potřebujete přístup k Chat Completions.
- **ElevenLabs** — při [vytvoření klíče](https://elevenlabs.io/docs/help-center/technical/how-do-i-authorize-myself-using-an-api-key) povolte Text to Speech a čtení Voices a Models. Pro zjištění zbývajícího kreditu povolte také User → Read. Pro všechny tři hlasy stačí jeden klíč.
- **Google Cloud** — v projektu s aktivní fakturací nejdřív [zapněte Cloud Text-to-Speech API](https://console.cloud.google.com/apis/library/texttospeech.googleapis.com). [Omezte svůj klíč](https://docs.cloud.google.com/docs/authentication/api-keys) na tuto službu.

Klíč vložte do skrytého pole. **Ověřit** načte seznam modelů nebo hlasů bez překladu a namlouvání. U ElevenLabs se při povoleném přístupu zobrazí také zůstatek.

**Uložit klíč** ho uloží ve Správci pověření Windows. **Použít do zavření** ho ponechá jen v paměti. **Zapomenout** odstraní klíč uložený aplikací na tomto počítači. Klíče nikomu neposílejte.

## První kniha

Po výběru souboru v **Přeložit knihu** zvolte velikost písma podle náhledu. Volba platí pro tuto knihu. Potvrďte ji tlačítkem **Spustit překlad**.

V části **Audiokniha** zvolte u konkrétní knihy **Namluvit** nebo **Hlasy a ceny**. Můžete také vybrat vlastní české PDF či TXT. Tlačítko **Poslechnout** přehraje bezplatnou ukázku. U každého hlasu uvidíte odhad v Kč za zbývající text. **0,00 Kč** platí pouze pro uvedenou knihu a hlas. Vyberte hlas a potvrďte tlačítkem **Namluvit** s cenou.

Odhad vychází z ceníku služby a kurzu ČNB. Při nedostupnosti aktuálního kurzu se použije kurz z 18. 12. 2026. Skutečná platba závisí na tarifu, volných kreditech a kurzu banky.

Před placeným namluvením BookTr u ElevenLabs ověří sazbu zvoleného modelu a zůstatek na účtu. Počítá znaky včetně mezer ve zbývajících částech. Tokeny za překlad se účtují zvlášť u OpenAI. Po dokončení se zobrazí skutečná spotřeba, pokud ji služba uvedla u všech částí.

U účtu **Pay As You Go** porovnejte odhad v USD s peněžním zůstatkem v **Subscription → ElevenAPI**. Zobrazené kredity nelze spolehlivě přepočítat na počet znaků. BookTr proto vyžaduje potvrzení před zahájením placeného čtení.

Pokud zůstatek podle odhadu nestačí, zkontrolujte v ElevenLabs **Subscription → ElevenAPI** a samostatný limit klíče. BookTr nevidí nastavení automatického dobíjení. Když nelze ověřit sazbu nebo zůstatek, zobrazí se varování. Po změně hlasu se bude celá kniha namlouvat znovu, pokud už pro tento hlas nemáte uložené části.

Překlad a čtení používají samostatné služby. Text knihy se odesílá příslušné službě. U skenů, ilustrací a složitějších stránek se při překladu posílá do OpenAI také obrázek celé stránky.

Tlačítko **Přehrát** otevře hotovou audioknihu bez dalšího placení. Ponechte soubor `.chapters.json` vedle nahrávky. Po přerušení vyberte stejnou knihu a hlas.

## Když je kniha hotová s upozorněním

Klikněte na **Co zkontrolovat?**. Stejný seznam najdete vedle knihy v souboru s koncovkou `.kontrola.txt`. Do políčka pro číslo stránky v prohlížeči zadejte číslo u **České PDF**. Započítává se i obálka a titulní strana. Číslo u **Původní PDF** použijte jen pro porovnání s originálem. Výpustka (…) může označovat nečitelné místo ve skenu.

Pokud první přepis selže, BookTr se pokusí obnovit běžný text z textové vrstvy PDF nebo pomocí rozpoznávání textu ve Windows. Výsledek porovná s obrázkem stránky. V seznamu najdete čísla obnovených stran, abyste mohli zkontrolovat hlavně jména a čísla. Nic dalšího nemusíte instalovat.

Když se nepodaří přečíst stránku, zůstane v knize její obrázek. Pokud selže překlad části textu, uvidíte označené původní znění. Když selže jen následná kontrola, zůstane překlad. Z knih s nepřeloženými částmi nebo původními skeny nelze přímo vytvořit audioknihu.

## Když se práce zastaví

Pokud se chyba opakuje, klikněte na **Podrobnosti** a pak na **Kopírovat podrobnosti**. Zprávu můžete vložit do e-mailu člověku, který vám s programem pomáhá. Zpráva se sama nikam neodesílá. Klíče ani soubory knihy neposílejte.

Po novém spuštění BookTr nabídne poslední rozpracovanou knihu. Zkontrolujte název a zvolte **Pokračovat**. Program využije uložené části. Za nové požadavky na překlad nebo hlas může služba účtovat poplatek.

Aplikace není digitálně podepsaná. Stahujte ji pouze z [oficiální stránky vydání](https://github.com/davidbergman256/booktr/releases/latest). Soubor **Verify.cmd** v rozbalené složce ověří program bez použití klíčů.
