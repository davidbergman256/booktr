# BookTr pro Windows

1. [Stáhnout BookTr pro Windows 10 a 11 (64 bitů)](https://github.com/davidbergman256/booktr/releases/latest/download/BookTr-Windows-x64.zip).
2. Na stažený soubor klikněte pravým tlačítkem a zvolte **Extrahovat vše**.
3. V rozbalené složce otevřete **BookTr.exe**. Složku **runtime** nechte vedle programu. Python ani další programy nemusíte instalovat.
4. V **Nastavení** si zdarma poslechněte hlasy přes **Poslechnout**. Vyberte hlas a klikněte na **Uložit nastavení**.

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
- **ElevenLabs** — při [vytvoření klíče](https://elevenlabs.io/docs/help-center/technical/how-do-i-authorize-myself-using-an-api-key) povolte Text to Speech a čtení Voices a Models. Pro všechny tři hlasy stačí jeden klíč.
- **Google Cloud** — v projektu s aktivní fakturací nejdřív [zapněte Cloud Text-to-Speech API](https://console.cloud.google.com/apis/library/texttospeech.googleapis.com). [Omezte svůj klíč](https://docs.cloud.google.com/docs/authentication/api-keys) na tuto službu.

Klíč vložte do skrytého pole. **Ověřit** načte seznam modelů nebo hlasů bez překladu a namlouvání. Stav kreditu tím nezjistíte.

**Uložit klíč** ho uloží ve Správci pověření Windows. **Použít do zavření** ho ponechá jen v paměti. **Zapomenout** odstraní klíč uložený aplikací na tomto počítači. Klíče nikomu neposílejte.

## První kniha

Po výběru souboru v **Přeložit knihu** zvolte velikost písma podle náhledu. Volba platí pro tuto knihu. Potvrďte ji tlačítkem **Spustit překlad**.

V části **Audiokniha** zvolte u konkrétní knihy **Namluvit** nebo **Hlasy a ceny**. Můžete také vybrat vlastní české PDF či TXT. Tlačítko **Poslechnout** přehraje bezplatnou ukázku. U každého hlasu uvidíte odhad v Kč za zbývající text. **0,00 Kč** platí pouze pro uvedenou knihu a hlas. Vyberte hlas a potvrďte tlačítkem **Namluvit** s cenou.

Odhad vychází z ceníku služby a kurzu ČNB. Při nedostupnosti aktuálního kurzu se použije kurz z 18. 12. 2026. Skutečná platba závisí na tarifu, volných kreditech a kurzu banky.

Překlad a čtení používají samostatné služby. Text knihy se odesílá příslušné službě. U skenů, ilustrací a složitějších stránek se při překladu posílá do OpenAI také obrázek celé stránky.

Tlačítko **Přehrát** otevře hotovou audioknihu bez dalšího placení. Ponechte soubor `.chapters.json` vedle nahrávky. Po přerušení vyberte stejnou knihu a hlas.

Aplikace není digitálně podepsaná. Stahujte ji pouze z [oficiální stránky vydání](https://github.com/davidbergman256/booktr/releases/latest). Soubor **Verify.cmd** v rozbalené složce ověří program bez použití klíčů.
