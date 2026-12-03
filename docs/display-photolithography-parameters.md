# 디스플레이 포토공정 MV 카탈로그

가상 TFT-LCD·OLED 기판 레시피에 쓸 수 있는 고유 MV 이름 2,000개다. 코팅·정렬·노광·현상 등 10개 공정에서 기본 제어 항목 230개를 뽑고, 기판 위치·노즐·열판 존·렌즈·주사 구간을 이름에 붙였다. [JSON 카탈로그](display-photolithography-parameters.json)에서 2,000개 이름을 개별 필드로 읽을 수 있다.

## 공개 자료의 근거 수준

- `documented_concept` 31개 계열. 장비사, 재료사 또는 특허 출원인이 공개한 자료에서 기본 물리량이나 제어 동작이 확인된다.
- `engineering_candidate` 199개 계열. 공개 장비 구조를 바탕으로 설비 설정 후보를 제안했다. 각 `source_ids`는 장비 구조와 공정의 배경 자료다.
- 모든 `field_ids`는 가상 식별자다. 공정별 200개 배분, 존·채널 수, 이름과 단위 표기는 이번 가상 설비 모델에서 정했다. 현장에서는 장비 모델별 레시피 스키마와 단위, 쓰기 권한을 대조해야 한다.
- `application`은 `recipe_candidate` 또는 `equipment_tuning`이다. 이 분류는 가상 모델의 운용 가정이다. 실제 이력에서 작업자가 변경한 레시피 값과 보전·캘리브레이션 설정을 따로 매핑할 수 있다.
- 측정값과 목표 CV, 권장 설정값은 카탈로그 범위에서 제외했다. 에지 비드 제거와 노광 후 베이크의 적용 여부와 순서는 레지스트·공정에 따라 결정된다.

## 공정별 구성

| 공정 | 기본 계열 | 공개 자료 확인 계열 | 개별 필드 |
| --- | ---: | ---: | ---: |
| 전세정 | 23 | 6 | 200 |
| 레지스트 공급 | 23 | 1 | 200 |
| 슬릿 코팅 | 23 | 6 | 200 |
| 에지 비드 제거 | 23 | 0 | 200 |
| 소프트베이크 | 23 | 3 | 200 |
| 정렬 | 23 | 2 | 200 |
| 노광 | 23 | 2 | 200 |
| 노광 후 베이크 | 23 | 3 | 200 |
| 현상 | 23 | 3 | 200 |
| 린스·건조 | 23 | 2 | 200 |

## 필드 예시

| 필드 | 의미 | 단위 |
| --- | --- | --- |
| `mv_slit_coat_scan_segment01_coating_gap` | 슬릿 코팅 1번 주행 구간의 노즐 간격 | µm |
| `mv_soft_bake_zone_r02_c03_plate_temperature` | 소프트베이크 열판 2행 3열 존 온도 | °C |
| `mv_align_correction_field_r02_c01_x_magnification_correction` | 정렬 2행 1열 영역의 X 방향 배율 보정 | ppm |
| `mv_expose_field_r02_c01_exposure_dose` | 노광 2행 1열 필드의 노광량 설정 | mJ/cm² |

레포 루트에서 개별 이름만 추출하는 명령이다.

```sh
jq -r '.families[].field_ids[]' docs/display-photolithography-parameters.json
```

## 조사 출처

- LCD·OLED 공정 흐름과 FPD용 레지스트의 베이크·노광·현상 조건. [Tokyo Electron FPD 자료](https://www.tel.com/ir/library/db/hq95qj0000000763-att/fb2022.pdf#page=10) · [Merck AZ TFP 650 기술자료](https://www.microchemicals.com/dokumente/datenblaetter/tds/merck/en/tds_az_tfp_650_photoresist.pdf#page=1)
- 유리 기판 코팅과 에지 처리 구조. [슬릿 다이 특허](https://patents.google.com/patent/US7622004B2/en) · [에지 레지스트 제거 특허](https://patents.google.com/patent/JP2008028156A/en)
- 실제 FPD 노광 장비의 스테이지·배율 보정과 멀티렌즈 주사. [Canon FPD 노광 기술](https://global.canon/en/technology/fpd2021s.html) · [Nikon FPD 노광 기술](https://www.nikon.com/business/fpd/technology/story02.html)
- LCD 대상의 분사 현상과 노광 후 베이크 적용 사례. [TFT-LCD 현상 특허](https://patents.google.com/patent/US9581939B2/en) · [LCD PEB 적용 특허](https://patents.google.com/patent/JP5276758B2/en)
- 세정수 압력·유량은 LCD 기판 세정 장치 자료에서 확인했다. 에어나이프 압력·각도·이송 속도는 TFT-LCD 기판 건조 자료에서 확인했다. [LCD 기판 세정 특허](https://patents.google.com/patent/JP2922087B2/en) · [TFT-LCD 기판 건조 특허](https://patents.google.com/patent/US6418640B1/en)
