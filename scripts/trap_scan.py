#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""숨은 함정 찾기: 표준 테이블을 업무 관점에서 훑어 '예측을 틀리게 만드는 자료의 사정'을 찾는다.

    scripts/py scripts/trap_scan.py                      # outputs/store.sqlite 기준
    scripts/py scripts/trap_scan.py --adapter adapters.contest --raw data/raw
결과: outputs/traps.md (항목마다 근거 숫자와 처리 제안). 고치지는 않는다.
"""
import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

from _common import add_source_args, load, normal_sales
from kit.core import md_table

KEYWORDS = r"인상|인하|선발주|선구매|재고|단종|전환|합병|흡수|이관|통합|신규|프로젝트|파업|보수|차질|이월|감산|증산|L/C|2배|급증|급감"


def section(title, rows, note, cols=None):
    if rows is None or (hasattr(rows, "__len__") and len(rows) == 0):
        return []
    body = md_table(rows if cols is None else rows[cols]) if isinstance(rows, pd.DataFrame) else "\n".join(f"- {r}" for r in rows)
    return [f"## {title}", "", body, "", f"**처리 제안:** {note}", ""]


def main():
    ap = argparse.ArgumentParser(description="숨은 함정 찾기")
    add_source_args(ap)
    ap.add_argument("--origin", default=None, help="예측 원점(기본: 실적 마지막 달)")
    a = ap.parse_args()
    T = load(a)
    s = normal_sales(T)
    last = s["월"].max()
    origin = pd.Period(a.origin, "M") if a.origin else last
    out, found = [f"# 숨은 함정 점검 (원점 {origin})", ""], []
    m = s.groupby("월")["톤"].sum().sort_index()

    # 1. 마지막 달이 덜 집계됐나
    if len(m) >= 13:
        prev6, ly = m.iloc[-7:-1].median(), m.get(last - 12, np.nan)
        r6, rly = m[last] / prev6, (m[last] / ly if ly == ly and ly else np.nan)
        if r6 < 0.7 or (rly == rly and rly < 0.7):
            found.append("마지막 달 덜 집계 의심")
            out += section("마지막 달이 덜 집계됐을 수 있음", [f"{last} 합계 {m[last]:,.0f}톤 = 직전 6개월 중앙값의 {r6:.0%}, 전년 같은 달의 {rly:.0%}"],
                           "마감 여부를 확인하고, 미마감이면 원점을 한 달 앞당기거나 그 달을 제외한다.")

    # 2. 거래처가 끊기고 다른 거래처가 늘어난 달(합병·코드 변경 후보)
    if "거래처코드" in s.columns:
        c = s.groupby(["거래처코드", "월"])["톤"].sum().unstack(fill_value=0.0)
        endm = {k: r[r > 0].index.max() for k, r in c.iterrows() if (r > 0).any()}
        rows = []
        for k, e in endm.items():
            if e >= last - 2:
                continue  # 아직 거래 중
            vol = c.loc[k, e - 5:e].mean()
            for k2 in c.index:
                if k2 == k or e + 1 not in c.columns or e - 2 not in c.columns:
                    continue
                before = c.loc[k2, max(c.columns[0], e - 5):e].mean()
                after = c.loc[k2, e + 1:min(last, e + 4)].mean()
                if before > 0 and after - before > 0.5 * vol and vol > 0:
                    rows.append({"끊긴 거래처": k, "마지막 거래월": str(e), "최근 평균(톤)": vol, "늘어난 거래처": k2,
                                 "증가(톤/월)": after - before})
        cm = T.customer if T.has("customer") else None
        notes = []
        if cm is not None:
            txt = cm.apply(lambda r: " ".join(str(v) for v in r if v == v), axis=1)
            notes = [t[:120] for t in txt[txt.str.contains("합병|흡수|이관|통합|변경")]]
        if rows or notes:
            found.append("거래처 합병·코드 변경")
            df = pd.DataFrame(rows).sort_values("증가(톤/월)", ascending=False).head(10) if rows else None
            out += section("거래처가 끊기고 다른 거래처가 늘어난 달(합병·코드 변경 후보)", df if df is not None else notes,
                           "마스터 비고로 확인되면 customer_merge(구코드, 신코드, 적용월)에 넣는다. 거래처 단위 예측(과제 2 유형)에서 특히 중요.")
            if df is not None and notes:
                out += ["마스터 비고:", ""] + [f"- {n}" for n in notes] + [""]

    # 3. 품목 교체(스펙 전환) 후보
    if "품목코드" in s.columns:
        g = s.groupby(["품목코드", "월"])["톤"].sum().unstack(fill_value=0.0)
        first = {k: r[r > 0].index.min() for k, r in g.iterrows() if (r > 0).any()}
        endm = {k: r[r > 0].index.max() for k, r in g.iterrows() if (r > 0).any()}
        new = [k for k, f in first.items() if f > s["월"].min() + 6]
        gone = [k for k, e in endm.items() if e < last - 1]
        fam = s.drop_duplicates("품목코드").set_index("품목코드")["제품군"]
        rows = [{"품목": k, "구분": "신규", "시작월": str(first[k]), "제품군": fam.get(k)} for k in new] + \
               [{"품목": k, "구분": "중단", "종료월": str(endm[k]), "제품군": fam.get(k)} for k in gone]
        if rows:
            found.append("품목 신규·중단")
            out += section("새로 나오거나 끊긴 품목(스펙 전환·단종 후보)", pd.DataFrame(rows).fillna(""),
                           "같은 고객·용도의 신규/중단이 짝이면 전환(램프)이다. 스펙 표 비고와 맞춰 spec에 효력 기간(시작월·종료월)으로 넣는다.")

    # 4. 가격 공지: 적용까지 2개월 이상 남은 공지(선구매가 예측 기간에 들어옴)
    if T.has("price_notice"):
        n = T.price_notice.copy()
        n["간격"] = [(u - a).n for a, u in zip(n["공지월"], n["적용월"])]
        hot = n[(n["공지월"] <= origin) & (n["적용월"] > origin)]
        far = n[n["간격"] >= 2]
        if len(hot) or len(far):
            found.append("가격 공지 시차")
            rows = pd.concat([hot.assign(구분="예측 기간에 적용"), far.assign(구분="공지→적용 2개월 이상")]).drop_duplicates(["공지월", "적용월", "제품군"])
            rows = rows.assign(공지월=rows["공지월"].map(str), 적용월=rows["적용월"].map(str), 변동률=rows["변동률"].map(lambda v: f"{v:+.0%}"))
            out += section("예측 기간에 걸리는 가격 공지", rows[["구분", "공지월", "적용월", "제품군", "변동률", "간격"]],
                           "적용 전월(선구매)과 적용월(반동)을 사건으로 표시하고 +가격공지 단계가 그 달을 다루는지 확인한다. 과거에 간격 2개월 이상 공지가 드물면 효과 추정이 불안정하다.")

    # 5. 공급 이슈: 원점 달·직전 달의 제약(이월 물량)
    if T.has("supply_issue"):
        si = T.supply_issue[(T.supply_issue["발생월"] >= origin - 2)]
        if len(si):
            found.append("최근 공급 제약")
            out += section("최근 공급 제약(다음 달로 넘어갈 물량)", si.assign(발생월=si["발생월"].map(str)),
                           "원점 달 제약이면 +공급보정 단계가 이월 물량을 M+1에 더하는지 확인한다.")

    # 6. 설명 안 되는 급변(사건 없는 달의 큰 변화)
    keys = [k for k in ("예측단위", "제품군") if k in s.columns]
    if keys:
        q = s.groupby(keys + ["월"])["톤"].sum().unstack(fill_value=0.0)
        big = q[q.sum(axis=1) > q.sum(axis=1).quantile(0.5)]
        ev = set()
        if T.has("price_notice"):
            for u, f in zip(T.price_notice["적용월"], T.price_notice["제품군"]):
                ev |= {(u - 1, f), (u, f)}
        if T.has("supply_issue"):
            for mm, f in zip(T.supply_issue["발생월"], T.supply_issue["제품군"]):
                ev |= {(mm, f), (mm + 1, f)}
        rows = []
        for idx, r in big.iterrows():
            base = r.rolling(3, min_periods=2).median().shift(1)
            ratio = r / base.replace(0, np.nan)
            for mm, v in ratio.items():
                if v == v and (v > 1.8 or v < 0.45) and mm.month not in (12, 1):
                    f = idx[keys.index("제품군")] if "제품군" in keys else None
                    if (mm, f) not in ev:
                        rows.append({**dict(zip(keys, idx if isinstance(idx, tuple) else (idx,))), "월": str(mm), "톤": r[mm], "직전3개월 중앙값 대비": f"{v:.0%}"})
        if rows:
            found.append("설명 안 되는 급변")
            out += section("사건 없이 크게 튄 달(상위 15)", pd.DataFrame(rows).head(15),
                           "자료 오류(중복·단위)인지, 기록 안 된 사건(프로젝트·재고 조정)인지 메모·원본 행으로 확인한다. 오류면 정제, 사건이면 사건 표에 추가.")

    # 7. 반품·샘플·중복 잔여
    if "구분" in T.sales.columns:
        k = T.sales["구분"].value_counts()
        if (k.drop("정상", errors="ignore") > 0).any():
            found.append("반품·샘플")
            out += section("정상 판매가 아닌 행", [f"{i}: {int(v)}행, {T.sales.loc[T.sales['구분'] == i, '톤'].sum():,.1f}톤" for i, v in k.items() if i != "정상"],
                           "예측 대상(정상 판매)에서 빼고, 과제 정의가 '순매출'이면 반품을 다시 반영할지 확인한다.")
    cols = [c for c in ("월", "거래처코드", "품목코드", "톤") if c in s.columns]
    dup = s.duplicated(cols, keep=False) & (s["톤"] > 0)
    if dup.sum():
        found.append("겹치는 행")
        out += section("같은 달·거래처·품목·물량이 겹치는 행", [f"{int(dup.sum())}행 (완전 중복이 아니라 다른 열만 다른 경우 포함)"],
                       "원본 행 번호(원본행)로 열어 보고, 분할 출하인지 중복 입력인지 확인한다.")

    # 8. 담당자 교체(FCST 편향이 바뀌는 지점)
    if T.has("fcst"):
        f = T.fcst.groupby(["거래처코드", "작성월"])["담당자"].first().unstack()
        ch = []
        for cc, r in f.iterrows():
            r = r.dropna()
            for i in range(1, len(r)):
                if r.iloc[i] != r.iloc[i - 1]:
                    ch.append({"거래처": cc, "월": str(r.index[i]), "이전": r.iloc[i - 1], "이후": r.iloc[i]})
        if ch:
            found.append("담당자 교체")
            out += section("담당자가 바뀐 거래처", pd.DataFrame(ch), "편향 보정은 담당자별로 잰다. 교체 전 이력으로 새 담당자를 보정하지 않는다(표본이 적으면 모형 쪽 가중을 높인다).")

    # 9. 최근 메모의 신호·함정 문장
    if T.has("memo"):
        mm = T.memo.copy()
        mm["월"] = mm["작성일"].map(lambda v: pd.Period(str(v)[:7], "M"))
        hit = mm[(mm["월"] >= origin - 2) & mm["내용"].astype(str).str.contains(KEYWORDS)]
        if len(hit):
            found.append("최근 메모 신호")
            out += section("최근 3개월 메모 중 수요에 영향을 줄 문장", hit[[c for c in ("작성일", "담당자", "거래처코드", "구분", "내용") if c in hit.columns]],
                           "메모는 기대일 수 있다(예: '성사되면 2배'). 과거 비슷한 메모가 실적으로 이어졌는지 확인한 뒤에만 숫자로 쓴다.")

    # 10. 스펙·마스터 비고 속 날짜(효력 기간 규칙 필요)
    notes = []
    for name in ("spec", "item", "customer", "end_customer"):
        if T.has(name):
            df = T[name]
            for col in [c for c in df.columns if c in ("비고", "근거")]:
                for v in df[col].dropna().astype(str):
                    if re.search(r"20\d{2}[-./년]\s?\d{1,2}", v):
                        notes.append(f"{name}: {v[:120]}")
    if notes:
        found.append("비고 속 날짜")
        out += section("비고에 날짜가 적힌 기준 정보(규칙으로 옮길 것)", sorted(set(notes))[:20],
                       "효력 기간이 있는 규칙(spec의 시작월·종료월, customer_merge)으로 옮기고 근거 문장을 어댑터 주석에 남긴다.")

    # 11. 시점 규칙 위반 가능성(원점 뒤 정보)
    late = []
    for name, col in (("plan", "작성월"), ("fcst", "작성월"), ("price_notice", "공지월"), ("indicators", "발표월"), ("backlog", "기준월")):
        if T.has(name) and col in T[name].columns:
            k = int((T[name][col] > origin).sum())
            if k:
                late.append(f"{name}.{col} > 원점: {k}행")
    if late:
        found.append("원점 뒤 정보")
        out += section("원점 뒤에 생긴 정보", late, "과거 검증·예측에서 자동으로 빠지는지 scripts/leak_test.py 로 확인한다.")

    head = [f"찾은 항목 {len(found)}개: " + (", ".join(found) if found else "없음"), ""]
    text = "\n".join(out[:2] + head + out[2:])
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "traps.md").write_text(text, encoding="utf-8")
    print(text[:4000])
    print(f"\n저장: {Path(a.out) / 'traps.md'}")


if __name__ == "__main__":
    main()
