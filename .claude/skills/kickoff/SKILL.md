---
name: kickoff
description: 본선 과제문을 받은 직후 제출물·평가·예측 단위·자료 대응·함정 후보를 정리할 때 쓴다.
disable-model-invocation: true
---
1. 사용자가 붙여 넣은 과제문에서 제출물·형식·평가 지표·마감·예측 단위·차수·원점을 표로 뽑는다.
2. `scripts/py -m kit.profile data/raw outputs/profile.md`를 실행하고 data/raw의 파일·시트·열을 표준 테이블(kit/core.py 설명)에 대응시킨다.
3. 함정 후보를 docs/01_첫1시간_점검표.md의 '자료' 항목 순서로 확인한다.
4. 결과를 한 화면 분량으로 보여 주고, `/build-adapter`로 넘어갈지 묻는다.
