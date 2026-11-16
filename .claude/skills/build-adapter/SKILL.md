---
name: build-adapter
description: 본선에서 받은 자료를 키트의 표준 테이블로 바꾸는 adapters/contest.py를 템플릿에서 만들고, 검증이 통과할 때까지 고친다.
when_to_use: 과제문과 자료를 받은 뒤 첫 바퀴를 돌리기 전. "/build-adapter", "어댑터 만들어줘", "자료 연결해줘".
argument-hint: "[과제 특이사항, 예: 예측 단위는 거래처×제품군]"
disable-model-invocation: true
allowed-tools: Bash(scripts/py *), Read, Grep, Glob
---
# 어댑터 만들기

사용자 메모: $ARGUMENTS

1. 준비 확인: `data/raw/`에 자료가 있는지, `outputs/profile.md`가 없으면 `scripts/py -m kit.profile data/raw outputs/profile.md`.
2. 열 대응표를 먼저 만든다(코드는 아직 쓰지 않는다). 표준 열은 `kit/core.py` 맨 위 설명을 따른다.
   | 표준 테이블.열 | 원본 파일/시트/열 | 변환(단위·형식) | 확신(높음/확인 필요) |
   예측 단위·차수·원점이 과제문과 맞는지도 적는다. 사용자가 표를 확인하면 다음으로.
3. `adapters/contest_template.py`를 `adapters/contest.py`로 복사해 TODO를 채운다.
   - 판매 실적부터. 정제 단계마다 `log.step(이름, df, 비고)`로 행 수·물량 변화를 남긴다.
   - 표기 변형은 `clean.map_to_master`, 단위는 `clean.to_ton`, 날짜는 `clean.to_period`, 수량 빈 칸은 `clean.impute_qty_from_amount`.
   - 비고·메모를 규칙으로 옮길 때(합병 `MERGES`, 스펙 전환 `RAMPS` → `clean.expand_schedule`) 근거 문장을 주석으로 남긴다.
   - 없는 자료는 None. 그 신호 단계는 자동으로 건너뛴다.
4. 확인: `scripts/py -m adapters.contest data/raw` → 정제 기록 표, 테이블 요약, `검증: 통과`가 나올 때까지 고친다.
5. 이어서 `/trap-hunt`로 업무 함정을 보고, `scripts/py scripts/run_pipeline.py --adapter adapters.contest --raw data/raw [--origin --keys --horizons]`로 첫 바퀴를 돌린다.
6. 끝나면 사용자에게: 정제 기록 표, 표준 테이블 요약, 제출 양식 행 수 일치 여부, '확인 필요'로 남은 대응.

규칙: data/raw는 읽기만. 열 의미가 애매하면 추측해서 진행하지 말고 '확인 필요'로 표시해 묻는다. 참고: docs/06_어댑터_작성법.md, adapters/mock_pack.py(작성 예시).
