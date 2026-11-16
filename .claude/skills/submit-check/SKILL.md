---
name: submit-check
description: 제출 파일을 양식과 대조해 열·순서·행·키·빈 값·음수·P10≤P50≤P90·인코딩을 점검하고, 전년 대비 이상값과 이전 제출과의 차이를 보여 준다.
when_to_use: 제출 직전, 제출 파일을 다시 만든 뒤, "제출 파일 확인", "양식 맞아?".
argument-hint: "[제출파일] [양식파일]"
allowed-tools: Bash(scripts/py *), Read, Glob
---
# 제출 파일 점검

1. 대상 찾기: 인자가 있으면 `$0`(제출)과 `$1`(양식). 없으면 `outputs/submission_task*.csv`와 `data/raw/**/*제출양식*`(모의: `data/sample/mock_pack/**`)을 짝지어 모두 점검한다.
2. 실행: `scripts/py scripts/check_submission.py <제출> --template <양식> [--prev <이전 제출>]`
3. 오류가 하나라도 있으면 제출하지 말고 원인을 고친다(대개 `kit/pipeline.py`의 fill_template 키 대응이나 대상월 표기).
   경고는 하나씩 사용자에게 확인받는다(예: 전년 대비 3배 넘는 값이 의도인지).
4. 통과하면 마지막 확인 목록을 보여 준다: 파일 이름 규칙, 제출 경로, 업로드 후 다운로드해 다시 점검, 같은 실행 결과를 발표·화면이 쓰는지(outputs/run_meta.json 생성 시각).
