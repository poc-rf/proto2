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

현재 FastAPI는 고정된 Train·Test Parquet을 읽어 평가표에 제공한다. 이 데이터셋 조회 경로와 별개로, 나중에 모델 호출을 추가할 때 Open Responses를 모델 공급자 어댑터의 계약으로 검토한다. 화면 렌더링과 레시피 데이터 조회는 각자의 인터페이스를 유지한다.

호환성을 검증할 때는 공급자별로 일반 응답, SSE 종료·실패, 함수 호출 왕복, 이전 응답 연결을 테스트한다. 필요한 항목이 실제로 동작하는지 공식 적합성 테스트와 애플리케이션 통합 테스트를 함께 실행해 확인한다. [공식 적합성 테스트](https://www.openresponses.org/compliance) · [명세 및 테스트 저장소](https://github.com/openresponses/openresponses)
