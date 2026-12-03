# RecipeForge 백엔드

FastAPI의 조립 진입점은 `backend.app:app`이다. `/`에 접속하면 `/workspace`로 이동한다. 작업실 왼쪽 메뉴의 **데이터셋**에서 Train·Test 레시피를 한 번에 검색하고, 결과를 눌러 해당 레시피의 LOT 컬럼을 추가한다. 첫 화면에는 파라미터 목록만 표시한다.

| 경로 | 책임 |
| --- | --- |
| `backend/http/` | FastAPI 라우터, 요청 검증, 오류 응답, A2UI 응답 조립 |
| `backend/agent/` | 대화와 도구 호출, Train 후보 순위, 추천 확정, 홀드아웃 평가 |
| `backend/services/recommendation.py` | GP-BO, 합성 노광 모델 재계산, Train 컨포멀 구간 계산 |
| `backend/ports.py` | 에이전트가 요구하는 모델 호출, 레시피 조회와 저장 계약 |
| `backend/adapters/` | Open Responses HTTP 클라이언트, 고정 Parquet 판독, SQLite 저장 |
| `backend/reporting/` | 저장된 추천과 검증을 대시보드에 표시할 계약으로 변환 |

## 실행

```sh
python3 -m pip install -r requirements.txt
pnpm --dir frontend build
python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 4187
```

기본 Train·Test는 `data/processed`에 둔다. 대화, 비교, 모델 설정은 `.proto2/workspace.sqlite3`에 저장한다. 새 설정은 로컬 llama 앱의 `http://127.0.0.1:9931/v1`을 기본 주소로 사용한다. 설정 화면에서 모델 서버 주소, 활성 모델, 기본 모델을 함께 바꿀 수 있다. 사내 제공자는 서버의 `PROTO2_RESPONSES_BASE_URL`에 API 기본 주소를 지정한다. `PROTO2_AGENT_MODEL`은 처음 실행할 때 쓸 모델 ID다. 서버 인증은 필요할 때 `PROTO2_RESPONSES_API_KEY`로 지정한다. OpenAI를 쓸 때는 API 주소 또는 모델 ID를 명시하고 `OPENAI_API_KEY`를 사용할 수 있다.

## 프론트 호출 계약

| 기능 | 경로 |
| --- | --- |
| 고정 파일 평가표·레시피·컴포넌트 갤러리 | `/api/datasets/{split}/catalog`, `/api/datasets/{split}?recipe_id=…`, `/api/scenarios`, `/api/recipes`, `/api/ui-library` |
| 대화, 이력 복원, 메시지, 취소 | `/api/conversations`, `/api/conversations/{id}`, `/messages`, `/messages/cancel` |
| 모델 설정과 검색 | `/api/settings/providers`, `/api/settings/providers/models` |
| 비교·후보 선택·확정·평가·출처 | `/api/comparisons/{id}`, `/candidate`, `/confirmation`, `/evaluation`, `/details/sources`, `/source-record` |
| 추천·검증 보고서 | `/api/workspace/recommendations`, `/api/workspace/validation-summary`, `/api/comparisons/{id}/validation` |
| 모델용 함수 정의 | `GET /api/agent/tools` |

## GP-BO와 검증

서버가 Train 레시피 ID를 해시해 시작 후보와 보정 집합을 고정한다. 후보를 선택하면 GP의 기대 개선량으로 노광량·초점 오프셋의 제한된 조합을 탐색한다. 코드에서 노광 설정은 0~1, 조정 폭은 시작값 기준 ±0.08, 탐색 예산은 최대 20회다. 합성 전방 모델은 노광량 평균에 70%, 초점 오프셋 평균에 30%를 적용한 뒤 20~60 nm의 가상 CD 범위로 변환한다. `data_synthesis`는 LOT마다 재현 가능한 ±0.08 nm 잡음을 더한 `cd_nm` 한 열과 원본 MV를 저장한다. GP-BO는 같은 모델의 무잡음 CD를 탐색한다. [Gaussian process Bayesian optimization](https://papers.neurips.cc/paper_files/paper/2012/hash/05311655a15b75fab86956663e1819cd-Abstract.html)

추천을 확정하면 버전이 고정된 Train 최종 LOT와 변경 목록을 대조하고, 추천 MV에서 합성 노광 응답을 재계산한다. 컨포멀 검증은 별도 Train 레시피의 최종 LOT 잔차를 한 개씩 사용해 80% 명목 구간을 계산하고 그 구간이 목표 허용 범위에 들어가는지 판정한다. 유한한 구간에는 최소 네 레시피가 필요하다. 구간의 적용 범위는 현재 가상 노광 모델과 보정 데이터다. 실장비 nm 치수와 최적화된 설정에서의 실측 보장은 별도 보정이 필요하다. [Split conformal prediction](https://arxiv.org/abs/2107.07511)

Test LOT 값은 추천 확정 뒤 평가에서 읽는다. 평가 시 선택한 네 LOT의 잔차가 이미 고정한 컨포멀 반경에 들어오는 건수를 기록한다. 수치 MV 일치율은 추천값의 ±10%를 기준으로 한다. 대시보드와 검증 탭은 저장된 추천, 탐색 이력, 검증 결과를 읽는다.

대화 패널에서 Train·Test 각각을 선택한다. ‘선택 안 함’은 `data/processed/`의 해당 파일을 사용한다. 두 Parquet 파일이 있는 `data/datasets/<이름>/` 폴더는 각각 `<이름>-train`과 `<이름>-test`로 게시된다. 추천은 사용한 데이터 버전을 보관한다. 예시 버튼은 `kind: example` 명령을 대화 API에 전송한다. 서버는 목표 42.4 nm와 허용오차 ±0.2 nm로 추천을 시작한다. 추천에 쓰는 홀드아웃은 해당 Test 셋에서 ID 정렬상 첫 번째 레시피다. 추천 확정 뒤 Test LOT 평가가 자동으로 열린다. 자유 텍스트 대화는 모델을 사용한다. 서버는 [Open Responses](open-responses-aaif.md) 함수 도구를 모델 제공자에게 전송한다. 모델은 대화의 확정 추천을 조회하는 `read_recommendation_report`와 워크스페이스 전체의 검증 집계를 조회하는 `read_validation_summary`를 선택할 수 있다. 대시보드와 도구는 같은 저장 보고서에서 데이터를 읽는다. 대화·비교 변경의 요청 ID와 예상 revision은 취소, 재시도, 중복 저장 방지에 쓰인다.
