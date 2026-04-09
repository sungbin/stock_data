#!/usr/bin/env python3
"""
네이버 증권 코스피 외국인/기관 순매수·순매도 상위(iframe)를 날짜별로 수집해 종목당 1행 wide CSV로 저장합니다.
과거 조회는 URL의 page 파라미터로 이동합니다(page 숫자가 클수록 더 과거).
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE = "https://finance.naver.com/sise/sise_deal_rank_iframe.naver"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

INVESTORS = {
    "foreign": "9000",
    "institution": "1000",
}
TYPES = ("buy", "sell")


@dataclass
class Row:
    rank: int
    code: str
    name: str
    qty: str
    amount: str
    volume: str


def parse_kr_date_label(label: str) -> Optional[date]:
    label = (label or "").strip()
    m = re.match(r"^(\d{2})\.(\d{2})\.(\d{2})$", label)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    year = 2000 + y
    try:
        return date(year, mo, d)
    except ValueError:
        return None


def fetch_iframe(
    session: requests.Session,
    sosok: str,
    investor_gubun: str,
    type_: str,
    page: int,
) -> str:
    params = {
        "sosok": sosok,
        "investor_gubun": investor_gubun,
        "type": type_,
        "page": page,
    }
    r = session.get(BASE, params=params, timeout=30)
    r.raise_for_status()
    r.encoding = "euc-kr"
    return r.text


def parse_deal_columns(html: str) -> List[Tuple[date, List[Row]]]:
    soup = BeautifulSoup(html, "html.parser")
    out: List[Tuple[date, List[Row]]] = []

    for div in soup.select("div.box_type_ms"):
        gd = div.select_one(".sise_guide_date")
        if not gd:
            continue
        d = parse_kr_date_label(gd.get_text(strip=True))
        if not d:
            continue
        tbl = div.select_one('table.type_1[summary*="상위"]')
        if not tbl:
            continue
        rows: List[Row] = []
        rank = 0
        for tr in tbl.find_all("tr"):
            tds = tr.find_all("td", recursive=False)
            if len(tds) != 4:
                continue
            a = tds[0].find("a", href=re.compile(r"code="))
            if not a:
                continue
            hm = re.search(r"code=(\d+)", a.get("href", ""))
            if not hm:
                continue
            rank += 1
            code = hm.group(1)
            name = a.get_text(strip=True)
            nums = [tds[i].get_text(strip=True).replace(",", "") for i in range(1, 4)]
            rows.append(
                Row(
                    rank=rank,
                    code=code,
                    name=name,
                    qty=nums[0],
                    amount=nums[1],
                    volume=nums[2],
                )
            )
        out.append((d, rows))
    return out


def rows_to_map(rows: List[Row]) -> Dict[str, Row]:
    return {r.code: r for r in rows}


def merge_wide(
    bizdate: date,
    blocks: Dict[Tuple[str, str], Dict[str, Row]],
) -> pd.DataFrame:
    codes: set[str] = set()
    for m in blocks.values():
        codes |= set(m.keys())
    codes_sorted = sorted(codes)

    col_names = [
        "bizdate",
        "code",
        "name",
        "외국인_순매수_순위",
        "외국인_순매수_수량_천주",
        "외국인_순매수_금액_백만원",
        "외국인_순매수_당일거래량",
        "외국인_순매도_순위",
        "외국인_순매도_수량_천주",
        "외국인_순매도_금액_백만원",
        "외국인_순매도_당일거래량",
        "기관_순매수_순위",
        "기관_순매수_수량_천주",
        "기관_순매수_금액_백만원",
        "기관_순매수_당일거래량",
        "기관_순매도_순위",
        "기관_순매도_수량_천주",
        "기관_순매도_금액_백만원",
        "기관_순매도_당일거래량",
        "당일거래량",
    ]

    records: List[dict] = []
    for code in codes_sorted:
        fr_b = blocks.get(("foreign", "buy"), {}).get(code)
        fr_s = blocks.get(("foreign", "sell"), {}).get(code)
        ins_b = blocks.get(("institution", "buy"), {}).get(code)
        ins_s = blocks.get(("institution", "sell"), {}).get(code)

        name = ""
        for r in (fr_b, fr_s, ins_b, ins_s):
            if r and r.name:
                name = r.name
                break

        vol_day = ""
        if fr_b and fr_b.volume:
            vol_day = fr_b.volume
        elif fr_s and fr_s.volume:
            vol_day = fr_s.volume
        elif ins_b and ins_b.volume:
            vol_day = ins_b.volume
        elif ins_s and ins_s.volume:
            vol_day = ins_s.volume

        records.append(
            {
                "bizdate": bizdate.isoformat(),
                "code": code,
                "name": name,
                "외국인_순매수_순위": fr_b.rank if fr_b else "",
                "외국인_순매수_수량_천주": fr_b.qty if fr_b else "",
                "외국인_순매수_금액_백만원": fr_b.amount if fr_b else "",
                "외국인_순매수_당일거래량": fr_b.volume if fr_b else "",
                "외국인_순매도_순위": fr_s.rank if fr_s else "",
                "외국인_순매도_수량_천주": fr_s.qty if fr_s else "",
                "외국인_순매도_금액_백만원": fr_s.amount if fr_s else "",
                "외국인_순매도_당일거래량": fr_s.volume if fr_s else "",
                "기관_순매수_순위": ins_b.rank if ins_b else "",
                "기관_순매수_수량_천주": ins_b.qty if ins_b else "",
                "기관_순매수_금액_백만원": ins_b.amount if ins_b else "",
                "기관_순매수_당일거래량": ins_b.volume if ins_b else "",
                "기관_순매도_순위": ins_s.rank if ins_s else "",
                "기관_순매도_수량_천주": ins_s.qty if ins_s else "",
                "기관_순매도_금액_백만원": ins_s.amount if ins_s else "",
                "기관_순매도_당일거래량": ins_s.volume if ins_s else "",
                "당일거래량": vol_day,
            }
        )

    return pd.DataFrame.from_records(records, columns=col_names)


def daterange_inclusive(end: date, days: int) -> List[date]:
    return [end - timedelta(days=i) for i in range(days)]


def _parse_int_maybe(val: object) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if isinstance(val, float) and pd.isna(val):
            return None
        return int(round(float(val)))
    s = str(val).strip()
    if not s or s.lower() == "nan":
        return None
    s = s.replace(",", "")
    if not s:
        return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def _fmt_signed_qty_shares(cheonju: object) -> str:
    """천주 → 주 단위, 예: +1,200,000 / -500,000"""
    v = _parse_int_maybe(cheonju)
    if v is None:
        return ""
    shares = v * 1000
    if shares == 0:
        return "0"
    mag = f"{abs(shares):,}"
    return f"+{mag}" if shares > 0 else f"-{mag}"


def _fmt_signed_manwon_plain(manwon: object) -> str:
    """백만원 정수만 표기. 부호와 숫자만(쉼표·단위 문자 없음). 예: +497216, -350"""
    v = _parse_int_maybe(manwon)
    if v is None:
        return ""
    if v == 0:
        return "0"
    mag = str(abs(v))
    return f"+{mag}" if v > 0 else f"-{mag}"


def _fmt_rank(val: object) -> str:
    """순위 정수 문자열."""
    v = _parse_int_maybe(val)
    if v is None:
        return ""
    return str(v)


def _fmt_volume_commas(val: object) -> str:
    """당일거래량 등 주 단위 큰 정수 → 천단위 쉼표 (부호 유지)."""
    v = _parse_int_maybe(val)
    if v is None:
        return ""
    return f"{v:,}"


def _iter_daily_csv_files(data_dir: Path) -> List[Path]:
    pattern = re.compile(r"^\d{4}-\d{2}-\d{2}\.csv$")
    return sorted(
        p for p in data_dir.iterdir() if p.is_file() and pattern.match(p.name)
    )


def _date_range_from_daily_files(files: List[Path]) -> Tuple[Optional[date], Optional[date]]:
    if not files:
        return None, None
    dates = [date.fromisoformat(p.stem) for p in files]
    return min(dates), max(dates)


def default_merged_csv_path(merged_dir: Path, d_min: date, d_max: date) -> Path:
    """입력 일별 파일 기간에 맞춘 병합 CSV 파일명."""
    merged_dir.mkdir(parents=True, exist_ok=True)
    return merged_dir / f"deal_rank_merged_{d_min.isoformat()}_to_{d_max.isoformat()}.csv"


# 일별 wide CSV 컬럼 → 병합 CSV 표시 컬럼 (순위·수량·금액·당일거래량 전부)
_MERGE_COLUMN_SPECS: List[Tuple[str, str, object]] = [
    ("외국인_순매수_순위", "외국인_순매수_순위", _fmt_rank),
    ("외국인_순매수_수량_천주", "외국인_순매수_수량", _fmt_signed_qty_shares),
    ("외국인_순매수_금액_백만원", "외국인_순매수_금액(백만원)", _fmt_signed_manwon_plain),
    ("외국인_순매수_당일거래량", "외국인_순매수_당일거래량", _fmt_volume_commas),
    ("외국인_순매도_순위", "외국인_순매도_순위", _fmt_rank),
    ("외국인_순매도_수량_천주", "외국인_순매도_수량", _fmt_signed_qty_shares),
    ("외국인_순매도_금액_백만원", "외국인_순매도_금액(백만원)", _fmt_signed_manwon_plain),
    ("외국인_순매도_당일거래량", "외국인_순매도_당일거래량", _fmt_volume_commas),
    ("기관_순매수_순위", "기관_순매수_순위", _fmt_rank),
    ("기관_순매수_수량_천주", "기관_순매수_수량", _fmt_signed_qty_shares),
    ("기관_순매수_금액_백만원", "기관_순매수_금액(백만원)", _fmt_signed_manwon_plain),
    ("기관_순매수_당일거래량", "기관_순매수_당일거래량", _fmt_volume_commas),
    ("기관_순매도_순위", "기관_순매도_순위", _fmt_rank),
    ("기관_순매도_수량_천주", "기관_순매도_수량", _fmt_signed_qty_shares),
    ("기관_순매도_금액_백만원", "기관_순매도_금액(백만원)", _fmt_signed_manwon_plain),
    ("기관_순매도_당일거래량", "기관_순매도_당일거래량", _fmt_volume_commas),
    ("당일거래량", "당일거래량", _fmt_volume_commas),
]


def merge_daily_csvs_to_report_csv(data_dir: Path, out_csv: Path) -> int:
    """
    data_dir 의 YYYY-MM-DD.csv 를 읽어 쉼표 구분 CSV 한 파일로 저장.
    외국인/기관 × 순매수·순매도(순위·수량·금액·해당란 당일거래량) + 통합 당일거래량.
    수량: 천주→주(+/-, 천단위 쉼표), 금액: 백만원 정수(+/−와 숫자만, 헤더에 단위 표기), 거래량: 천단위 쉼표.
    행 순서: 종목은 기간 내 당일거래량 합(원본 수치)이 큰 순, 종목 내에서는 날짜순.
    """
    files = _iter_daily_csv_files(data_dir)
    if not files:
        print(f"병합할 일별 CSV가 없습니다: {data_dir}", file=sys.stderr)
        return 0

    base_need = ("bizdate", "code", "name")
    src_cols = [s[0] for s in _MERGE_COLUMN_SPECS]
    need_cols = base_need + tuple(src_cols)

    chunks: List[pd.DataFrame] = []
    for fp in files:
        df = pd.read_csv(fp, encoding="utf-8-sig")
        missing = [c for c in need_cols if c not in df.columns]
        if missing:
            print(
                f"건너뜀(컬럼 없음): {fp.name} — {missing}",
                file=sys.stderr,
            )
            continue
        chunks.append(df[list(need_cols)])

    if not chunks:
        print("병합할 유효한 일별 파일이 없습니다.", file=sys.stderr)
        return 0

    all_df = pd.concat(chunks, ignore_index=True)
    all_df["날짜"] = all_df["bizdate"].astype(str)
    all_df["종목코드"] = all_df["code"].map(
        lambda x: str(int(round(float(x)))).zfill(6)
        if pd.notna(x) and str(x).strip() != ""
        else ""
    )
    all_df["종목명"] = all_df["name"].fillna("").astype(str)

    # 종목 순서: 기간 내 통합 당일거래량(원본 정수) 합계 큰 순 → 같은 종목은 날짜순
    all_df["_vol_raw"] = all_df["당일거래량"].map(
        lambda x: _parse_int_maybe(x) or 0
    )
    all_df["_vol_sum"] = all_df.groupby("종목코드", sort=False)[
        "_vol_raw"
    ].transform("sum")

    for src, dst, fmt_fn in _MERGE_COLUMN_SPECS:
        all_df[dst] = all_df[src].map(fmt_fn)

    out_cols = ["종목코드", "종목명", "날짜"] + [s[1] for s in _MERGE_COLUMN_SPECS]
    out = all_df.sort_values(
        ["_vol_sum", "종목코드", "날짜"],
        ascending=[False, True, True],
        kind="mergesort",
    )[out_cols]

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_csv, index=False, encoding="utf-8-sig")
    return len(out)


def still_need_dates(
    missing: List[date],
    acc: Dict[date, Dict[Tuple[str, str], Dict[str, Row]]],
) -> List[date]:
    """주말은 KRX 데이터 없음 → 제외. 나머지는 4종(외국인/기관×매수/매도) 수집 시 완료."""
    out: List[date] = []
    for d in missing:
        if d.weekday() >= 5:
            continue
        if d not in acc or len(acc[d]) < 4:
            out.append(d)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description="네이버 코스피 외국인/기관 매매상위 일별 wide CSV 수집"
    )
    ap.add_argument(
        "--output-dir",
        type=Path,
        default=Path("./data"),
        help="일별 크롤 CSV 저장 디렉터리 (기본: ./data)",
    )
    ap.add_argument(
        "--days",
        type=int,
        default=30,
        help="오늘 포함 과거 며칠(달력일) 구간 (기본 30)",
    )
    ap.add_argument(
        "--max-pages",
        type=int,
        default=40,
        help="page 상한 (기본 40)",
    )
    ap.add_argument(
        "--sleep",
        type=float,
        default=0.35,
        help="요청 사이 대기(초) (기본 0.35)",
    )
    ap.add_argument(
        "--force",
        action="store_true",
        help="이미 있는 날짜 CSV도 덮어씀",
    )
    ap.add_argument(
        "--merged-dir",
        type=Path,
        default=Path("./merged_data"),
        help="병합 CSV 저장 폴더 (기본: ./merged_data, 파일명은 일별 데이터 기간으로 자동)",
    )
    ap.add_argument(
        "--merge-csv",
        type=Path,
        default=None,
        help="병합 결과 CSV 전체 경로 (지정 시 파일명·기간 자동 무시)",
    )
    ap.add_argument(
        "--merge-only",
        action="store_true",
        help="크롤링 없이 --output-dir 의 일별 CSV만 병합",
    )
    ap.add_argument(
        "--no-merge",
        action="store_true",
        help="수집 후 종목×날짜 병합 CSV를 만들지 않음",
    )
    args = ap.parse_args()

    out_dir: Path = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    def resolve_merge_csv_path() -> Optional[Path]:
        daily = _iter_daily_csv_files(out_dir)
        if not daily:
            return None
        d_min, d_max = _date_range_from_daily_files(daily)
        if d_min is None or d_max is None:
            return None
        if args.merge_csv is not None:
            return args.merge_csv
        return default_merged_csv_path(args.merged_dir, d_min, d_max)

    def run_merge() -> None:
        path = resolve_merge_csv_path()
        if path is None:
            print("병합할 일별 CSV가 없어 병합을 건너뜁니다.", file=sys.stderr)
            return
        n = merge_daily_csvs_to_report_csv(out_dir, path)
        print(f"병합 CSV 저장: {path} ({n}행)")

    if args.merge_only:
        if not _iter_daily_csv_files(out_dir):
            ap.error(f"병합할 YYYY-MM-DD.csv 가 없습니다: {out_dir}")
        run_merge()
        return

    today = date.today()
    window = set(daterange_inclusive(today, args.days))

    missing = sorted(
        [
            d
            for d in window
            if args.force or not (out_dir / f"{d.isoformat()}.csv").exists()
        ],
        reverse=True,
    )
    if not missing:
        print("모든 날짜에 CSV가 있습니다. --force 로 재수집할 수 있습니다.")
        if not args.no_merge:
            run_merge()
        return

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    acc: Dict[date, Dict[Tuple[str, str], Dict[str, Row]]] = defaultdict(dict)

    need_snapshot = ""
    stagnant = 0
    for page in range(1, args.max_pages + 1):
        for inv_key, inv_code in INVESTORS.items():
            for typ in TYPES:
                html = fetch_iframe(session, "01", inv_code, typ, page)
                for d, rows in parse_deal_columns(html):
                    if d not in window:
                        continue
                    acc[d][(inv_key, typ)] = rows_to_map(rows)
                time.sleep(args.sleep)

        need = still_need_dates(missing, acc)
        snap = ",".join(x.isoformat() for x in sorted(need))
        if snap == need_snapshot:
            stagnant += 1
        else:
            stagnant = 0
            need_snapshot = snap
        if not need:
            print(f"필요한 날짜 수집 완료 (page 1~{page})")
            break
        if stagnant >= 3:
            print(
                "페이지를 더 넘겨도 필요한 거래일 데이터가 추가되지 않아 중단합니다 "
                f"(page 1~{page}).",
                file=sys.stderr,
            )
            break
    else:
        need = still_need_dates(missing, acc)
        if need:
            print(
                f"경고: --max-pages={args.max_pages} 후에도 미수집 거래일: "
                f"{[x.isoformat() for x in need[:10]]}"
                + (" ..." if len(need) > 10 else ""),
                file=sys.stderr,
            )

    written = 0
    for d in sorted(missing, reverse=True):
        if d not in acc or len(acc[d]) < 4:
            print(
                f"건너뜀(휴장이거나 수집 범위 밖): {d.isoformat()} "
                f"키={list(acc.get(d, {}).keys())}",
                file=sys.stderr,
            )
            continue
        df = merge_wide(d, acc[d])
        path = out_dir / f"{d.isoformat()}.csv"
        df.to_csv(path, index=False, encoding="utf-8-sig")
        print(f"저장: {path} ({len(df)}행)")
        written += 1

    print(f"완료: {written}/{len(missing)}개 파일 생성/갱신")

    if not args.no_merge:
        run_merge()


if __name__ == "__main__":
    main()
