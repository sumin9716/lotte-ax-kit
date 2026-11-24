"""선택한 답변의 도구 기록에 포함된 반대 근거를 대화 화면에 표시한다."""
import streamlit as st


def counter_panel_cards(trace, cards):
    """판정에 자동으로 딸린 근거와 사용자가 따로 요청한 반대 근거 조회를 구분한다."""
    if not trace:
        return []
    first = trace[0]
    if first["tool"] != "search_evidence" or first["args"].get("stance") != "counter":
        return []
    return [card for card in cards if card.get("stance") == "counter" and not card.get("error")]


def show_counter_panel(cards, key, *, literal, show_source):
    """사용자가 고른 카드의 주장·자료 기간·해설과 원문 출처를 펼친다."""
    by_id = {card["id"]: card for card in cards}
    labels = {}
    for card in cards:
        claim = card["claim_ko"]
        preview = claim if len(claim) <= 45 else claim[:45].rstrip() + "…"
        labels[card["id"]] = f"{card['id']} · {card['publisher']} · {preview}"

    st.subheader("반대 근거 살펴보기")
    selected = st.selectbox("확인할 반대 근거", list(by_id), format_func=labels.__getitem__,
                            index=None, key=key, placeholder="출처나 주장으로 근거를 선택하세요")
    if selected is None:
        return
    card = by_id[selected]
    with st.container(border=True):
        st.markdown(literal(card["claim_ko"]))
        if card.get("period"):
            st.caption(f"자료 기간 · {literal(card['period'])}")
        if card.get("notes"):
            st.markdown(literal(card["notes"]))
        show_source(card)
