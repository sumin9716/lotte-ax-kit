---
name: profile-data
description: data/raw의 자료를 훑어 정제가 필요한 곳(중복, 단위, 날짜 형식, 문자 숫자, 반품, 표기 변형, 코드 변경)을 찾을 때 쓴다.
---
1. `scripts/py -m kit.profile data/raw outputs/profile.md` 실행 후 '의심 항목 모음'을 읽는다.
2. 판매 실적은 월별 물량 합계를 만들어 마지막 달(마감 전 가능성)과 급변 달을 표시한다.
3. 의심 항목마다 처리 방법을 kit.clean 도우미 이름으로 제안한다(docs/06_어댑터_작성법.md 표 참고).
4. 원본은 고치지 않는다. 표준 테이블을 만든 뒤에는 `/trap-hunt`로 업무 함정을 이어서 본다.
