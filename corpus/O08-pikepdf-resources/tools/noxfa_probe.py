"""Diagnostic only: run the harness with ingest._xfa_shell forced False and an honest OCR_ANCHORS model."""
import sys, os, runpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import booktr.engine.ingest as ingest
ingest._xfa_shell = lambda pdf: False
sys.argv = [sys.argv[0]] + sys.argv[1:]
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "anchor_probe.py"), run_name="__main__")
