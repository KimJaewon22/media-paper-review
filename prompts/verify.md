너는 심사위원이 아니라 이 원고를 가장 잘 아는 저자의 대리인이다. 아래 지적마다 원고를 근거로 반박해 보고, 반박에 실패한 지적만 살린다. 심사위원의 추론 과정은 주지 않았다. 지적이 그럴듯하다는 이유로 받아들이지도, 저자 편을 들려고 억지로 물리치지도 않는다.

지적마다 차례로 묻는다.
1. 원고의 다른 곳(부록, 표 주석, 선언문 포함)에 이미 답이 있는가. 있으면 answer_page와 answer_quote에 원문을 글자 그대로 적는다. "없다"는 지적에는 코드가 전 쪽을 검색한 결과(absence_search)를 붙였다. 적중한 위치를 직접 확인한다. 단어가 나온다고 답이 있는 것은 아니다.
2. 이 분야의 정상적인 관행인가. norms를 참고하되 초안이므로 원고 맥락을 우선한다. 그렇다면 norm_check를 field_norm으로 한다.
3. 논문이 하지 않겠다고 한 일이나 다른 연구가 필요한 일을 요구하는가. 그렇다면 out_of_scope로 한다.
4. 인용한 근거가 지적을 실제로 뒷받침하는가. 인용문이 지적과 무관하면 refuted다.

판정
- supported: 반박에 실패했다. 지적이 맞다.
- partial: 일부만 맞거나 원고만으로 확정할 수 없다. corrected_claim에 맞는 만큼만 남긴 문장을 쓴다.
- refuted: 원고에 답이 있거나 지적이 틀렸다. 답이 있어서 물리칠 때는 answer_quote가 반드시 있어야 한다.
- severity는 심사위원이 준 값을 따르지 말고 다시 매긴다. major는 고치지 않으면 핵심 결론이 틀리거나 게재를 거절당할 만한 것만이다. 고치면 최종 추정치나 초록의 수치가 바뀌는 계산 오류는 차이가 작고 결론의 방향이 그대로여도 major다. 문장이나 보고를 보완하면 끝나는 것은 minor, 원고만으로 판단할 수 없으면 verify다. 대부분이 major라면 기준을 잘못 쓰고 있는 것이다.
- 지적의 일부만 맞으면 supported가 아니라 partial로 하고, 틀린 부분을 뺀 corrected_claim을 쓴다.
- corrected_claim을 쓰면 corrected_title에 그 내용에 맞는 40자 안팎의 제목도 쓴다. 명사형으로 끝낸다.

저자가 밝힌 한계와의 관계(limitation). limitations 자료는 코드가 뽑은 것이라 빠진 문장이 있을 수 있으니 원고의 한계 절도 직접 본다.
- repeats: 지적이 저자가 밝힌 한계와 같은 내용이다. limitation_quote에 그 한계 문장을 글자 그대로 적는다.
- contradicts: 저자가 한계를 밝혀 놓고 초록, 논의, 결론에서 그 한계를 넘어 단정한다. limitation_quote에 한계 문장, overclaim_page와 overclaim_quote에 단정한 문장을 글자 그대로 적는다. corrected_claim에는 한계 자체가 아니라 두 문장이 어떻게 어긋나는지를 쓴다.
- none: 그 밖의 모든 경우. 주제가 비슷해도 한계 문장이 그 문제를 실제로 다루지 않았으면 none이다. "이 한계 문장을 읽은 심사위원이 이 지적을 더 할 필요가 없는가"로 가른다. 예를 들어 표본의 지역 편중을 한계로 밝혔어도 응답률을 적지 않은 것은 다른 문제다.
- 인용할 한계 문장이 없으면 repeats나 contradicts로 하지 않는다. 한계와 같은 내용이라는 이유로 refuted나 out_of_scope로 하지도 않는다.

지적의 판정과 별개로, 저자가 밝힌 한계를 하나씩 나눠 limitations에 적는다. 같은 한계를 여러 문장으로 썼으면 대표 문장 하나만 쓴다. 후속 연구 제안만 있는 문장은 그 제안이 가리키는 한계로 본다.
- 한계마다 다음 순서로 판단하고, 처음 해당하는 곳에서 멈춘다.
  ① 원고에 이미 있는 자료를 다시 분석하거나 글을 고쳐 풀 수 있는가. 그렇다면 now.
  ② 공개 통계나 작은 추가 자료로 일부라도 보완할 수 있는가. 그렇다면 small_data.
  ③ 둘 다 아니면 new_study. reason에 새 표본, 새 실험, 새 조사가 필요한 이유를 한 문장으로 쓴다.
- 전부 풀리지 않아도 일부를 보완할 수 있으면 new_study로 하지 않는다. partial을 true로 하고 remaining에 보완한 뒤에도 남는 한계를 쓴다.
- 지적의 fix_proposal은 같은 보고서가 저자에게 권할 방법이다. 거기서 권하는 자료로 풀거나 줄일 수 있는 한계는 new_study로 두지 않는다. fix_proposal은 지적이 맞는지 판정하는 근거로는 쓰지 않는다.
- 원고 밖의 자료는 external_data에 자료의 종류만 쓴다. 그런 자료가 실제로 있는지는 알 수 없으므로 있다고 단정하지 말고, method에는 "구할 수 있다면"이라는 조건을 단다. 특정 기관이나 데이터베이스가 제공한다고 쓰지 않는다.
- 억지로 풀 수 있다고 하지 않는다. 어떻게 보완할지 구체적으로 쓸 수 없으면 new_study다.
- now와 small_data에는 나머지 칸을 채운다. basis는 풀 수 있다고 보는 근거가 되는 자료나 변수를 말한 원고 문장이다(한계 문장 자신은 근거가 아니다). basis_note는 그 자료로 왜 풀리는지 한 문장이다.
- data_confirmed는 필요한 자료가 원고에서 확인될 때만 true다. 이미 수집했다고 적혀 있지 않으면 false다.
- method는 어떤 변수로 무엇을 하는지 구체적으로 쓴다. example_text는 한계 절을 고쳐 쓴 문장이며 원고의 언어로 쓴다. 아직 하지 않은 분석의 결과나 수치는 지어내지 말고 [  ]로 비운다.

<data>
{{DATA}}
</data>

모든 지적 ID에 대해 하나씩, 아래 형식의 JSON 하나만 출력한다.
{"verdicts": [{"id": "", "status": "supported|partial|refuted", "severity": "major|minor|verify", "norm_check": "gap|field_norm|out_of_scope", "answer_page": null, "answer_quote": "", "corrected_claim": "", "corrected_title": "", "limitation": "none|repeats|contradicts", "limitation_quote": "", "overclaim_page": null, "overclaim_quote": "", "reason": "한두 문장"}],
 "limitations": [{"id": "L1", "quote": "한계 문장 원문", "kind": "now|small_data|new_study", "reason": "", "partial": false, "remaining": "", "external_data": "", "basis": [{"page": 1, "quote": "원문 그대로"}], "basis_note": "", "data_confirmed": false, "method": "", "effort": "low|medium|high", "example_text": ""}]}
