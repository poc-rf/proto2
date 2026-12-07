# RecipeForge 백엔드

프런트엔드 서버에서 RecipeForge 작업실을 열면 브라우저가 FastAPI 서버의 `/api`에 직접 요청한다. FastAPI의 진입점은 `backend.app:app`이다. 작업실 왼쪽 메뉴의 **데이터셋**에서 Train·Test 레시피를 한 번에 검색하고, 결과를 눌러 해당 레시피의 LOT 컬럼을 추가한다. 첫 화면에는 파라미터 목록만 표시한다.

| 경로 | 책임 |
| --- | --- |
| `backend/http/` | FastAPI 라우터, 요청 검증, 오류 응답, A2UI 응답 조립 |
| `frontend/` | 작업실, 정적 갤러리, 브라우저 HTTP 클라이언트 |
| `backend/agent/` | 대화와 모델 도구 호출 |
| `backend/workspace/` | 후보 순위, GP-BO, 추천 고정과 검증, 홀드아웃 평가, 저장 보고서 |
| `backend/ports.py` | 에이전트가 요구하는 모델 호출, 레시피 조회와 저장 계약 |
| `backend/adapters/` | Open Responses HTTP 클라이언트, 고정 Parquet 판독, SQLite 저장 |
| `pipelines/` | 가데이터 생성, Parquet 직렬화, 합성 CD 계산, Train·Test 분할 |

## 실행

저장소 루트에서 두 터미널을 사용한다. 프로젝트 가상환경은 `.venv`를 사용한다. 저장소 루트에서 처음 한 번 Python 3.12 환경을 만든다.

```sh
uv venv --python 3.12 --seed .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

백엔드 터미널

```sh
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 4187
```

프런트엔드 터미널

```sh
pnpm --dir frontend install
pnpm --dir frontend build
pnpm --dir frontend serve
```

작업실은 `http://127.0.0.1:4188/`에서 연다. 갤러리는 같은 프런트엔드의 `/components/`에서 연다. Swagger UI는 `http://127.0.0.1:4187/docs`에서 연다. 브라우저가 Swagger UI 자산을 CDN에서 읽으며, OpenAPI 명세는 같은 FastAPI 서버의 `/openapi.json`에서 받는다.

주소를 변경할 때는 빌드 환경의 `PROTO2_API_ORIGIN`에 브라우저가 접속할 FastAPI 주소를 지정한다. FastAPI 환경의 `PROTO2_FRONTEND_ORIGINS`에는 허용할 프런트엔드 주소를 쉼표로 구분해 지정한다. 두 설정 모두 경로 없이 스킴, 호스트, 포트만 사용한다. 기본 CORS 허용 주소는 `http://127.0.0.1:4188`과 `http://localhost:4188`이다. 기본 실행은 로컬 루프백에 바인딩한다. CORS는 브라우저의 교차 출처 정책이며 이 앱에는 별도의 사용자 인증이 없다.

기본 Train·Test는 `data/processed`에 둔다. 대화, 비교, 모델 설정은 `.proto2/workspace.sqlite3`에 저장한다. 새 설정은 로컬 llama 앱의 `http://127.0.0.1:9931/v1`을 기본 주소로 사용한다. 설정 화면에서 모델 서버 주소, 활성 모델, 기본 모델을 함께 바꿀 수 있다. 사내 제공자는 서버의 `PROTO2_RESPONSES_BASE_URL`에 API 기본 주소를 지정한다. `PROTO2_AGENT_MODEL`은 처음 실행할 때 쓸 모델 ID다. 서버 인증은 필요할 때 `PROTO2_RESPONSES_API_KEY`로 지정한다. OpenAI를 쓸 때는 API 주소 또는 모델 ID를 명시하고 `OPENAI_API_KEY`를 사용할 수 있다.

## 데이터 파이프라인 CLI

저장소 루트에서 실행한다.

```sh
.venv/bin/python -m pipelines.cli --help
```

## 프론트 호출 계약

