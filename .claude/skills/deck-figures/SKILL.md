---
name: deck-figures
description: outputs/의 결과로 발표 슬라이드에 넣을 그림(사다리 오차, 실적·예측·구간, 단위별 오차, 담당자별 FCST 편향)을 같은 스타일의 PNG로 만든다.
when_to_use: 발표 자료를 만들 때, 결과를 다시 돌린 뒤 그림을 새로 고칠 때. "발표용 차트", "그림 뽑아줘".
allowed-tools: Bash(scripts/py *), Read
---
# 발표용 그림

1. 실행: `scripts/py scripts/make_figures.py` → `outputs/figures/01_ladder.png`, `02_total.png`, `03_by_unit.png`, `04_fcst_bias.png`(FCST 자료가 있을 때)
2. 그림을 열어(Read) 라벨 겹침·글꼴 깨짐이 없는지 직접 본다. 한글이 네모로 나오면 글꼴 경고를 사용자에게 알린다(맥은 AppleGothic).
3. 그림마다 슬라이드 제목 문장 하나와 숫자 출처(report.md의 표)를 붙여 준다. 예: "신호를 더할수록 오차가 11.1% → 7.3%로 줄었다(과거 18개 원점)".
4. 새 그림이 필요하면 scripts/make_figures.py에 같은 스타일(색: 실적 #2a78d6, 예측 #eb6834, 기준선 #c3c2b7)로 함수를 추가한다. 두 축 그래프는 만들지 않는다.
