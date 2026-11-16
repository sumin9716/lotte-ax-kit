# -*- coding: utf-8 -*-
"""스킬이 부르는 점검 스크립트 시험(모의 과제팩 결과로)."""
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
S = ROOT / "scripts"


def run(*args, ok=(0,)):
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=ROOT, timeout=600)
    assert r.returncode in ok, r.stdout[-2000:] + r.stderr[-2000:]
    return r.stdout


def test_trap_scan_finds_planted_traps(out_dir):
    run(S / "trap_scan.py", "--store", out_dir / "store.sqlite", "--out", out_dir)
    text = (out_dir / "traps.md").read_text(encoding="utf-8")
    for must in ("C007", "C005", "ABS-HG-0780", "담당자08", "2배"):
        assert must in text, must


def test_leak_test_passes(out_dir):
    out = run(S / "leak_test.py", "--store", out_dir / "store.sqlite", "--origins", "2026-04")
    assert "누출 없음" in out


def test_check_submission_catches_errors(out_dir, tmp_path):
    tpl = next((ROOT / "data" / "sample" / "mock_pack").rglob("*제출양식*1*.csv"))
    good = out_dir / "submission_task1.csv"
    assert "제출 가능" in run(S / "check_submission.py", good, "--template", tpl)
    bad = pd.read_csv(good, encoding="utf-8-sig")
    bad.loc[0, "P50"] = -5
    bad.loc[1, ["P10", "P90"]] = bad.loc[1, ["P90", "P10"]].values
    bad = bad.drop(index=2)
    p = tmp_path / "bad.csv"
    bad.to_csv(p, index=False, encoding="utf-8-sig")
    out = run(S / "check_submission.py", p, "--template", tpl, ok=(1,))
    assert "빠진 행 1개" in out and "음수" in out and "순서가 깨진" in out


def test_autopsy_impact_figures_eval(out_dir):
    run(S / "error_autopsy.py", "--out", out_dir)
    assert (out_dir / "error_autopsy.md").exists()
    out = run(S / "impact_calc.py", "--out", out_dir)
    assert "안전재고" in out and "가정" in out
    run(S / "make_figures.py", "--out", out_dir)
    assert len(list((out_dir / "figures").glob("*.png"))) >= 3
    out = run(S / "eval_agent.py", "--out", out_dir)
    assert "통과" in out
