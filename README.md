# 네이버 증권 외국인·기관 매매상위 크롤러

코스피(`sosok=01`) 기준으로 [외국인/기관 순매수·순매도 상위 iframe](https://finance.naver.com/sise/sise_deal_rank_iframe.naver)을 날짜별로 받아, **종목코드당 한 행**인 wide CSV(`YYYY-MM-DD.csv`)로 저장합니다.

## 설치

시스템에 `venv`가 있으면:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

없으면 프로젝트 폴더에 패키지를 두는 방식:

```bash
python3 -m pip install --target ./vendor -r requirements.txt
export PYTHONPATH="$(pwd)/vendor"
```

## 실행

```bash
python3 naver_deal_rank_crawl.py --output-dir ./data --days 30
```

- **`--output-dir`**: 일별 크롤 CSV 저장 폴더 (기본 `./data`).
- **`--days`**: 오늘 포함 과거 며칠(달력일)까지 대상으로 삼을지 (기본 30).
- **`--max-pages`**: 네이버가 과거로 넘길 때 쓰는 `page` 상한 (기본 40).
- **`--sleep`**: 요청 간격(초, 기본 0.35).
- **`--force`**: 이미 있는 날짜 CSV도 다시 받아 덮어씀.
- **`--no-merge`**: 수집 후 병합 CSV를 만들지 않음.

**증분 갱신**: `--output-dir`에 `YYYY-MM-DD.csv`가 이미 있으면 그 날짜는 **다시 요청하지 않고** 없는 날짜만 채웁니다.

## 병합 CSV (리포트 내용을 쉼표 구분)

일별 파일을 모두 읽어 **종목×날짜** 한 덩어리로 합친 **단일 CSV**만 만듭니다.  
**외국인·기관 × 순매수·순매도** 각각에 대해 **순위**, **수량**(천주→주, `+1,200,000` 형식), **금액**(원본과 동일 백만원 단위, `+497216` / `-350`처럼 부호+숫자만 넣고 컬럼명에 `(백만원)`), **해당 란의 당일거래량**(천단위 쉼표), 마지막에 일별 wide와 동일한 기준의 **`당일거래량`**(통합)까지 포함합니다. **행 순서**는 종목마다 기간 내 통합 당일거래량 합이 큰 순이고, 같은 종목 안에서는 날짜순입니다.

- 기본 저장 위치: **`./merged_data/deal_rank_merged_{최소날짜}_to_{최대날짜}.csv`** (`YYYY-MM-DD` 형식, 입력 일별 파일의 실제 기간에 맞춤).
- **`--merged-dir`**: 병합 폴더만 바꿀 때 (기본 `./merged_data`).
- **`--merge-csv`**: 파일 경로·이름을 직접 지정할 때.

수집 직후 병합까지 (기본 동작):

```bash
python3 naver_deal_rank_crawl.py --output-dir ./data --days 30
```

일별 CSV만 있을 때 병합만:

```bash
python3 naver_deal_rank_crawl.py --merge-only --output-dir ./data
```

## 데이터·주의

- iframe은 한 번에 **두 거래일**씩 보여 주며, 과거는 URL의 **`page`** 값을 키워 이동합니다 (`page`가 클수록 더 과거).
- **당일 장중**에는 최신 거래일이 표에 없을 수 있어 해당 날짜 CSV는 건너뛸 수 있습니다.
- 주말·공휴일 등 비거래일은 파일이 생기지 않을 수 있습니다.
- 네이버 금융 이용약관·로봇 배제 정책을 준수하고, 과도한 요청은 피하세요.
