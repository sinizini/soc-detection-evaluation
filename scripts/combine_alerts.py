"""
두 탐지 결과 CSV를 결합(AND / OR)하여 새 CSV를 생성하는 스크립트.

RPT-003(룰+AI 결합) 채점용. Splunk에서 새로 검색할 필요 없이,
이미 추출한 룰 결과 CSV와 AI 결과 CSV를 집합 연산으로 합친다.

사용법:
    # AND 결합 (둘 다 탐지한 구간만)
    python3 combine_alerts.py \
        --csv-a alert_bruteforce.csv \
        --csv-b onlyAI_detection/alert_bruteforce_AI_v3.csv \
        --mode and --span-min 1 \
        --output combined/alert_bruteforce_AND.csv

    # OR 결합 (하나라도 탐지한 구간)
    python3 combine_alerts.py \
        --csv-a alert_bruteforce.csv \
        --csv-b onlyAI_detection/alert_bruteforce_AI_v3.csv \
        --mode or --span-min 1 \
        --output combined/alert_bruteforce_OR.csv

동작 원리:
    각 CSV의 탐지 시각을 해당 룰의 집계 창(span) 경계로 내림 정렬한 뒤,
    두 집합의 교집합(and) 또는 합집합(or)을 구한다.
    출력은 _time 컬럼 하나만 가진 CSV이며, compare_confusion_matrix.py가
    그대로 읽을 수 있다.

    경계 정렬 방식은 compare_confusion_matrix.py의 align_to_span과 동일하다.
    두 CSV의 시각 표기(KST/UTC)가 달라도 같은 순간이면 같은 bin으로 묶인다.
"""

import argparse
import csv
import os
from datetime import datetime


def parse_time(ts: str) -> datetime:
    """CSV의 시각 문자열을 datetime으로 변환한다."""
    ts = ts.strip()
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(ts, fmt)
            except ValueError:
                continue
        raise


def align_to_span(dt: datetime, span_min: int) -> datetime:
    """Splunk의 bin _time span=Nm과 동일하게 epoch 기준 N분 단위로 내림 정렬."""
    span_sec = span_min * 60
    aligned_epoch = (dt.timestamp() // span_sec) * span_sec
    return datetime.fromtimestamp(aligned_epoch, tz=dt.tzinfo)


def load_bins(path: str, time_col: str, span_min: int) -> set:
    """CSV에서 탐지 시각을 읽어 bin 시작 시각의 집합으로 만든다."""
    bins = set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames:
            reader.fieldnames = [h.strip() for h in reader.fieldnames]
        if time_col not in (reader.fieldnames or []):
            raise KeyError(
                f"{path} 에 '{time_col}' 컬럼이 없습니다. 실제 컬럼: {reader.fieldnames}"
            )
        for row in reader:
            raw = row.get(time_col)
            if not raw or not raw.strip():
                continue
            bins.add(align_to_span(parse_time(raw), span_min))
    return bins


def main() -> None:
    parser = argparse.ArgumentParser(description="두 탐지 결과 CSV를 AND/OR로 결합")
    parser.add_argument("--csv-a", required=True, help="첫 번째 탐지 결과 (보통 룰)")
    parser.add_argument("--csv-b", required=True, help="두 번째 탐지 결과 (보통 AI)")
    parser.add_argument("--mode", required=True, choices=["and", "or"])
    parser.add_argument("--span-min", type=int, required=True,
                        help="해당 룰의 집계 창(분). 채점 시 --span-min과 같아야 함")
    parser.add_argument("--time-col", default="_time")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    bins_a = load_bins(args.csv_a, args.time_col, args.span_min)
    bins_b = load_bins(args.csv_b, args.time_col, args.span_min)

    if args.mode == "and":
        result = bins_a & bins_b
    else:
        result = bins_a | bins_b

    out_dir = os.path.dirname(args.output)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["_time"])
        for t in sorted(result):
            writer.writerow([t.isoformat()])

    print(f"A({os.path.basename(args.csv_a)}): {len(bins_a)}개 구간")
    print(f"B({os.path.basename(args.csv_b)}): {len(bins_b)}개 구간")
    print(f"{args.mode.upper()} 결합: {len(result)}개 구간 -> {args.output}")

    # 포함 관계 진단 — 결합이 의미를 갖는지 즉시 확인할 수 있다
    if bins_a and bins_a <= bins_b:
        print("  [진단] A가 B에 완전히 포함됨. AND는 A와, OR은 B와 동일한 결과가 나옴")
    elif bins_b and bins_b <= bins_a:
        print("  [진단] B가 A에 완전히 포함됨. AND는 B와, OR은 A와 동일한 결과가 나옴")
    else:
        only_a = len(bins_a - bins_b)
        only_b = len(bins_b - bins_a)
        print(f"  [진단] 포함 관계 아님. A에만 {only_a}개, B에만 {only_b}개 존재")


if __name__ == "__main__":
    main()
