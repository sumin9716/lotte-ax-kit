# -*- coding: utf-8 -*-
"""수요예측 Agent 화면.  실행: streamlit run app.py   (먼저 python scripts/run_pipeline.py)"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from kit.agent.loop import Agent  # noqa: E402
from kit.agent.providers import make_provider  # noqa: E402
from kit.models import STEP_NOTES  # noqa: E402
from kit.tools import Workspace  # noqa: E402

OUT = Path(os.getenv("KIT_OUT", ROOT / "outputs"))
INK, INK2, MUTED, GRID, BASE = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
BLUE, ORANGE, SURFACE = "#2a78d6", "#eb6834", "#fcfcfb"

st.set_page_config(page_title="첨단소재 수요예측", page_icon="📈", layout="wide")
st.markdown("""<style>
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
.small {color:#52514e; font-size:0.85rem;}
</style>""", unsafe_allow_html=True)


def theme(chart: alt.Chart) -> alt.Chart:
    return (chart.configure(background=SURFACE, font="system-ui, -apple-system, 'Segoe UI', sans-serif")
            .configure_axis(labelColor=MUTED, titleColor=INK2, gridColor=GRID, domainColor=BASE, tickColor=BASE,
                            labelFontSize=11, titleFontSize=11, titleFontWeight="normal")
            .configure_legend(labelColor=INK2, titleColor=INK2, orient="top", title=None)
            .configure_view(stroke=None))


def fmt_band_mult(meta: dict | None) -> str:
    """run_meta의 '구간_배수'를 문구로. 없거나 형식이 이상하면 빈 문자열."""
    v = meta.get("구간_배수") if isinstance(meta, dict) else None
    if isinstance(v, bool) or v is None:
        return ""
    if isinstance(v, (int, float)):
        return f"구간 배수 {v:g}"
    if isinstance(v, dict):
        parts = []
        # 차수 키는 JSON을 거쳐 문자열('1', '2')로 온다. 숫자가 아닌 키는 건너뛴다.
        for k in sorted(v, key=lambda x: int(x) if str(x).isdecimal() else 99):
            x = v[k]
            if isinstance(x, (int, float)) and not isinstance(x, bool) and str(k).isdecimal():
                parts.append(f"M+{int(k)} {x:g}")
        return "차수별 구간 배수: " + " · ".join(parts) if parts else ""
    return ""


@st.cache_resource(show_spinner=False)
def load_ws(path: str, stamp: float) -> Workspace:
    return Workspace(path)


if not (OUT / "forecast.csv").exists():
    st.error("예측 결과가 없어요. 터미널에서 `python scripts/run_pipeline.py` 를 먼저 실행해 주세요.")
    st.stop()
ws = load_ws(str(OUT), (OUT / "forecast.csv").stat().st_mtime)
fc, bt, ladder, alerts, meta = ws.fc, ws.bt, ws.ladder, ws.alerts, ws.meta
U = ws.keys[0]

# ------------------------------------------------------------------ 사이드바
with st.sidebar:
    st.subheader("실행 정보")
    st.write(f"원점(마지막 실적월): **{meta.get('원점')}**")
    st.write(f"예측 단위: {' × '.join(ws.keys)}")
    st.write(f"과거 검증 원점: {len(meta.get('과거검증_원점', []))}개")
    st.caption(f"생성: {meta.get('생성', '')}")
    st.divider()
    st.subheader("Agent 연결")
    choice = st.selectbox("모델 제공자", ["auto", "openai", "anthropic", "offline"],
                          help="auto: OpenAI 키 → Anthropic 키 → 오프라인(규칙) 순서")
    default_model = {"openai": os.getenv("OPENAI_MODEL", "gpt-6.1-sol"), "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")}
    model = st.text_input("모델 이름", value=default_model.get(choice, ""), disabled=choice in ("auto", "offline"))
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        st.caption(f"{k}: {'설정됨 ✓' if os.getenv(k) else '없음'}")
    if st.button("결과 다시 읽기"):
        st.cache_resource.clear()
        st.rerun()

tab_over, tab_fc, tab_alert, tab_agent, tab_data = st.tabs(["개요", "예측", "경고·승인", "Agent", "자료"])

# ------------------------------------------------------------------ 개요
with tab_over:
    final = ladder.iloc[-1]
    base = ladder[ladder["단계"] == "전년동월"].iloc[0] if (ladder["단계"] == "전년동월").any() else ladder.iloc[0]
    sales = ws.T.sales
    sales = sales[sales["구분"].fillna("정상") == "정상"] if "구분" in sales.columns else sales
    by_month = sales.groupby(sales["월"].map(str))["톤"].sum()
    months = sorted(fc["대상월"].unique())
    ly = sum(by_month.get(str(pd.Period(m, "M") - 12), 0.0) for m in months)
    cov = meta.get("구간_점검", {}) or {}
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"예측 합계 ({months[0]}~{months[-1]})", f"{fc['P50'].sum():,.0f}톤",
              f"{fc['P50'].sum() / ly - 1:+.1%} 전년 동기 대비" if ly else None, delta_color="off")
    c2.metric("과거 검증 오차(WAPE)", f"{final['WAPE']:.1f}%", f"{final['WAPE'] - base['WAPE']:+.1f}%p vs 전년동월 방식",
              delta_color="inverse")
    c3.metric("구간 포함률(사후 점검, 목표 80%)", f"{cov.get('포함률', float('nan')):.0%}" if cov else "—",
              help="점검 기간의 매 원점마다, 그 시점까지 실적이 나온 과거 검증 결과만으로 구간 폭(배수)을 다시 맞춘 뒤, 실적이 P10~P90에 든 비율이에요. 실제 운영처럼 매달 다시 맞추는 방식이에요."
                   + (f" {fmt_band_mult(meta)}" if fmt_band_mult(meta) else ""))
    c4.metric("확인이 필요한 예측", f"{len(alerts) if alerts is not None else 0}건")

    left, right = st.columns([1.1, 1])
    with left:
        st.markdown("**신호를 하나씩 더할 때의 과거 검증 오차**")
        lad = ladder.copy()
        lad["구분"] = lad["단계"].map(lambda s: "비교 기준선" if s in ("전년동월", "최근3개월평균") else "예측 단계")
        lad["뜻"] = lad["단계"].map(STEP_NOTES).fillna("")
        lad["표시"] = ""
        lad.loc[lad.index[[0, -1]], "표시"] = lad.loc[lad.index[[0, -1]], "WAPE"].map(lambda v: f"{v:.1f}%")
        bars = alt.Chart(lad).mark_bar(cornerRadiusEnd=4, height=14).encode(
            y=alt.Y("단계:N", sort=list(lad["단계"]), title=None, axis=alt.Axis(labelOverlap=False, labelLimit=140)),
            x=alt.X("WAPE:Q", title="WAPE(%) — 낮을수록 좋음"),
            color=alt.Color("구분:N", scale=alt.Scale(domain=["비교 기준선", "예측 단계"], range=[BASE, BLUE])),
            tooltip=["단계", alt.Tooltip("WAPE:Q", format=".1f"), alt.Tooltip("Bias:Q", format="+.1f"), "뜻"])
        text = alt.Chart(lad).mark_text(align="left", dx=4, color=INK2).encode(
            y=alt.Y("단계:N", sort=list(lad["단계"])), x="WAPE:Q", text="표시:N")
        st.altair_chart(theme((bars + text).properties(height=34 * len(lad) + 20)), width="stretch")
        st.dataframe(ladder, hide_index=True, width="stretch")
    with right:
        st.markdown("**전체 판매(톤): 실적과 예측(P10~P90)**")
        hist_df = by_month.tail(24).rename("톤").reset_index().rename(columns={"월": "월"})
        hist_df["구분"] = "실적"
        tot = fc.groupby("대상월")[["P10", "P50", "P90"]].sum().reset_index().rename(columns={"대상월": "월", "P50": "톤"})
        tot["구분"] = "예측(P50)"
        last = hist_df.iloc[[-1]].assign(구분="예측(P50)", P10=hist_df["톤"].iloc[-1], P90=hist_df["톤"].iloc[-1])
        line_df = pd.concat([hist_df, last, tot], ignore_index=True)
        line_df["월"] = pd.to_datetime(line_df["월"])
        band = alt.Chart(line_df.dropna(subset=["P10"])).mark_area(opacity=0.18, color=ORANGE).encode(
            x=alt.X("월:T", title=None, axis=alt.Axis(format="%y-%m")), y="P10:Q", y2="P90:Q")
        hover = alt.selection_point(fields=["월"], nearest=True, on="pointerover", empty=False)
        lines = alt.Chart(line_df).mark_line(strokeWidth=2).encode(
            x="월:T", y=alt.Y("톤:Q", title=None, scale=alt.Scale(zero=False)),
            color=alt.Color("구분:N", scale=alt.Scale(domain=["실적", "예측(P50)"], range=[BLUE, ORANGE])),
            strokeDash=alt.condition("datum.구분 == '예측(P50)'", alt.value([5, 3]), alt.value([1, 0])))
        pts = lines.mark_point(size=60, filled=True).encode(
            opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=[alt.Tooltip("월:T", format="%Y-%m"), "구분", alt.Tooltip("톤:Q", format=",.0f"),
                     alt.Tooltip("P10:Q", format=",.0f"), alt.Tooltip("P90:Q", format=",.0f")]).add_params(hover)
        st.altair_chart(theme((band + lines + pts).properties(height=330)), width="stretch")
        report = OUT / "report.md"
        if report.exists():
            with st.expander("실행 요약 보고서(report.md)"):
                st.markdown(report.read_text(encoding="utf-8"))

# ------------------------------------------------------------------ 예측
with tab_fc:
    f1, f2, f3 = st.columns([1, 1, 2])
    units = sorted(fc[U].astype(str).unique())
    unit = f1.selectbox(U, units, index=units.index(next((u for u in units if u in ("가전A사",)), units[0])))
    fams = sorted(fc[fc[U] == unit]["제품군"].unique())
    fam = f2.selectbox("제품군", fams)
    sel = fc[(fc[U] == unit) & (fc["제품군"] == fam)].sort_values("대상월")
    s = sales[(sales[U].astype(str) == unit) & (sales["제품군"] == fam)] if U in sales.columns else sales.iloc[0:0]
    h = s.groupby(s["월"].map(str))["톤"].sum().tail(24).rename("톤").reset_index()
    h["구분"] = "실적"
    p = sel.rename(columns={"대상월": "월", "P50": "톤"})[["월", "톤", "P10", "P90"]].assign(구분="예측(P50)")
    if len(h):
        p = pd.concat([h.iloc[[-1]].assign(구분="예측(P50)", P10=h["톤"].iloc[-1], P90=h["톤"].iloc[-1]), p])
    d = pd.concat([h, p], ignore_index=True)
    d["월"] = pd.to_datetime(d["월"])
    band = alt.Chart(d.dropna(subset=["P10"])).mark_area(opacity=0.18, color=ORANGE).encode(
        x=alt.X("월:T", title=None, axis=alt.Axis(format="%y-%m")), y="P10:Q", y2="P90:Q")
    hover = alt.selection_point(fields=["월"], nearest=True, on="pointerover", empty=False)
    lines = alt.Chart(d).mark_line(strokeWidth=2).encode(
        x="월:T", y=alt.Y("톤:Q", title=None, scale=alt.Scale(zero=False)),
        color=alt.Color("구분:N", scale=alt.Scale(domain=["실적", "예측(P50)"], range=[BLUE, ORANGE])),
        strokeDash=alt.condition("datum.구분 == '예측(P50)'", alt.value([5, 3]), alt.value([1, 0])))
    pts = lines.mark_point(size=60, filled=True).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("월:T", format="%Y-%m"), "구분", alt.Tooltip("톤:Q", format=",.0f"),
                 alt.Tooltip("P10:Q", format=",.0f"), alt.Tooltip("P90:Q", format=",.0f")]).add_params(hover)
    f3.markdown("<div class='small'>단위: 톤. 점선은 예측(P50), 띠는 P10~P90 구간이에요. 사건이 걸린 달은 아래 표의 '사건' 열에 적혀 있어요.</div>",
                unsafe_allow_html=True)
    st.altair_chart(theme((band + lines + pts).properties(height=320)), width="stretch")
    show = ["대상월", "차수", "P10", "P50", "P90", "사건"] + [c for c in ("전년동월", "계절지수", "+가격공지", "+생산계획", "+공급보정", "+수주잔량") if c in sel.columns]
    st.dataframe(sel[show].round(1), hide_index=True, width="stretch")
    m = st.selectbox("근거를 볼 대상월", list(sel["대상월"]))
    ex = ws.call("explain_forecast", {"unit": unit, "family": fam, "target_month": m})
    if "error" not in ex:
        a, b = st.columns([1, 1])
        a.markdown(f"**{ex['대상']}**: P50 {ex['P50']:,.1f}톤 (P10 {ex['P10']:,.1f} ~ P90 {ex['P90']:,.1f})")
        lad_df = pd.DataFrame(ex["사다리"])
        lad_df["기여"] = lad_df["기여"].map(lambda v: "—" if v is None or v != v else f"{v:+,.1f}")
        a.dataframe(lad_df, hide_index=True, width="stretch")
        b.markdown("**근거 자료**")
        for k, v in ex["근거자료"].items():
            if v:
                b.caption(k)
                b.dataframe(pd.DataFrame(v), hide_index=True, width="stretch")

# ------------------------------------------------------------------ 경고·승인
with tab_alert:
    st.markdown("**확인이 필요한 예측** — 물량이 큰 순서. 사람이 확인하고 승인하거나 수정해요.")
    if alerts is None or not len(alerts):
        st.info("경고가 없어요.")
    else:
        st.dataframe(alerts, hide_index=True, width="stretch")
        appr_path = OUT / "approvals.csv"
        with st.form("approve"):
            labels = [f"{r[U]} · {r['제품군']} · {r['대상월']} ({r['예측']:,.0f}톤)" for _, r in alerts.iterrows()]
            i = st.selectbox("대상", range(len(labels)), format_func=lambda k: labels[k])
            c1, c2, c3 = st.columns([1, 1, 2])
            action = c1.radio("조치", ["승인", "수정"], horizontal=True)
            value = c2.number_input("수정값(톤)", value=float(alerts.iloc[i]["예측"]), step=10.0)
            who = c3.text_input("확인자", value="")
            reason = st.text_input("사유(필수)", placeholder="예: 고객 실사 일정으로 12월 입고 축소 확인(통화 11/20)")
            if st.form_submit_button("기록"):
                if not reason.strip():
                    st.warning("사유를 적어 주세요. 사유 없는 수정은 나중에 검증할 수 없어요.")
                else:
                    r = alerts.iloc[i]
                    row = {"기록시각": dt.datetime.now().isoformat(timespec="seconds"), U: r[U], "제품군": r["제품군"],
                           "대상월": r["대상월"], "모형값": round(float(r["예측"]), 1), "조치": action,
                           "확정값": round(float(value if action == "수정" else r["예측"]), 1), "확인자": who, "사유": reason}
                    pd.DataFrame([row]).to_csv(appr_path, mode="a", header=not appr_path.exists(), index=False, encoding="utf-8-sig")
                    st.success("기록했어요.")
        if appr_path.exists():
            ap = pd.read_csv(appr_path, encoding="utf-8-sig")
            st.markdown("**승인·수정 이력** (나중에 실적과 비교해 '사람 수정이 오차를 줄였는지' 확인하는 데 써요)")
            st.dataframe(ap, hide_index=True, width="stretch")
            last = ap.drop_duplicates([U, "제품군", "대상월"], keep="last")
            adj = fc.merge(last[[U, "제품군", "대상월", "확정값"]], on=[U, "제품군", "대상월"], how="left")
            adj["확정P50"] = adj["확정값"].fillna(adj["P50"])
            st.download_button("수정 반영 예측 CSV 받기", adj.drop(columns=["확정값"]).to_csv(index=False).encode("utf-8-sig"),
                               file_name="forecast_confirmed.csv", mime="text/csv")

    # ---------------------------------------------- 생산·구매 권고: 편차 알림 → 권고 계산 → 모의 승인
    st.divider()
    st.markdown("**생산·구매 권고** — 예측 분포로 안전재고·생산·원료 구매를 계산하고, 현행 계획(영업 FCST 기준)과 비교해요. "
                "승인 전에는 계획에 반영하지 않아요.")
    from kit.recommend import Assumptions, recommend, validate  # noqa: E402
    fams = sorted(fc["제품군"].unique())
    p1, p2, p3, p4 = st.columns(4)
    rf = p1.selectbox("제품군", fams, key="rec_fam")
    sl = p2.select_slider("서비스 수준", options=[0.90, 0.95, 0.975, 0.99], value=0.95, format_func=lambda v: f"{v:.1%}")
    lt = p3.number_input("리드타임(개월)", 1, 3, 1)
    batch = p4.number_input("생산 배치(톤)", 10.0, 500.0, 50.0, step=10.0)
    known = st.number_input("월초 재고(톤) — 모르면 0으로 두면 최근 판매 기준 가정값을 써요", 0.0, 1e7, 0.0, step=100.0)
    ra = Assumptions(service_level=float(sl), lead_time=int(lt), batch_t=float(batch),
                     opening_t={rf: float(known)} if known > 0 else {})
    rec = recommend(fc, ws.T, ws.origin, rf, ra)
    if "error" in rec:
        st.error(rec["error"])
    else:
        rdf = pd.DataFrame(rec["권고"])
        for a_ in rec["알림"]:
            st.warning(f"편차 알림: {a_['제품군']} {a_['대상월']} 모델 수요가 현행 계획보다 {a_['수요편차(%)']:+.1f}% → "
                       f"생산 {a_['생산조정(권고−현행)']:+,.0f}톤 조정 권고"
                       + ("" if a_.get("현행계획_출처") == "영업 FCST" else f" (현행 계획 출처: {a_.get('현행계획_출처')})"))
        show = ["대상월", "차수", "수요P50", "현행수요", "수요편차(%)", "안전재고", "월초재고", "권고생산", "현행생산",
                "생산조정(권고−현행)", "월말재고(예상)"]
        st.dataframe(rdf[[c for c in show if c in rdf.columns]], hide_index=True, width="stretch")
        l_, r_ = st.columns([1, 1])
        with l_:
            st.caption("원료 구매 조정(권고 − 현행, 톤)")
            mdf = pd.DataFrame(rec["원료"])
            if len(mdf):
                st.dataframe(mdf.pivot_table(index="대상월", columns="원료", values="구매조정(권고−현행)", aggfunc="sum").round(1),
                             width="stretch")
        with r_:
            st.caption("수요 변화의 기여 요인(신호별 톤, 거래처 합계)")
            pick = st.selectbox("대상월", list(rdf["대상월"]), key="rec_month")
            st.dataframe(pd.DataFrame(rec["요인"].get(f"{rf} {pick}", [])), hide_index=True, width="stretch")
        with st.expander("이 계산의 가정"):
            for n in rec["가정"]:
                st.write("- " + n)
            if rdf.get("월초재고_근거") is not None and rdf["월초재고_근거"].notna().any():
                st.write("- 월초 재고 근거: " + str(rdf["월초재고_근거"].dropna().iloc[0]))
        problems = validate(rec, fc, ra, ws.origin)
        if problems:
            st.error("검증 규칙을 통과하지 못해 승인할 수 없어요:\n- " + "\n- ".join(problems))
        rpath = OUT / "recommend_approvals.csv"
        with st.form("rec_approve"):
            c1, c2, c3, c4 = st.columns([1, 1, 1, 2])
            mon = c1.selectbox("대상월", list(rdf["대상월"]))
            act = c2.radio("조치", ["승인", "반려", "수정"], horizontal=True)
            row_ = rdf[rdf["대상월"] == mon].iloc[0]
            val = c3.number_input("확정 생산(톤)", value=float(row_["권고생산"]), step=float(batch))
            who = c4.text_input("확인자", value="", key="rec_who")
            why = st.text_input("사유(필수)", placeholder="예: 11월 선구매 물량 영업 확인 완료, 실재고 4,200톤 반영", key="rec_why")
            if st.form_submit_button("기록", disabled=bool(problems)):
                if not why.strip():
                    st.warning("사유를 적어 주세요. 사유 없는 결정은 나중에 검증할 수 없어요.")
                else:
                    rec_row = {"기록시각": dt.datetime.now().isoformat(timespec="seconds"), "원점": str(ws.origin),
                               "제품군": rf, "대상월": mon, "권고생산": row_["권고생산"], "현행생산": row_["현행생산"],
                               "조치": act, "확정생산": {"승인": row_["권고생산"], "반려": row_["현행생산"]}.get(act, val),
                               "서비스수준": sl, "리드타임": lt, "확인자": who, "사유": why}
                    pd.DataFrame([rec_row]).to_csv(rpath, mode="a", header=not rpath.exists(), index=False, encoding="utf-8-sig")
                    st.success("기록했어요. 계획 반영은 이 기록을 기준으로 해요.")
        if rpath.exists():
            st.markdown("**권고 승인·반려 이력** (승인 뒤 재고일수·결품 변화와 비교해 권고 품질을 평가하는 데 써요)")
            st.dataframe(pd.read_csv(rpath, encoding="utf-8-sig"), hide_index=True, width="stretch")

# ------------------------------------------------------------------ Agent
with tab_agent:
    if "chat" not in st.session_state:
        st.session_state.chat = []
    examples = ["가전A사 ABS 12월 예측은 왜 이렇게 나왔어?", "과거 검증 결과 보여줘", "확인할 경고 있어?",
                "만약 ABS 가격을 2027-01에 5% 인상하면?", "인상 관련 영업 메모 찾아줘"]
    cols = st.columns(len(examples))
    clicked = None
    for c, q in zip(cols, examples):
        if c.button(q, width="stretch"):
            clicked = q
    box = st.container()
    q = st.chat_input("예측·근거·검증·가정에 대해 물어보세요") or clicked
    with box:
        for msg in st.session_state.chat:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg.get("meta"):
                    st.caption(msg["meta"])
        if q:
            with st.chat_message("user"):
                st.markdown(q)
            prov = make_provider(choice, model or None) if choice != "auto" else make_provider("auto")
            agent = Agent(ws, prov)
            with st.chat_message("assistant"):
                with st.spinner("도구를 호출하는 중…"):
                    hist_msgs = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
                    r = agent.ask(q, hist_msgs)
                st.markdown(r["answer"])
                g = r["grounding"]
                badge = (f"숫자 근거 확인 ✓ ({g['checked']}개)" if g["grounded"]
                         else f"⚠ 도구 결과에서 확인되지 않은 숫자: {', '.join(g['unverified'])}")
                meta_line = f"{badge} · {r['provider']} {r['model']} · {r['seconds']}초" + (f" · {r['note']}" if r["note"] else "")
                st.caption(meta_line)
                with st.expander(f"도구 호출 {len(r['trace'])}회 보기"):
                    for t in r["trace"]:
                        st.markdown(f"`{t['tool']}` {json.dumps(t['args'], ensure_ascii=False)}")
                        st.json(t["result"], expanded=False)
            st.session_state.chat += [{"role": "user", "content": q}, {"role": "assistant", "content": r["answer"], "meta": meta_line}]

# ------------------------------------------------------------------ 자료
with tab_data:
    if "cleaning_log" in ws.T and ws.T["cleaning_log"] is not None:
        st.markdown("**정제 기록** — 단계마다 행 수와 물량이 어떻게 바뀌었는지")
        st.dataframe(ws.T["cleaning_log"], hide_index=True, width="stretch")
    st.markdown("**표준 테이블**")
    st.dataframe(ws.T.summary(), hide_index=True, width="stretch")
    name = st.selectbox("테이블 미리 보기", [k for k, v in ws.T.items() if isinstance(v, pd.DataFrame)])
    st.dataframe(ws.T[name].head(200).astype(str), hide_index=True, width="stretch")
