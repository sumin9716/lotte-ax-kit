"""근거 카드 저장소: 로딩, 검증, 검색.

정본은 data/evidence/*.jsonl (japan_rac.jsonl + context.jsonl)이다. 카드의 pocket 항목은 주제 키(japan_rac / context)로 쓴다.
조사 에이전트는 data/evidence/inbox/*.jsonl 에만 쓰고, 통합(consolidator) 에이전트만 정본에 병합한다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = ROOT / "data" / "evidence"
SCHEMA_PATH = ROOT / "data" / "evidence" / "schema.json"
_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣%.+-]+")
_URL_RE = re.compile(r"^https?://\S")

# 화면과 보고서에 보이는 카드 분류와 확인 단계 이름
KIND_LABELS = {"FACT": "사실", "ESTIMATE": "추정", "ASSUMPTION": "가정"}
VERIFICATION_LABELS = {"brief": "대회 브리핑", "snippet_only": "검색 결과 발췌 · 원문 재확인 전",
                       "page_fetched": "원문 열람", "verified_2pass": "독립 재검증 완료"}


def load_evidence(path: Path | None = None) -> list[dict]:
    """path가 폴더면 그 안의 *.jsonl 전부(inbox 제외), 파일이면 그 파일만 읽는다."""
    p = path or EVIDENCE_DIR
    files = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
    cards = []
    for fp in files:
        with fp.open(encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    cards.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise ValueError(f"{fp.name}:{n} JSON 오류 — {e}") from e
    return cards


def validate_evidence(cards: list[dict], schema_path: Path | None = None) -> list[str]:
    """문제 목록을 돌려준다. 빈 리스트면 통과."""
    import jsonschema

    schema = json.loads((schema_path or SCHEMA_PATH).read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    probs: list[str] = []
    seen: set[str] = set()
    for c in cards:
        cid = c.get("id", "?")
        for err in validator.iter_errors(c):
            probs.append(f"{cid}: {'/'.join(map(str, err.path)) or '(root)'} — {err.message[:120]}")
        if cid in seen:
            probs.append(f"{cid}: id 중복")
        seen.add(cid)
        url = c.get("url", "")
        if c.get("verification") == "brief":
            continue
        if not _URL_RE.match(url):  # 스킴만 본다. 공개 문서 URL에는 공백이 섞인 경우가 있다.
            probs.append(f"{cid}: url이 http(s) 형식이 아님")
    return probs


def get_evidence(ids: list[str], cards: list[dict] | None = None) -> list[dict]:
    cards = cards if cards is not None else load_evidence()
    by_id = {c["id"]: c for c in cards}
    return [by_id[i] if i in by_id else {"id": i, "error": "없는 근거 id"} for i in ids]


def search_evidence(query: str = "", pocket: str | None = None, stance: str | None = None,
                    kind: str | None = None, limit: int = 8, cards: list[dict] | None = None) -> list[dict]:
    """키워드 겹침으로 점수를 매기는 단순 검색. query가 비면 필터만 적용한다."""
    cards = cards if cards is not None else load_evidence()
    tokens = [t.lower() for t in _TOKEN_RE.findall(query or "") if len(t) > 1]
    scored = []
    for c in cards:
        if pocket and c.get("pocket") != pocket:
            continue
        if stance and c.get("stance") != stance:
            continue
        if kind and c.get("kind") != kind:
            continue
        hay = " ".join(str(c.get(k) or "") for k in ("id", "claim_ko", "source_title", "publisher", "notes", "period")).lower()
        score = sum(hay.count(t) for t in tokens)
        if tokens and score == 0:
            continue
        scored.append((score, c.get("published") or "", c))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)  # 점수 → 최신순
    return [c for _, _, c in scored[: max(1, min(int(limit), 30))]]


def cite(card: dict) -> str:
    """답변에 붙일 한 줄 출처 표기."""
    when = card.get("published") or "게시일 미확인"
    mark = {"brief": "브리핑", "snippet_only": "스니펫 확인", "page_fetched": "원문 열람", "verified_2pass": "2회 검증"}.get(
        card.get("verification"), "?")
    url = card.get("url") or "(대회 배포 자료)"
    return f"[{card['id']}] {card.get('publisher')}, {when}, {mark} — {url}"
