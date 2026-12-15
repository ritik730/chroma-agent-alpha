"""Watcher startup-baseline tests (TDD repro for 2026-12-13_BRIEF_watcher_startup_baseline).

Operator intent: Auto-Ingest ON at startup, but ONLY for newly dropped/modified
files after server boot. Pre-existing files must never auto-fire.

Tests drive the extracted `_scan_raw_dir_once` helper directly with tmp dirs —
no live RAW_DIR/PROC_DIR/RESULTS_DIR touched, no sleeping, no threads.
"""
import os
import time
from pathlib import Path

import pipeline_server as ps


def _make_file(p: Path, data: bytes = b"x" * 1024) -> Path:
    p.write_bytes(data)
    return p


def _bump_mtime(p: Path, data: bytes = b"y" * 2048):
    p.write_bytes(data)
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


def _dirs(tmp_path):
    raw = tmp_path / "raw"; proc = tmp_path / "proc"; res = tmp_path / "results"
    for d in (raw, proc, res):
        d.mkdir()
    return raw, proc, res


def test_preexisting_file_never_triggers(tmp_path):
    """Test A: file present at baseline, unchanged -> zero launches over many polls."""
    raw, proc, res = _dirs(tmp_path)
    _make_file(raw / "old.cdf")
    baseline = ps._build_baseline_stats(raw)
    launched = []
    file_sizes, processing = {}, set()
    for _ in range(5):
        ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert launched == []
    assert baseline  # snapshot exists and still guards the file


def test_new_file_after_startup_triggers_once_stable(tmp_path):
    """Test B: file created after baseline -> waits one poll (stability), fires once."""
    raw, proc, res = _dirs(tmp_path)
    _make_file(raw / "old.cdf")
    baseline = ps._build_baseline_stats(raw)
    launched = []
    file_sizes, processing = {}, set()
    new = _make_file(raw / "new.cdf")
    # poll 1: first sighting -> record size, wait for stability
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert launched == []
    # poll 2: size unchanged -> launch exactly once
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert [p.name for p in launched] == ["new.cdf"]
    # poll 3: baseline updated after launch -> no re-fire
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert [p.name for p in launched] == ["new.cdf"]


def test_modified_preexisting_file_retriggers(tmp_path):
    """Test C: pre-existing file modified after baseline -> re-triggers once stable."""
    raw, proc, res = _dirs(tmp_path)
    f = _make_file(raw / "old.cdf")
    baseline = ps._build_baseline_stats(raw)
    launched = []
    file_sizes, processing = {}, set()
    _bump_mtime(f)
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert launched == []  # first sighting of new size -> stability wait
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert [p.name for p in launched] == ["old.cdf"]


def test_growing_file_waits_for_stability(tmp_path):
    """New file still being written (size grows between polls) must not fire early."""
    raw, proc, res = _dirs(tmp_path)
    baseline = ps._build_baseline_stats(raw)
    launched = []
    file_sizes, processing = {}, set()
    f = _make_file(raw / "big.cdf", b"a" * 100)
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    f.write_bytes(b"a" * 5000)
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert launched == []
    ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert [p.name for p in launched] == ["big.cdf"]


def test_results_excel_still_skips(tmp_path):
    """Existing guard preserved: file with _results.xlsx never fires even if new."""
    raw, proc, res = _dirs(tmp_path)
    baseline = ps._build_baseline_stats(raw)
    f = _make_file(raw / "done.cdf")
    (res / "done_results.xlsx").write_bytes(b"xlsx")
    launched = []
    file_sizes, processing = {}, set()
    for _ in range(3):
        ps._scan_raw_dir_once(raw, proc, res, file_sizes, processing, baseline, launched.append)
    assert launched == []