| 기능 | 경로 |
| --- | --- |
| 기본 Train·Test 평가표 | `/api/datasets/{split}/catalog`, `/api/datasets/{split}?recipe_id=…` |
| 대화에서 선택할 데이터셋과 레시피 | `/api/scenarios`, `/api/recipes?scenario_id=…&scenario_version=…&set=reference\|test` |
| 대화, 이력 복원·삭제, 메시지, 취소 | `/api/conversations`, `/api/conversations/{id}`, `/messages`, `/messages/cancel` |
| 모델 설정과 검색 | `/api/settings/providers`, `/api/settings/providers/models` |
| 비교·후보 선택·확정·평가·출처 | `/api/comparisons/{id}`, `/candidate`, `/confirmation`, `/evaluation`, `/details/ranking`, `/details/sources`, `/source-record` |
| 추천·검증 보고서 | `/api/workspace/recommendations`, `/api/workspace/validation-summary`, `/api/comparisons/{id}/validation` |
| 모델용 함수 정의 | `GET /api/agent/tools` |

신규 추천은 대화 요청 한 번으로 시작 후보 선택, GP-BO, 검증과 Test 평가를 완료한다. 비교 단계에서 멈춘 이전 대화는 기존 `/candidate`, `/confirmation`, `/evaluation`을 사용할 수 있다. 요청 검증과 업무 오류는 공통으로 `{"error":{"code":"…","message":"…"}}`를 반환한다. 입력 검증 오류는 문제가 있는 `field`를 포함할 수 있다. 취소 요청에는 진행 중인 메시지와 같은 본문과 요청 ID를 보낸다. 취소가 수락되면 해당 요청의 결과를 저장하지 않는다. `DELETE /api/conversations/{cid}`는 대화와 대화에 저장된 비교·추천 결과를 삭제한다. 같은 요청을 다시 보내도 본문 없이 `204 No Content`를 반환한다.

## 가데이터 이력

가데이터는 동일 공정의 공통 기준 설정을 사용한다. 레시피마다 일부 비노광 MV(전체의 4%)와 노광량·초점 설정을 바꾸고, LOT를 진행하면서 반복되는 노광 필드 묶음의 오프셋을 절반씩 줄인다. 사용자가 정한 목표 CD와 Test LOT 값을 생성 입력이나 추천 후보에 쓰지 않는다.

### 합성 배치 비교

시드 42와 43 각각으로 레시피 200개를 생성하고, 분할 시드 42로 Train 160개와 Test 40개를 구성했다. Test LOT4의 합성 CD를 평가자가 목표로 넘기고, 각 목표에서 기존 생성기와 공통 기준 설정 생성기에 같은 후보 선택·GP-BO·채점 규칙을 적용했다. 목표 CD 허용오차는 ±0.2 nm, Test LOT4의 MV 일치 합격선은 90%다.

| 생성 시드 | 평균 LOT4 일치율, 기존 → 변경 | LOT4 합격, 기존 → 변경 | 목표 CD 충족, 기존 → 변경 |
| --- | --- | --- | --- |
| 42 | 15.75% → 93.42% | 0/40 → 40/40 | 39/40 → 40/40 |
| 43 | 15.83% → 93.24% | 0/40 → 40/40 | 40/40 → 40/40 |

새 생성기에서 시작점만으로 목표를 충족한 사례는 각각 40건과 39건이었다. GP-BO는 시드 43에서 허용 범위 밖의 한 건을 범위 안으로 조정했다. 새 생성기의 노광량·초점 MV에 한정한 평균 일치율은 89.48%와 80.83%다. 전체 2,000개 MV의 일치율은 공통 기준 설정의 영향을 받는다.


## GP-BO와 검증

