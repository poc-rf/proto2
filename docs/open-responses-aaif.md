# AAIF Open Responses 규격

확인일 2026-12-03

Open Responses는 모델 공급자나 게이트웨이를 바꾸더라도 같은 요청과 응답 계약을 사용할 수 있도록 정의한 공개 LLM API 규격이다. OpenAI Responses API에서 출발했고, OpenAI가 기여해 현재 Agentic AI Foundation(AAIF)의 프로젝트로 운영된다. [AAIF 프로젝트](https://aaif.io/projects/open-responses) · [Linux Foundation 발표](https://www.linuxfoundation.org/press/agentic-ai-foundation-announces-four-new-projects-agent-skills-open-responses-openenv-and-opensandbox) · [기술 헌장](https://www.openresponses.org/governance)

## 구현 시 확인할 계약

| 항목 | 확인할 내용 |
| --- | --- |
| 요청 | Responses 생성 요청은 JSON으로 보낸다. 모델, 입력 item, 도구 정의, `tool_choice`, 스트리밍 여부는 공식 스키마를 따른다. |
| 출력 | 응답의 `output`은 item 배열이다. 메시지, 도구 호출, 추론 item의 타입과 상태를 구분해 처리한다. |
| 도구 | 호출을 받으면 애플리케이션이 허용된 도구를 실행하고, 해당 `call_id`에 연결한 `function_call_output`을 다음 요청에 보낸다. |
| 스트리밍 | HTTP 스트리밍은 `text/event-stream`의 의미 이벤트를 사용한다. 텍스트 delta와 완료 상태를 구분하고, `response.completed`, `response.failed`, `response.incomplete` 중 해당하는 종료 이벤트를 처리한다. |
| 문맥 | `previous_response_id`는 이전 요청의 입력과 출력을 다음 턴으로 이어 준다. 저장 여부와 ID 만료 등으로 연결이 불가능할 때는 새 입력 문맥으로 다시 시작할 수 있어야 한다. |

인증 헤더, JSON 및 SSE 형식, 상태 전이, 도구 입력·출력 구조의 세부 조건은 최신 명세와 스키마에서 확인한다. [공식 명세](https://www.openresponses.org/specification) · [API 레퍼런스](https://www.openresponses.org/reference)

## proto2 적용 범위

FastAPI 작업실은 모델 제공자의 `POST /responses`를 호출한다. `GET /api/agent/tools`에서 모델에 내보내는 함수 도구 정의를 확인할 수 있다. 각 도구는 최상위에 `type: function`, `name`, `description`, `parameters`, `strict`를 둔다. 도구 인자는 서버에서도 검증한다. 함수 실행 결과는 원래 `call_id`를 가진 `function_call_output`으로 이어서 전송한다. [공식 요청 스키마](https://www.openresponses.org/reference)

작업실은 도구 호출 왕복에 비스트리밍 JSON과 `store: false`를 사용한다. 서버는 호출 문맥을 이어 보내며 대화 기록은 로컬에서 저장한다. [프로젝트 실행과 HTTP 경로](backend.md)

공급자의 전체 호환성을 확인할 때에는 [공식 적합성 테스트](https://www.openresponses.org/compliance)를 사용한다.


## 도구 위치와 등록 방법

도구 목록은 [백엔드 도구 레지스트리](../backend/agent/tools.py)의 `TOOLS`에서 관리한다. 각 등록 항목에는 모델에 공개할 이름·설명, Pydantic 입력 모델, 실제 서버 핸들러가 들어 있다. `GET /api/agent/tools`와 모델 요청의 `tools` 배열은 이 레지스트리에서 생성한다.

| 도구 | 입력과 역할 |
| --- | --- |
| `ask_recipe_goal` | 합성 CV 목표가 빠지면 작업실에 질문을 표시한다. |
| `dataset_summary` | 지정한 Train 또는 Test의 레시피 ID와 개수를 조회한다. |
| `search_parameters` | 지정한 분할에서 MV·CV 이름을 검색한다. |
| `recipe_history` | Train 레시피의 LOT 이력에서 요청한 파라미터만 조회한다. |
| `rank_recipes` | 목표 합성 CD로 가장 가까운 Train 후보에서 GP-BO를 실행하고 검증과 Test 평가까지 완료한다. 도구 인자는 모델의 해석을 전달한다. 서버는 사용자가 입력한 값과 저장된 확인 조건을 사용하며, 빠진 값은 입력창으로 묻는다. 두 값이 모두 확인된 뒤 추천을 실행한다. |
| `compare_train_recipes` | Train 레시피의 최종 LOT를 평가표에 표시한다. |

새 도구는 `tools.py`에서 입력 모델과 핸들러를 만들고 `TOOLS`에 등록한다. 서버가 `ToolContext`를 연결하므로 모델은 파일 경로나 대화 ID를 도구 인자로 지정할 필요가 없다. [실행 루프](../backend/agent/runner.py)는 `function_call.arguments`를 등록한 스키마로 검증하고, 해당 `call_id`를 유지한 `function_call_output`을 다음 요청으로 돌려보낸다. 새 추천의 Test 평가는 동일한 모델 도구 호출 안에서 처리한다.
