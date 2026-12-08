"""
여러 호스트에서 수거한 ground_truth CSV들을 하나로 병합하는 스크립트.

사용법:
    python3 merge_ground_truth.py --input-dir ./collected --output ground_truth_merged.csv

collected 폴더 안에 gt_*.csv 형태의 파일들을 전부 찾아서
헤더를 한 번만 남기고 하나의 CSV로 합친다.

설계 메모(왜 이렇게 만들었는지):

1) 헤더 이름 기준 매핑 (csv.DictReader)
   위치(인덱스) 기준으로 그대로 옮겨 쓰면, 컬럼 순서가 다른 파일이 섞였을 때
   start_time 자리에 end_time 값이 들어가는 식으로 데이터가 조용히 오염된다.
   헤더 이름으로 읽고 FIELDNAMES 순서로 다시 쓰면 순서가 달라도 정상 병합된다.

2) 필수 컬럼이 없는 파일만 건너뛰기
   컬럼 순서 차이는 1)에서 흡수되므로, 정말 컬럼 자체가 없는 파일만 제외한다.
   (헤더가 조금만 달라도 무조건 skip하면 멀쩡한 데이터까지 유실된다)

3) 파일 중간에 끼어든 헤더 줄 자동 제거
   log_ground_truth()는 파일이 없을 때만 헤더를 쓰지만, 수동 cat 병합 등으로
   헤더 줄이 데이터 중간에 섞여 들어오는 사고가 실제로 있었다.
   label 값이 "label"인 행은 데이터가 아니라 헤더이므로 걸러낸다.

4) 출력 파일 자기수집 방지
   --output을 --input-dir 안에 두면 다음 실행 때 자기 자신을 다시 병합해
   행이 중복된다. 경로가 같으면 입력에서 제외한다.

5) BOM 대응 (utf-8-sig로 읽기)
   CSV가 Excel 등을 거치면 파일 맨 앞에 BOM이 붙을 수 있다. 그대로 utf-8로
   읽으면 첫 컬럼명이 "label"이 아니게 되어, 멀쩡한 파일이 필수 컬럼 누락으로
   통째로 제외된다. utf-8-sig로 읽으면 BOM이 있든 없든 안전하다.

6) 값의 앞뒤 공백 제거
   CSV 파일 자체는 CRLF로 써지지만 이는 csv 모듈의 기본 동작이며 정상이다
   (csv 모듈이 읽을 때 알아서 처리하므로 필드 값에는 영향이 없다).
   다만 수동 편집 등으로 값에 공백이나 제어문자가 붙어 들어오면 technique
   매칭이 실패하므로 방어적으로 제거한다.
"""

import argparse
import csv
import glob
import os
import sys

FIELDNAMES = ["label", "start_time", "end_time", "src", "dst", "technique", "layer", "note"]

# 이 컬럼들이 없으면 대조 자체가 불가능하므로 해당 파일은 병합에서 제외한다.
REQUIRED_FIELDS = ["label", "start_time", "end_time", "technique"]


def clean(value):
    """필드 값에서 앞뒤 공백 및 잔류 제어문자를 제거한다."""
    if value is None:
        return ""
    return str(value).strip()


def merge_csv_files(input_dir: str, pattern: str, output_path: str):
    files = sorted(glob.glob(os.path.join(input_dir, pattern)))
    if not files:
        raise FileNotFoundError(f"'{input_dir}' 안에 '{pattern}' 패턴과 일치하는 파일이 없습니다.")

    output_real = os.path.realpath(output_path)

    total_rows = 0
    skipped_files = []
    dropped_header_rows = 0
    per_file_counts = []

    with open(output_path, "w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()

        for fname in files:
            # (4) 출력 파일이 입력 패턴에 걸린 경우 자기 자신을 병합하지 않는다.
            if os.path.realpath(fname) == output_real:
                print(f"[건너뜀] {fname} 은 출력 파일이므로 입력에서 제외합니다.")
                continue

            # (5) utf-8-sig로 읽으면 BOM이 있어도 투명하게 제거된다.
            with open(fname, newline="", encoding="utf-8-sig") as in_f:
                reader = csv.DictReader(in_f)

                # 헤더 이름에 붙은 공백 제거 (손으로 편집한 파일 대비)
                if reader.fieldnames:
                    reader.fieldnames = [h.strip() for h in reader.fieldnames]

                header = reader.fieldnames or []

                # (2) 필수 컬럼이 없으면 이 파일은 통째로 건너뛴다.
                missing = [c for c in REQUIRED_FIELDS if c not in header]
                if missing:
                    print(f"[제외] {fname} - 필수 컬럼 누락: {missing} (헤더: {header})")
                    skipped_files.append(fname)
                    continue

                if header != FIELDNAMES:
                    print(f"[정보] {fname} - 헤더 순서/구성이 기본값과 다릅니다. "
                          f"이름 기준으로 매핑해서 병합합니다. (헤더: {header})")

                file_rows = 0
                for row in reader:
                    if not row:
                        continue

                    cleaned = {key: clean(row.get(key, "")) for key in FIELDNAMES}

                    # 완전히 빈 행 skip
                    if not any(cleaned.values()):
                        continue

                    # (3) 파일 중간에 끼어든 헤더 줄 제거
                    if cleaned["label"] == "label" or cleaned["technique"] == "technique":
                        dropped_header_rows += 1
                        continue

                    writer.writerow(cleaned)
                    file_rows += 1

                total_rows += file_rows
                per_file_counts.append((fname, file_rows))
                print(f"병합됨: {fname} ({file_rows}행)")

    return total_rows, per_file_counts, skipped_files, dropped_header_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="ground_truth CSV 병합")
    parser.add_argument("--input-dir", default="./collected", help="수거한 CSV들이 있는 폴더")
    parser.add_argument("--pattern", default="gt_*.csv", help="병합 대상 파일 패턴")
    parser.add_argument("--output", default="ground_truth_merged.csv", help="출력 파일 경로")
    args = parser.parse_args()

    total, per_file, skipped, dropped = merge_csv_files(
        args.input_dir, args.pattern, args.output
    )

    print("")
    print("=" * 50)
    print(f"완료: 총 {total}행 -> {args.output}")

    if dropped:
        print(f"  * 중간에 끼어있던 헤더 줄 {dropped}개를 자동 제거했습니다.")

    if skipped:
        print(f"  * 필수 컬럼 누락으로 제외된 파일 {len(skipped)}개:")
        for path in skipped:
            print(f"      - {path}")
        print("    위 파일들은 병합되지 않았습니다. 확인이 필요합니다.")
        sys.exit(1)


if __name__ == "__main__":
    main()