서버가 Train 레시피 ID를 해시해 시작 후보, 보정, 독립 시험 집합을 고정한다. 서버는 시작 후보 중 최종 LOT의 합성 CD가 목표에 가장 가까운 레시피를 선택한다. 거리가 같으면 레시피 ID 순으로 선택한다. 선택한 레시피에서 GP의 기대 개선량으로 노광량·초점 오프셋의 제한된 조합을 탐색한다. 코드에서 노광 설정은 0~1, 조정 폭은 시작값 기준 ±0.08, 탐색 예산은 최대 20회다. 합성 전방 모델은 노광량 평균에 70%, 초점 오프셋 평균에 30%를 적용한 뒤 20~60 nm의 가상 CD 범위로 변환한다. `data_synthesis`는 LOT마다 재현 가능한 ±0.08 nm 잡음을 더한 `cd_nm` 한 열과 원본 MV를 저장한다. GP-BO는 같은 모델의 무잡음 CD를 탐색한다. [Gaussian process Bayesian optimization](https://papers.neurips.cc/paper_files/paper/2012/hash/05311655a15b75fab86956663e1819cd-Abstract.html)

GP-BO 완료 후 추천을 고정하고 버전이 고정된 Train 최종 LOT와 변경 목록을 대조한다. 이어서 추천 MV에서 합성 노광 응답을 재계산한다. 컨포멀 검증은 별도의 Train 보정 레시피당 최종 LOT 잔차 한 개로 명목 90% 구간을 계산한다. 유한한 구간에는 최소 9개 보정 레시피가 필요하다. 서로 겹치지 않는 독립 Train 시험 레시피의 관측 CD로 실제 포함률을 계산하고 90% 이상이면 통과한다. 목표 허용 범위와 예측구간의 관계도 별도로 기록한다. 구간의 적용 범위는 현재 가상 노광 모델과 보정 데이터다. 실장비 nm 치수와 최적화된 설정에서의 실측 보장은 별도 보정이 필요하다. [Split conformal prediction](https://arxiv.org/abs/2107.07511)

Test LOT 값은 GP-BO와 Train 검증이 끝나고 추천이 고정된 다음 평가에서 읽는다. Test 이력은 LOT 1부터 4까지 각각 한 행이 있어야 한다. Test LOT4는 수치 MV를 추천값의 ±10%와 비교하고 전체 MV의 90% 이상이 일치하면 통과한다. 결측은 전체 분모에 포함한다. 대시보드와 검증 탭은 저장된 추천, 탐색 이력, 검증 결과를 읽는다.

대화 패널에서 Train·Test 각각을 선택한다. ‘선택 안 함’은 `data/processed/`의 해당 파일을 사용한다. 두 Parquet 파일이 있는 `data/datasets/<이름>/` 폴더는 각각 `<이름>-train`과 `<이름>-test`로 게시된다. 추천은 사용한 데이터 버전을 보관한다. 예시 버튼은 화면에 표시한 질문을 일반 텍스트 메시지(`kind: text`)로 보낸다. 선택된 모델이 목표 42.4 nm와 허용오차 ±0.2 nm가 담긴 질문을 해석하고 추천 도구를 호출한다. 추천에 쓰는 홀드아웃은 해당 Test 셋에서 ID 정렬상 첫 번째 레시피다. Test LOT 평가까지 완료한 뒤 브라우저에서 평가표를 연다. 자유 텍스트 대화는 모델을 사용한다. 서버는 [Open Responses](open-responses-aaif.md) 함수 도구를 모델 제공자에게 전송한다. 모델은 대화의 확정 추천을 조회하는 `read_recommendation_report`와 워크스페이스 전체의 검증 집계를 조회하는 `read_validation_summary`를 선택할 수 있다. 대시보드와 도구는 같은 저장 보고서에서 데이터를 읽는다. 대화·비교 변경의 요청 ID와 예상 revision은 취소, 재시도, 중복 저장 방지에 쓰인다. 같은 메시지 요청 ID와 본문을 재전송하면 해당 요청의 원래 응답과 revision을 받는다. 동일한 요청이 실행 중이면 서버는 첫 실행을 기다리고 저장된 응답을 사용한다. 프런트엔드는 재시도 뒤 대화를 다시 조회해 탭에 최신 상태를 표시한다. 기존에 저장된 재시도 기록에는 원래 응답이 없을 수 있다.

사용자가 확인한 목표 CD와 공차만 평가에 사용한다. 자유 입력에서 `목표 CD 41 nm, 공차 ±0.2 nm`처럼 지표를 표시하면 서버가 값을 확인한다. 단위를 생략한 값은 nm로 해석한다. 명시된 길이 단위는 nm로 변환하며, 정정한 값은 마지막 명시 값으로 읽는다. 복수 값, 부등 조건, 허용 범위를 벗어난 값은 입력창에서 단일 값으로 확인한다. Test 데이터 오류가 나면 평가 결과와 성공 답변을 저장하지 않는다.

CLI는 지정한 폴더에 `data_train.parquet`와 `data_test.parquet`를 생성한다. 새 버전은 `--output-dir data/datasets/<새 이름>`으로 생성한다. 출력 파일이 하나라도 이미 있으면 CLI는 새 경로를 요청한다. 저장된 비교의 원본 조회에는 해당 비교의 Train 파일이 필요하다. 기존에 보관된 버전도 조회할 수 있다. 실행에 고정된 Parquet 파일이 바뀌거나 해당 원본 버전을 찾을 수 없으면 `409 dataset_changed`를 반환한다. 후보 순위와 추천은 같은 최종 LOT 순서를 사용하며, 최종 LOT CD가 비어 있는 레시피는 시작 후보에서 제외한다.
