"""GUI, headless translation, or narration of an existing Czech book."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import setup_logging


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(prog="booktr")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--headless", metavar="PDF", help="přeloží knihu bez GUI")
    modes.add_argument("--audiobook-only", metavar="SOURCE", help="namluví hotový český překlad, české PDF nebo TXT bez překládání")
    modes.add_argument("--estimate-audio", metavar="JOB", help="odhad ceny namluvení uložené knihy bez volání API")
    parser.add_argument("--audiobook", action="store_true", help="vytvoří také audioknihu (s --headless)")
    parser.add_argument("--font-size", type=int, choices=range(12, 25), help="velikost písma v PDF")
    parser.add_argument("--voice-mode", choices=("normal", "charon", "advanced", "flash"), help="hlas audioknihy")
    parser.add_argument("--config", metavar="JSON", help="soukromá konfigurace služeb")
    parser.add_argument("--self-test", action="store_true", help="ověří sazbu a audioknihu bez volání placených služeb")
    args = parser.parse_args()
    if args.config:
        import os
        os.environ["BOOKTR_CONFIG_FILE"] = args.config
    if args.self_test:
        from .selftest import run
        run()
        return 0
    if (args.audiobook or args.font_size) and not args.headless:
        parser.error("--audiobook a --font-size vyžadují --headless PDF")
    if args.voice_mode and not (args.headless or args.audiobook_only or args.estimate_audio):
        parser.error("--voice-mode vyžaduje --headless, --audiobook-only nebo --estimate-audio")

    if args.estimate_audio:
        import json
        from .audio import estimate_saved
        from .config import load_config
        from .state import Job

        source = Path(args.estimate_audio).expanduser()
        if not (source / "book.json").is_file() or not (source / "final.json").is_file():
            parser.error("--estimate-audio vyžaduje adresář hotového překladu nebo české knihy")
        cfg = load_config(validate=False)
        if args.voice_mode:
            cfg.voice_mode = args.voice_mode
        print(json.dumps(estimate_saved(Job(source), cfg), ensure_ascii=False, indent=2))
        return 0

    if args.audiobook_only:
        from .audio import run_saved, run_source
        from .audio.sources import published_translation
        from .config import load_config
        from .state import Job, jobs_base_dir

        source = Path(args.audiobook_only).expanduser()
        if not source.is_dir() and not source.is_file():
            parser.error("zdroj audioknihy neexistuje")
        if source.is_file() and source.suffix.lower() not in (".pdf", ".txt"):
            parser.error("--audiobook-only přijímá české PDF, TXT nebo adresář hotového překladu")
        cfg = load_config(validate=False)
        if args.voice_mode:
            cfg.voice_mode = args.voice_mode
        cfg.__post_init__()
        progress = lambda stage, current, total: print(f"  {stage}: {current}/{total}")
        saved = (published_translation(source, jobs_base_dir())
                 if source.is_file() and source.suffix.lower() == ".pdf" else None)
        if source.is_dir() or saved:
            output = run_saved(saved or Job(source), cfg, progress_cb=progress)
        else:
            narration_dir = jobs_base_dir() / "narration"
            if source.suffix.lower() == ".pdf":
                job = Job.from_pdf(source, base_dir=narration_dir)
                source_kind = "czech_pdf"
            else:
                job = Job.from_text(source, base_dir=narration_dir)
                source_kind = "czech_text"
            job.set_progress(output_mode="audio_only", audio_source_kind=source_kind)
            output = run_source(job, cfg, progress_cb=progress)
        print(f"Audiokniha: {output}")
        return 0

    if args.headless:
        from .api import ApiClient
        from .config import load_config
        from .engine import Engine
        from .errors import BookTrError
        from .state import Job

        try:
            cfg = load_config()
        except BookTrError as exc:
            if exc.code != "config" or exc.detail != "openai_api_key missing":
                raise
            # Reprints and layout changes can finish entirely offline. The
            # provider client checks credentials before an actual request.
            cfg = load_config(validate=False)
        if args.font_size:
            cfg.font_size = args.font_size
        if args.voice_mode:
            cfg.voice_mode = args.voice_mode
        cfg.__post_init__()
        if args.audiobook:
            from .audio.providers import make_provider
            provider = make_provider(cfg)
            try:
                provider.validate()
            finally:
                provider.close()
        job = Job.from_pdf(Path(args.headless))
        api = ApiClient(cfg,
                        on_offline=lambda: print("! offline — čekám na připojení"),
                        on_online=lambda: print("! online — pokračuji"))
        engine = Engine(job, api, cfg,
                        progress_cb=lambda st, c, t: print(f"  {st}: {c}/{t}"))
        output = engine.run()
        from .usage import completion_summary
        print(completion_summary(job))
        print(f"Hotovo: {output}")
        if args.audiobook:
            from .audio import run_saved
            job.set_progress(output_mode="audio_saved", status="running")
            output = run_saved(job, cfg, progress_cb=engine.report,
                               pause_event=engine.pause_event, cancel_event=engine.cancel_event)
            print(f"Audiokniha: {output}")
        return 0

    from .gui import run_gui

    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
