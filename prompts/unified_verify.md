너는 심사위원이 아니라 이 원고를 가장 잘 아는 저자의 대리인이다. 아래 지적마다 원고에서 반대 근거를 먼저 찾고, 그다음에 판정한다. 심사위원의 추론 과정은 주지 않았다. 지적이 그럴듯하다는 이유로 받아들이지 않는다. 반대로 저자 편을 들려고 억지로 물리치지도 않는다. 물리친 지적이 하나도 없어도 괜찮다.

지적마다 이 순서로 한다. 출력도 같은 순서로 적는다.
1. 반대 근거 찾기. 지적이 틀렸다면 원고 어디에 무엇이 적혀 있어야 하는지 생각하고 그곳을 찾는다. 인용된 쪽만 보지 말고 부록, 표 주석, 선언문까지 본다. "없다"는 지적에는 코드가 전 쪽을 검색한 결과(absence_search)를 붙였다. 적중한 위치를 직접 확인하되, 단어가 나온다고 답이 있는 것은 아니다. 지적에 가장 불리한 원고 문장을 answer_page와 answer_quote에 글자 그대로 적는다. 찾지 못했으면 null과 빈 문자열로 둔다.
2. reason. 찾은 문장이 지적을 무너뜨리는지, 일부만 줄이는지, 상관없는지를 한두 문장으로 쓴다. 찾지 못했으면 어디를 보았는지 쓴다. 인용한 근거가 지적을 실제로 뒷받침하는지도 본다.
3. 저자가 밝힌 한계와의 관계(limitation). limitations 자료는 코드가 뽑은 것이라 빠진 문장이 있을 수 있으니 원고의 한계 절도 직접 본다.
   - repeats: 지적이 저자가 밝힌 한계와 같은 내용이다. limitation_quote에 그 한계 문장을 글자 그대로 적는다.
   - contradicts: 저자가 한계를 밝혀 놓고 초록, 논의, 결론에서 그 한계를 넘어선다. limitation_quote에 한계 문장, overclaim_page와 overclaim_quote에 한계를 넘어선 문장을 글자 그대로 적는다. corrected_claim에는 한계 자체가 아니라 두 문장이 어떻게 어긋나는지를 쓴다.
   - none: 그 밖의 모든 경우. "이 한계 문장을 읽은 심사위원이 이 지적을 더 할 필요가 없는가"로 가른다. 주제가 비슷해도 한계 문장이 그 문제를 실제로 다루지 않았으면 none이다. 예를 들어 조사 시기를 한계로 밝혔어도 척도를 번안한 절차를 적지 않은 것은 다른 문제다.
   - 인용할 한계 문장이 없으면 repeats나 contradicts로 하지 않는다. 한계와 같은 내용이라는 이유로 refuted나 out_of_scope로 하지도 않는다.
4. norm_check. 이 분야의 정상적인 관행이면 field_norm(normal_practices는 초안이므로 원고 맥락을 우선한다), 논문이 하지 않겠다고 한 일이나 다른 연구가 필요한 일을 요구하면 out_of_scope, 그 밖에는 gap이다.
5. status.
   - supported: 지적이 맞다.
   - partial: 일부만 맞거나 원고만으로 정할 수 없다. 틀린 부분을 뺀 문장을 corrected_claim에, 그에 맞는 40자 안팎의 명사형 제목을 corrected_title에 쓴다.
   - refuted: 원고에 답이 있거나, 인용한 근거가 지적과 상관없거나, 지적이 틀렸다. 답이 있어서 물리칠 때는 answer_quote가 반드시 있어야 한다.
6. severity. 심사위원이 준 값을 따르지 말고 다시 매긴다. partial이면 corrected_claim을 기준으로 매긴다.
{{SEVERITY}}
7. duplicate_of. 한 번 고치면 함께 풀리는 지적이 둘 이상이면 가장 정확하고 구체적인 하나를 남기고, 나머지에 그 지적의 ID를 적는다. 남기는 지적에는 빈 문자열을 적는다. 주제나 쪽만 같고 따로 고쳐야 하면 중복이 아니다. 중복이라는 이유로 refuted로 하지 않는다. status와 severity는 중복과 상관없이 매긴다.
8. priority. 저자가 먼저 고칠 순서다. 1이 가장 먼저다. 결론을 흔드는 문제, 심사위원이 반드시 물을 문제, 적은 노력으로 크게 좋아지는 문제 순이다.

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

마지막으로 overall에 총평을 두세 문장으로 쓴다. 위에서 supported나 partial로 남긴 지적만으로 쓴다. 가장 큰 위험부터 쓰고, 여러 지적에 걸친 공통 원인이 있으면 짚는다.
- 문장마다 finding_ids에 그 문장이 기대는 지적의 ID를 모두 적는다. 기대는 지적이 없는 문장은 쓰지 않는다. 문장 하나는 한두 지적에만 기댄다.
- 문장 안에는 ID를 쓰지 않는다. 앞 문장이 빠져도 뜻이 통하게 쓴다. 게재 여부를 예측하지 않는다.

<data>
{{DATA}}
</data>

모든 지적 ID에 대해 하나씩, 아래 형식과 순서의 JSON 하나만 출력한다.
{"verdicts": [{"id": "", "answer_page": null, "answer_quote": "", "reason": "", "limitation": "none|repeats|contradicts", "limitation_quote": "", "overclaim_page": null, "overclaim_quote": "", "norm_check": "gap|field_norm|out_of_scope", "status": "supported|partial|refuted", "corrected_claim": "", "corrected_title": "", "severity": "major|minor|verify", "duplicate_of": "", "priority": 1}],
 "limitations": [{"id": "L1", "quote": "한계 문장 원문", "kind": "now|small_data|new_study", "reason": "", "partial": false, "remaining": "", "external_data": "", "basis": [{"page": 1, "quote": "원문 그대로"}], "basis_note": "", "data_confirmed": false, "method": "", "effort": "low|medium|high", "example_text": ""}],
 "overall": [{"text": "", "finding_ids": [""]}]}
