# -*- coding: utf-8 -*-
"""한 번에 돌리기: 표준 테이블 → 예측(사다리) → 과거 검증 → 구간 → 경고 → (FCST 보정) → 파일.

화면(app.py)과 Agent 도구(tools.py)는 여기서 만든 outputs/ 파일을 읽는다.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest as B
from . import fcst as F
from . import intervals as I
from .core import P, Tables, md_table, wape
from .io import read_csv_any
from .models import FINAL, STEPS, forecast_ladder, steps_available
from .store import save_tables


def fill_template(template, df: pd.DataFrame, value_cols) -> tuple[pd.DataFrame, dict]:
    """제출 양식(CSV)의 행 순서·열 이름 그대로 값을 채운다. 양식에 없는 행은 버리고, 빠진 행은 0으로 채운다."""
    t = read_csv_any(template)
    t.columns = [str(c).strip() for c in t.columns]
    keys = [c for c in t.columns if c not in value_cols]
    d = df.copy()
    for k in keys:
        d[k] = d[k].map(str).str.strip()
        t[k] = t[k].map(lambda v: str(v).strip())
    if "대상월" in keys:  # '2026-11', '202611', '2026.11' 모두 같은 달로
        from .clean import to_period
        t["_m"], d["_m"] = t["대상월"].map(lambda v: str(to_period(v))), d["대상월"].map(lambda v: str(to_period(v)))
        jk = ["_m"] + [k for k in keys if k != "대상월"]
    else:
        jk = keys
    m = t[keys + (["_m"] if "_m" in t.columns else [])].merge(d[jk + list(value_cols)], on=jk, how="left")
    info = {"양식 행": len(t), "채운 행": int(m[value_cols[0]].notna().sum()), "빈 행(0으로 채움)": int(m[value_cols[0]].isna().sum())}
    m[list(value_cols)] = m[list(value_cols)].fillna(0.0).round(2)
    return m[keys + list(value_cols)], info


def run(T: Tables, origin=None, keys=("예측단위", "제품군"), horizons=(1, 2, 3), out_dir="outputs", n_backtest: int = 18,
        template1=None, template2=None, fcst_keys=("거래처코드", "제품군"), verbose=True) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    say = print if verbose else (lambda *a, **k: None)
    keys, horizons = list(keys), list(horizons)
    origin = P(origin) if origin else T.sales["월"].max()
    problems = T.validate()
    say(f"[1/6] 표준 테이블 점검: {'통과' if not problems else problems}")
    save_tables(T, out / "store.sqlite")

    say(f"[2/6] 예측: 원점 {origin}, 단위 {keys}, 차수 {horizons}")
    fc = forecast_ladder(T, origin, keys, horizons)
    origins = [o for o in B.default_origins(T, n_backtest) if o < origin]
    say(f"[3/6] 과거 검증: 원점 {origins[0]}~{origins[-1]} ({len(origins)}개)")
    bt = B.rolling(T, origins, keys, horizons, progress=verbose)
    ladder = B.ladder_table(bt)

    say("[4/6] 예측 구간과 경고")
    bt["사건"] = I.event_flags(T, bt, keys)
    cal = I.calibrate(bt, keys)
    split = origins[len(origins) // 2] if len(origins) >= 8 else None
    cov = I.coverage_check(bt, keys, split) if split is not None else {}
    fc["사건"] = I.event_flags(T, fc, keys, origin)
    fc = I.apply(fc, cal)
    al = I.alerts(fc, keys)

    files = {}
    fc.assign(대상월=fc["대상월"].map(str)).round(2).to_csv(out / "forecast.csv", index=False, encoding="utf-8-sig")
    bt.assign(원점=bt["원점"].map(str), 대상월=bt["대상월"].map(str)).round(2).to_csv(out / "backtest.csv", index=False, encoding="utf-8-sig")
    ladder.to_csv(out / "ladder.csv", index=False, encoding="utf-8-sig")
    al.assign(대상월=al["대상월"].map(str)).round(1).to_csv(out / "alerts.csv", index=False, encoding="utf-8-sig")
    files.update(forecast=out / "forecast.csv", backtest=out / "backtest.csv", ladder=out / "ladder.csv", alerts=out / "alerts.csv")
    if template1:
        sub, info = fill_template(template1, fc.assign(대상월=fc["대상월"].map(str)), ["P10", "P50", "P90"])
        sub.to_csv(out / "submission_task1.csv", index=False, encoding="utf-8-sig")
        files["submission_task1"] = out / "submission_task1.csv"
        say(f"      제출 파일 1: {info}")

    res2 = {}
    if T.has("fcst"):
        say("[5/6] 영업 FCST 진단·보정")
        T2 = F.apply_merges(T)
        dg = F.diagnose(T2)
        fo = [o for o in origins if o >= T2.fcst["작성월"].min() + 12][-11:]
        fbt = F.backtest(T2, fo, list(fcst_keys))
        fw = F.fva_weights(fbt)
        h = F.with_actuals(T2, list(fcst_keys))
        rep = F.rep_debiased(T2, h, origin, list(fcst_keys))
        model2 = forecast_ladder(T2, origin, list(fcst_keys), horizons)
        comb = F.combine(rep, model2, fw["가중치(선별)"].to_dict(), list(fcst_keys))
        comb["차수"] = comb["대상월"].map(lambda t: (t - origin).n)
        # 구간: 결합값의 과거 오차로 맞춘다
        w = fbt["담당자"].map(fw["가중치(선별)"]).fillna(0.0)
        fbt["예측"] = w * fbt["편향보정"] + (1 - w) * fbt["모형"]
        cal2 = I.calibrate(fbt, list(fcst_keys))
        cg = comb.groupby(list(fcst_keys) + ["대상월", "차수"], as_index=False)[["FCST_톤", "편향보정", "모형", "보정FCST"]].sum(min_count=1)
        cg = I.apply(cg.assign(예측=cg["보정FCST"]), cal2)
        dg["담당자x차수"].to_csv(out / "fcst_diagnosis.csv", index=False, encoding="utf-8-sig")
        if "상황별_표" in dg:
            dg["상황별_표"].round(1).to_csv(out / "fcst_situations.csv", encoding="utf-8-sig")
        fw.to_csv(out / "fcst_weights.csv", encoding="utf-8-sig")
        cg.assign(대상월=cg["대상월"].map(str)).round(2).to_csv(out / "fcst_corrected.csv", index=False, encoding="utf-8-sig")
        files.update(fcst_diagnosis=out / "fcst_diagnosis.csv", fcst_weights=out / "fcst_weights.csv", fcst_corrected=out / "fcst_corrected.csv")
        if template2:
            sub2, info2 = fill_template(template2, cg.assign(대상월=cg["대상월"].map(str)), ["보정FCST", "P10", "P90"])
            sub2.to_csv(out / "submission_task2.csv", index=False, encoding="utf-8-sig")
            files["submission_task2"] = out / "submission_task2.csv"
            say(f"      제출 파일 2: {info2}")
        res2 = {"diagnosis": dg, "weights": fw, "corrected": cg, "fcst_backtest": fbt}
    else:
        say("[5/6] 영업 FCST 자료 없음 → 건너뜀")

    say("[6/6] 요약 보고서")
    meta = {"원점": str(origin), "단위": keys, "차수": horizons, "과거검증_원점": [str(o) for o in origins],
            "구간_배수": cal.get("배수"), "구간_점검": cov, "단계_사용": steps_available(T, keys),
            "생성": dt.datetime.now().isoformat(timespec="seconds")}
    (out / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    report = _report(T, fc, ladder, al, cov, meta, res2)
    (out / "report.md").write_text(report, encoding="utf-8")
    files.update(report=out / "report.md", meta=out / "run_meta.json")
    say(f"완료: {out}/ 에 {len(files)}개 파일")
    return {"forecast": fc, "backtest": bt, "ladder": ladder, "alerts": al, "calibration": cal, "coverage": cov,
            "meta": meta, "files": files, **res2}


def _report(T, fc, ladder, al, cov, meta, res2) -> str:
    lines = [f"# 실행 요약 (원점 {meta['원점']})", "",
             f"- 예측 단위: {', '.join(meta['단위'])} · 차수: {meta['차수']} · 과거 검증 원점 {len(meta['과거검증_원점'])}개",
             f"- 다음 {len(meta['차수'])}개월 예측 합계: {fc[FINAL].sum():,.0f}톤"]
    used = [k for k, v in meta["단계_사용"].items() if v]
    unused = [k for k, v in meta["단계_사용"].items() if not v]
    lines += [f"- 쓴 신호: {', '.join(used) or '없음'}" + (f" · 자료가 없어 건너뛴 신호: {', '.join(unused)}" if unused else ""), ""]
    if "cleaning_log" in T and T["cleaning_log"] is not None:
        lines += ["## 정제 기록", "", md_table(T["cleaning_log"]), ""]
    lines += ["## 사다리: 신호를 하나씩 더할 때의 과거 검증 오차(%)", "", md_table(ladder), "",
              "WAPE = Σ|예측−실적| ÷ Σ실적. Bias가 +면 과대 예측.", ""]
    if cov:
        lines += ["## 예측 구간 점검(앞 원점으로 맞추고 뒤 원점에서 확인)", "",
                  f"- 실적이 P10~P90 안에 든 비율: {cov['포함률']:.0%} (목표 80%) · 차수별 {', '.join(f'M+{h} {v:.0%}' for h, v in cov['차수별'].items())}",
                  f"- 구간 폭 ÷ 실적: {cov['구간폭÷실적']:.0%}", ""]
    totals = fc.groupby("대상월")[[FINAL, "P10", "P90"]].sum()
    lines += ["## 대상월별 합계(톤)", "", md_table(totals.reset_index().assign(대상월=lambda d: d["대상월"].map(str)), "{:,.0f}"), ""]
    lines += ["## 확인이 필요한 예측(상위 10)", "", md_table(al.head(10).assign(대상월=lambda d: d["대상월"].map(str))) if len(al) else "(없음)", ""]
    if res2:
        lines += ["## 영업 FCST: 담당자별 과거 정확도와 결합 가중치", "", md_table(res2["weights"].reset_index()), "",
                  "가중치(선별)은 과거에 모형보다 정확했던 담당자만 0보다 크다.", ""]
        if "상황별_표" in res2["diagnosis"]:
            lines += ["## 영업 FCST: 상황별 M+1 편향(%)", "", md_table(res2["diagnosis"]["상황별_표"].round(1).reset_index()), ""]
    return "\n".join(lines)
