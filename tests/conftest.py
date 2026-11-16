# -*- coding: utf-8 -*-
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def out_dir(tmp_path_factory):
    """모의 과제팩으로 전체 파이프라인을 한 번 돌린 결과 폴더(모든 테스트가 같이 쓴다)."""
    from adapters.mock_pack import build
    from kit import pipeline
    out = tmp_path_factory.mktemp("outputs")
    raw = ROOT / "data" / "sample" / "mock_pack"
    t1 = next(raw.rglob("*제출양식*1*.csv"))
    t2 = next(raw.rglob("*제출양식*2*.csv"))
    pipeline.run(build(raw), None, out_dir=out, template1=t1, template2=t2, verbose=False)
    return out
