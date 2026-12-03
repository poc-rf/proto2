# RecipeForge 백엔드

FastAPI의 조립 진입점은 `backend.app:app`이다. `/`에서 고정 Train·Test 평가표를 열고, `/workspace`에서 에이전트 작업실을 연다. `/index.html`은 오프라인 프리뷰다.

| 경로 | 책임 |
| --- | --- |
| `backend/http/` | FastAPI 라우터, 요청 검증, 오류 응답, A2UI 응답 조립 |
| `backend/agent/` | 대화와 도구 호출, Train 후보 순위, 추천 확정, 홀드아웃 평가 |
| `backend/ports.py` | 에이전트가 요구하는 모델 호출, 레시피 조회와 저장 계약 |
| `backend/adapters/` | Open Responses HTTP 클라이언트, 고정 Parquet 판독, SQLite 저장 |
| `backend/reporting/` | 저장된 추천과 검증을 대시보드에 표시할 계약으로 변환 |

## 실행

```sh
python3 -m pip install -r requirements.txt
pnpm --dir frontend build
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 4181
```

Train·Test는 `data/processed`에 둔다. 대화, 비교, 모델 설정은 `.proto2/workspace.sqlite3`에 저장한다. 로컬 모델 제공자는 설정 화면에서 연결한다. 사내 제공자는 서버의 `PROTO2_RESPONSES_BASE_URL`에 API 기본 주소를 지정한다. `PROTO2_AGENT_MODEL`은 처음 실행할 때 쓸 모델 ID다. 서버 인증은 필요할 때 `PROTO2_RESPONSES_API_KEY`로 지정한다. OpenAI 기본 주소를 쓸 때 `OPENAI_API_KEY`도 지원한다.

## 프론트 호출 계약

| 기능 | 경로 |
| --- | --- |
| 고정 파일 평가표·레시피·컴포넌트 갤러리 | `/api/datasets/{split}`, `/api/scenarios`, `/api/recipes`, `/api/ui-library` |
| 대화, 이력 복원, 메시지, 취소 | `/api/conversations`, `/api/conversations/{id}`, `/messages`, `/messages/cancel` |
| 모델 설정과 검색 | `/api/settings/providers`, `/api/settings/providers/models` |
| 비교·후보 선택·확정·평가·출처 | `/api/comparisons/{id}`, `/candidate`, `/confirmation`, `/evaluation`, `/details/sources`, `/source-record` |
| 추천·검증 보고서 | `/api/workspace/recommendations`, `/api/workspace/validation-summary`, `/api/comparisons/{id}/validation` |
| 모델용 함수 정의 | `GET /api/agent/tools` |

추천은 저장된 Train 최종 LOT의 `cv_linewidth`를 0~1 합성 스케일에서 목표와 비교하고 선택한 설정을 고정한다. 해당 추천을 확정한 뒤에만 에이전트 작업실에서 Test LOT 평가가 이뤄진다. 수치 MV 일치율은 추천값의 ±10%를 기준으로 한다. 현재 데이터에 물리 모델, nm 환산식, 컨포멀 보정 데이터가 없어서 해당 검증은 미평가로 표시한다.

브라우저는 대화 API를 호출한다. 서버는 [Open Responses](open-responses-aaif.md) 함수 도구를 모델 제공자에게 전송한다. 대화·비교 변경의 요청 ID와 예상 revision은 취소, 재시도, 중복 저장 방지에 쓰인다.
