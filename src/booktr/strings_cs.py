"""Všechny texty viditelné pro uživatele. Aplikace je záměrně pouze česká."""

APP_TITLE = "BookTr — Překlad knih"

# Obrazovka 1 — start
HEADLINE = "Přeložit knihu do češtiny"
PICK_BOOK = "Vybrat knihu (PDF)"
RESUME_PROMPT = "Minule jsme nedokončili překlad knihy\n„{title}“.\n\nChcete pokračovat?"
RESUME_YES = "Pokračovat"
RESUME_NO = "Začít jinou knihu"

# Obrazovka 2 — průběh
PAUSE = "Pozastavit"
UNPAUSE = "Pokračovat"
CLOSE_SAFE = "Překlad je uložen.\nAž program znovu zapnete, budeme pokračovat."
OFFLINE_BANNER = "Internet je odpojen. Až bude připojení znovu fungovat, budu sám pokračovat."
TIME_LEFT = "Zbývá asi {minutes} min"

STAGE_LABELS = {
    "ingest": "Čtu knihu… (strana {cur} z {tot})",
    "segment": "Připravuji text…",
    "stylesheet": "Připravuji se na překlad… (kapitola {cur} z {tot})",
    "translate": "Překládám a kontroluji… (část {cur} z {tot})",
    "review": "Kontroluji překlad… (část {cur} z {tot})",
    "merge": "Skládám knihu dohromady…",
    "typeset": "Sázím knihu do PDF…",
    "audio": "Vytvářím audioknihu… (část {cur} z {tot})",
    "encode": "Ukládám zvuk a značky kapitol… ({cur} %)",
}

# Obrazovka 3 — hotovo
DONE_HEAD = "Hotovo!"
DONE_BODY = "Přeložená kniha je na ploše."
OPEN_BOOK = "Otevřít knihu"
ANOTHER = "Přeložit další knihu"

# Chyby — vždy klidné, vždy česky, vždy s jednou jasnou akcí
RETRY = "Zkusit znovu"
PICK_OTHER = "Vybrat jinou knihu"
QUIT = "Zavřít"

ERRORS = {
    "network": "Služba překladu neodpovídá. Zkontrolujte připojení a zkuste to znovu. Hotové části jsou uložené.",
    "model": "Tento účet nemá přístup ke zvolenému modelu. Zkontrolujte názvy modelů a oprávnění v účtu OpenAI.",
    "request": "Služba překladu odmítla požadavek. Hotové části jsou uložené.\nZkuste to prosím znovu. Pokud se to opakuje, zavolejte: {helper_name} {helper_phone}",
    "truncated": "Překlad byl příliš dlouhý. Zkuste to znovu s menšími částmi knihy.",
    "validation": "Překlad se nepodařilo ověřit. Hotové části jsou uložené. Zkuste prosím pokračovat.",
    "cancelled": "Práci jsme zastavili. Hotové části jsou uložené a můžete pokračovat.",
    "audio_config": "Hlas audioknihy ještě není nastavený.\nZavolejte prosím: {helper_name} {helper_phone}",
    "audio_payment": "Zvolený hlas vyžaduje placený tarif nebo další kredit. Hotové části jsou uložené.\nV Nastavení můžete vybrat jiný hlas. Normální volbou je Google Chirp 3 HD.\nPřípadně zavolejte: {helper_name} {helper_phone}",
    "audio_uncertain": "Spojení se přerušilo při přenosu zvuku. Služba už mohla tuto část naúčtovat. Hotové části jsou uložené. Při opakování se odešlou jen chybějící části.",
    "audio_incomplete": "Služba vrátila tichou nebo neúplnou nahrávku. Ostatní části jsou uložené. Zkuste pokračovat. Za nové namluvení této části se může účtovat poplatek.",
    "auth": "Program se nemůže přihlásit ke službě.\nZavolejte prosím: {helper_name} {helper_phone}",
    "quota": "Služba je momentálně vyčerpaná.\nZavolejte prosím: {helper_name} {helper_phone}",
    "config": "Program ještě není nastavený.\nPožádejte prosím o pomoc toho, kdo vám program nainstaloval.",
    "bad_pdf": "Tento soubor se nepodařilo přečíst.\nZkuste prosím jiný soubor s knihou.",
    "xfa_form": "Tento soubor je elektronický formulář Adobe. Jeho obsah umí zobrazit jen program Adobe Acrobat Reader.\nOtevřete ho prosím v Adobe Readeru, vytiskněte ho do PDF (tiskárna Microsoft Print to PDF) a vyberte tento nový soubor.",
    "encrypted": "Tato kniha je zamčená heslem, a proto ji program nemůže otevřít.\nPotřebujete ji uložit bez hesla. Zavolejte prosím: {helper_name} {helper_phone}",
    "disk_full": "Na počítači není dost místa.\nSmažte prosím nepotřebné soubory, nebo zavolejte: {helper_name}",
    "output_locked": "Kniha je otevřená v jiném programu.\nZavřete ji prosím a zkuste to znovu.",
    "typeset": "Nepodařilo se vytvořit PDF soubor.\nZavolejte prosím: {helper_name} {helper_phone}",
    "unknown": "Něco se nepovedlo, ale kniha není ztracena.\nZkuste program vypnout a znovu zapnout.",
}

# Akce nabízená u jednotlivých chyb
ERROR_ACTIONS = {
    "network": RETRY,
    "model": RETRY,
    "request": RETRY,
    "truncated": RETRY,
    "validation": RETRY,
    "cancelled": RETRY,
    "audio_config": RETRY,
    "audio_uncertain": RETRY,
    "audio_incomplete": RETRY,
    "audio_payment": RETRY,
    "auth": RETRY,
    "quota": RETRY,
    "config": RETRY,
    "bad_pdf": PICK_OTHER,
    "xfa_form": PICK_OTHER,
    "encrypted": PICK_OTHER,
    "disk_full": RETRY,
    "output_locked": RETRY,
    "typeset": RETRY,
    "unknown": QUIT,
}
