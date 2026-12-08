"""
ground_truth CSV와 Splunk Alert 검색 결과(CSV export)를
시간 윈도우(bin) 기준으로 대조하여 TP/FP/FN/TN, Precision/Recall/F1을 계산하는 스크립트.

사용법 예시 (브루트포스 룰, fast/slow 변형 두 개를 한 번에 positive로 취급):
    python compare_confusion_matrix.py \
        --ground-truth ground_truth_merged.csv \
        --alert-csv alert_bruteforce.csv \
        --technique ssh_bruteforce,slow_bruteforce \
        --time-col _time \
        --span-min 1 \
        --session-start "2026-09-17T00:00:00+09:00" \
        --session-end   "2026-09-17T01:00:00+09:00"

주의:
- --technique 는 콤마(,)로 여러 값을 넘길 수 있음. ground_truth.csv의 technique 컬럼 값과
  정확히 일치해야 함 (예: mass_query, baseline_query, audit_batch 등 실제 스크립트에서 쓴 값)
- --time-col 은 Splunk에서 CSV로 내보낸 파일의 시간 컬럼 이름 (보통 _time)
- --span-min 은 해당 탐지룰의 SPL에 쓰인 bin span과 반드시 일치시켜야 함
  (브루트포스/HSS/포트스캔=1, 횡이동=5, 데이터탈취=10)
- Splunk CSV export의 시간 포맷이 파싱 에러를 내면, 그 파일의 시간 컬럼 샘플 한 줄을
  확인해서 parse_alert_time() 의 포맷 문자열을 맞춰줘야 함
"""

import argparse
import csv
from datetime import datetime, timedelta


def parse_iso(ts: str) -> datetime:
    ts = ts.strip()
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def parse_alert_time(ts: str) -> datetime:
    ts = ts.strip()
    try:
        return parse_iso(ts)
    except ValueError:
        # Splunk 기본 CSV export 포맷 예: 2026-09-17T09:15:00.000+09:00
        for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(ts, fmt)
            except ValueError:
                continue
        raise


def load_ground_truth_windows(path: str, techniques: set):
    windows = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("technique") not in techniques:
                continue
            if row.get("label") != "attack":
                continue
            windows.append((parse_iso(row["start_time"]), parse_iso(row["end_time"])))
    return windows


def load_alert_times(path: str, time_col: str):
    times = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw = row.get(time_col)
            if not raw:
                continue
            times.append(parse_alert_time(raw))
    return times


def align_to_span(dt: datetime, span_min: int) -> datetime:
    """Splunk의 `bin _time span=Nm`과 동일하게, epoch 기준 정각(0초) N분 단위로 내림 정렬."""
    span_sec = span_min * 60
    epoch = dt.timestamp()
    aligned_epoch = (epoch // span_sec) * span_sec
    return datetime.fromtimestamp(aligned_epoch, tz=dt.tzinfo)


def build_bins(session_start: datetime, session_end: datetime, span_min: int):
    bins = []
    cur = align_to_span(session_start, span_min)
    step = timedelta(minutes=span_min)
    while cur < session_end:
        bins.append((cur, cur + step))
        cur += step
    return bins


def is_overlapping(bin_start, bin_end, windows) -> bool:
    for w_start, w_end in windows:
        if bin_start < w_end and w_start < bin_end:
            return True
    return False


def has_alert_in_bin(bin_start, bin_end, alert_times) -> bool:
    return any(bin_start <= t < bin_end for t in alert_times)


def main() -> None:
    parser = argparse.ArgumentParser(description="TP/FP/FN/TN 계산 (윈도우 기반 confusion matrix)")
    parser.add_argument("--ground-truth", required=True)
    parser.add_argument("--alert-csv", required=True)
    parser.add_argument("--technique", required=True)
    parser.add_argument("--time-col", default="_time")
    parser.add_argument("--span-min", type=int, default=1)
    parser.add_argument("--session-start", required=True)
    parser.add_argument("--session-end", required=True)
    args = parser.parse_args()

    technique_set = {t.strip() for t in args.technique.split(",") if t.strip()}
    gt_windows = load_ground_truth_windows(args.ground_truth, technique_set)
    alert_times = load_alert_times(args.alert_csv, args.time_col)
    session_start = parse_iso(args.session_start)
    session_end = parse_iso(args.session_end)
    bins = build_bins(session_start, session_end, args.span_min)

    tp = fp = fn = tn = 0
    for bin_start, bin_end in bins:
        ground_truth_positive = is_overlapping(bin_start, bin_end, gt_windows)
        detected = has_alert_in_bin(bin_start, bin_end, alert_times)

        if ground_truth_positive and detected:
            tp += 1
        elif ground_truth_positive and not detected:
            fn += 1
        elif not ground_truth_positive and detected:
            fp += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    print(f"=== {args.technique} 탐지룰 결과 ===")
    print(f"공격 윈도우 수(ground truth): {len(gt_windows)}")
    print(f"전체 bin 수: {len(bins)} ({args.span_min}분 단위)")
    print(f"TP={tp}  FP={fp}  FN={fn}  TN={tn}")
    print(f"Precision={precision:.3f}  Recall={recall:.3f}  F1={f1:.3f}")


if __name__ == "__main__":
    main()
