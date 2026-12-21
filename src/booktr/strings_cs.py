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
    "prepare_pages": "Připravuji stránky… ({cur} z {tot})",
    "ingest": "Čtu knihu… (strana {cur} z {tot})",
    "scan_check": "Ověřuji přečtený text podle skenů… ({cur} z {tot})",
    "compare_scans": "Porovnávám možné opakování stran {cur} a {tot}…",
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
    "request": "Služba odmítla požadavek. Zkontrolujte modely a nastavení překladu v souboru config.json.",
    "refused": "Služba odmítla zpracovat tuto část knihy. Podrobnosti najdete v záznamu.",
    "truncated": "Překlad byl příliš dlouhý. Zkuste to znovu s menšími částmi knihy.",
    "validation": "Překlad neprošel kontrolou. Hotové části jsou uložené. Pokud se chyba opakuje, otevřete Podrobnosti. Opakování může stát další kredit.",
    "cancelled": "Práci jsme zastavili. Hotové části jsou uložené a můžete pokračovat.",
    "audio_config": "Hlas audioknihy ještě není nastavený.\nZavolejte prosím: {helper_name} {helper_phone}",
    "audio_payment": "Zvolený hlas vyžaduje placený tarif nebo další kredit. Hotové části jsou uložené.\nV Nastavení můžete vybrat jiný hlas. Normální volbou je Google Chirp 3 HD.\nPřípadně zavolejte: {helper_name} {helper_phone}",
    "audio_uncertain": "Spojení se přerušilo při přenosu zvuku. Služba už mohla tuto část naúčtovat. Hotové části jsou uložené. Při opakování se odešlou jen chybějící části.",
    "audio_incomplete": "Služba vrátila tichou nebo neúplnou nahrávku. Ostatní části jsou uložené. Zkuste pokračovat. Za nové namluvení této části se může účtovat poplatek.",
    "auth": "Program se nemůže přihlásit ke službě.\nZavolejte prosím: {helper_name} {helper_phone}",
    "quota": "Došel kredit nebo byl vyčerpán limit služby. Hotové části jsou uložené.\nPo doplnění kreditu nebo obnovení limitu můžete pokračovat.\nS nastavením vám pomůže {helper_name} {helper_phone}",
    "config": "Program ještě není nastavený.\nPožádejte prosím o pomoc toho, kdo vám program nainstaloval.",
    "bad_pdf": "Tento soubor se nepodařilo přečíst.\nZkuste prosím jiný soubor s knihou.",
    "disk_full": "Na počítači není dost místa.\nSmažte prosím nepotřebné soubory, nebo zavolejte: {helper_name}",
    "state_locked": "BookTr nemůže uložit průběh práce. Zkontrolujte, zda knihu nezpracovává jiné okno BookTr, a zkuste to znovu.",
    "output_locked": "Kniha je otevřená v jiném programu.\nZavřete ji prosím a zkuste to znovu.",
    "typeset": "Nepodařilo se vytvořit PDF soubor.\nZavolejte prosím: {helper_name} {helper_phone}",
    "unknown": "Práce se zastavila. V Podrobnostech najdete informace pro řešení chyby.",
}

# Akce nabízená u jednotlivých chyb
ERROR_ACTIONS = {
    "network": RETRY,
    "model": RETRY,
    "request": RETRY,
    "refused": RETRY,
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
    "disk_full": RETRY,
    "state_locked": RETRY,
    "output_locked": RETRY,
    "typeset": RETRY,
    "unknown": QUIT,
}
