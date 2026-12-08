#!/usr/bin/env bash
# mgmt-pc(WSL, user@mgmt-pc)에서 실행.
# 각 호스트의 ground_truth CSV를 ~/soc_eval/collected/ 로 수거한다.
# scp 실행 시마다 비밀번호를 물어보면 그때그때 입력할 것.
#
# 사용법:
#   chmod +x collect_ground_truth.sh
#   ./collect_ground_truth.sh            # 수거만
#   ./collect_ground_truth.sh --merge    # 수거 후 병합까지 자동 실행
#
# 설계 메모:
# - set -e 를 쓰지 않는다. 호스트 하나가 꺼져 있어서 scp가 실패했을 때
#   거기서 스크립트가 통째로 죽으면 나머지 호스트 수거까지 못 한다.
#   대신 실패를 기록해두고 끝에 요약해서 보여준다.
# - 03_lateral의 정상/그레이존(normal_hop_03.py)은 관리PC에서 실행되므로
#   원격 scp가 아니라 로컬 cp로 가져온다.

SOC_DIR="$HOME/soc_eval"
DEST_DIR="$SOC_DIR/collected"
mkdir -p "$DEST_DIR"

FAILED=()

pull() {
    local desc="$1"
    local remote="$2"
    local dest="$3"

    echo ""
    echo "[수거] $desc"
    if scp "$remote" "$DEST_DIR/$dest"; then
        echo "  -> OK: $dest"
    else
        echo "  -> 실패: $desc"
        FAILED+=("$desc ($remote)")
    fi
}

echo "=================================================="
echo " ground_truth 수거 시작"
echo "=================================================="

# --- 원격 호스트에서 scp 수거 ---
pull "브루트포스 (라즈베리파이 pi@10.10.10.10)" \
     "pi@10.10.10.10:/home/pi/02_bruteforce/ground_truth.csv" \
     "gt_bruteforce.csv"

pull "횡이동 공격 (라즈베리파이 pi@10.10.10.10)" \
     "pi@10.10.10.10:/home/pi/03_lateral/ground_truth.csv" \
     "gt_lateral.csv"

pull "포트스캔 (서버A yangju@172.16.10.10)" \
     "yangju@172.16.10.10:/home/yangju/01_portscan/ground_truth.csv" \
     "gt_portscan.csv"

pull "HSS 대량조회 (서버B yangjub@172.16.10.11)" \
     "yangjub@172.16.10.11:/home/yangjub/ground_truth_05.csv" \
     "gt_hss.csv"

pull "데이터탈취 (hss-core core@172.16.20.10)" \
     "core@172.16.20.10:/home/core/ground_truth_06.csv" \
     "gt_exfil.csv"

# --- 관리PC 로컬에서 생성된 것 (normal_hop_03.py: 횡이동 정상/그레이존) ---
LOCAL_LATERAL="$SOC_DIR/03_lateral/ground_truth.csv"
echo ""
echo "[수거] 횡이동 정상/그레이존 (관리PC 로컬, normal_hop_03.py)"
if [ -f "$LOCAL_LATERAL" ]; then
    if cp "$LOCAL_LATERAL" "$DEST_DIR/gt_lateral_normal.csv"; then
        echo "  -> OK: gt_lateral_normal.csv"
    else
        echo "  -> 실패: 로컬 cp 실패"
        FAILED+=("횡이동 정상/그레이존 (cp 실패)")
    fi
else
    echo "  -> 없음: $LOCAL_LATERAL"
    echo "     (normal_hop_03.py를 관리PC에서 아직 실행하지 않았을 수 있습니다)"
    FAILED+=("횡이동 정상/그레이존 (로컬 $LOCAL_LATERAL 없음)")
fi

# --- 결과 요약 ---
echo ""
echo "=================================================="
echo " 수거 결과"
echo "=================================================="
ls -al "$DEST_DIR"

echo ""
echo "각 파일 행 수 (헤더 포함):"
wc -l "$DEST_DIR"/gt_*.csv 2>/dev/null

# 수거는 됐는데 헤더만 있고 데이터가 0줄인 파일 경고
# (트래픽 스크립트를 실행 안 했거나 중간에 죽은 경우 여기서 걸린다)
echo ""
for f in "$DEST_DIR"/gt_*.csv; do
    [ -f "$f" ] || continue
    lines=$(wc -l < "$f")
    if [ "$lines" -le 1 ]; then
        echo "!! 경고: $(basename "$f") 에 데이터 행이 없습니다 (헤더만 존재)."
        FAILED+=("$(basename "$f") 데이터 0행")
    fi
done

if [ ${#FAILED[@]} -gt 0 ]; then
    echo ""
    echo "!! 실패한 항목 ${#FAILED[@]}개:"
    for item in "${FAILED[@]}"; do
        echo "   - $item"
    done
    echo "   위 항목은 수거되지 않았습니다. 병합 전에 확인하세요."
fi

# --- (선택) 병합까지 자동 실행 ---
if [ "$1" = "--merge" ]; then
    echo ""
    echo "=================================================="
    echo " 병합 실행"
    echo "=================================================="
    cd "$SOC_DIR" || exit 1

    if [ ! -f merge_ground_truth.py ]; then
        echo "!! merge_ground_truth.py 가 $SOC_DIR 에 없습니다. 병합을 건너뜁니다."
        exit 1
    fi

    python3 merge_ground_truth.py \
        --input-dir ./collected \
        --pattern "gt_*.csv" \
        --output ground_truth_merged.csv

    # 요약은 cut 대신 python csv 모듈로 뽑는다.
    # cut -d, 는 따옴표로 감싼 필드 안의 콤마를 구분자로 오인하므로,
    # note 필드 위치가 바뀌면 조용히 틀린 값이 나온다.
    echo ""
    python3 - <<'PYEOF'
import csv

techniques = set()
starts, ends = [], []

with open("ground_truth_merged.csv", newline="", encoding="utf-8-sig") as f:
    for row in csv.DictReader(f):
        if row.get("technique"):
            techniques.add(row["technique"])
        if row.get("start_time"):
            starts.append(row["start_time"])
        if row.get("end_time"):
            ends.append(row["end_time"])

print("technique 목록:")
for t in sorted(techniques):
    print(f"  {t}")

if starts and ends:
    print("")
    print(f"세션 시작: {min(starts)}")
    print(f"세션 종료: {max(ends)}")
    print("")
    print("위 두 값을 compare_confusion_matrix.py 의")
    print("--session-start / --session-end 에 그대로 넣으면 됩니다.")
PYEOF
fi
