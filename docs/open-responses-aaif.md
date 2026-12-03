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
