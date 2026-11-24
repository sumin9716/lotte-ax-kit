"""품질 게이트: 근거·시나리오·캘린더·통계 정합성 검사 + '검증 부채' 현황판.

  python scripts/check.py            # 문제 있으면 종료 코드 1
  python scripts/check.py --strict   # 스니펫 근거, 미검증 가정, 미구현 엔진이 남아 있으면 실패 처리
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))  # PYTHONPATH 없이도 실행되게

from sense27 import evidence, scenarios, series, tools  # noqa: E402


def _implemented(name: str, args: dict) -> bool:
    return not tools.dispatch(name, args).get("not_implemented")


def main() -> int:
    strict = "--strict" in sys.argv
    probs: list[str] = []

    cards = evidence.load_evidence()
    probs += evidence.validate_evidence(cards)
    ids = {c["id"] for c in cards}
    if not any(c["stance"] == "counter" for c in cards):
        probs.append("반대 근거(stance=counter) 카드가 한 건도 없음")

    doc = scenarios.load()
    probs += scenarios.validate(doc, ids)
    unverified = scenarios.unverified(doc)

    cal = yaml.safe_load((ROOT / "data" / "calendar" / "events_2027.yaml").read_text(encoding="utf-8"))
    for e in cal["events"]:
        if not (e["start"] <= e["end"] and e["start"].startswith("2027")):
            probs.append(f"{e['id']}: 날짜 범위 오류")
        if e.get("evidence") and e["evidence"] not in ids:
            probs.append(f"{e['id']}: 존재하지 않는 근거 id {e['evidence']}")
    cal_unverified = sum(1 for e in cal["events"] if e.get("verified") is False)

    for name, (_, _, source, _) in series.CATALOG.items():
        if source not in ids:
            probs.append(f"시계열 {name}: 출처 근거 id {source} 없음")

    engine = {"① 전망 엔진": _implemented("run_forecast", {"scenario_id": doc["scenarios"][0]["id"]}),
              "② 판정 도구": _implemented("judge_now", {})}

    by_ver = collections.Counter(c["verification"] for c in cards)
    no_date = sum(1 for c in cards if c.get("published") is None)
    print(f"근거 카드 {len(cards)}건 — " + ", ".join(f"{k} {v}" for k, v in sorted(by_ver.items())) + f", 게시일 미확인 {no_date}")
    print(f"반대 근거 {sum(1 for c in cards if c['stance'] == 'counter')}건")
    print(f"가정 {len(doc['parameters'])}개 중 미검증 {len(unverified)}개: {', '.join(unverified) or '-'}")
    print(f"시나리오 {len(doc['scenarios'])}개, 미해결 질문 {len(doc['open_questions'])}개")
    print(f"캘린더 미검증 일정 {cal_unverified}/{len(cal['events'])}")
    print("통계 최신 월: 생산 " + series.ym(max(series.meti('production'))) + ", 수입 " + series.ym(max(series.imports()))
          + ", 한국 ABS 수출 " + series.ym(max(series.kr_abs_exports())))
    for label, ok in engine.items():
        print(f"{label}: {'구현됨' if ok else '미구현 (make accept로 합격 기준 확인)'}")

    if strict:
        if by_ver.get("snippet_only"):
            probs.append(f"[strict] 스니펫만 확인한 근거 {by_ver['snippet_only']}건")
        if unverified:
            probs.append(f"[strict] 미검증 가정 {len(unverified)}개")
        for label, ok in engine.items():
            if not ok:
                probs.append(f"[strict] {label} 미구현")

    if probs:
        print(f"\n문제 {len(probs)}건:")
        for p in probs:
            print(" -", p)
        return 1
    print("\n통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
