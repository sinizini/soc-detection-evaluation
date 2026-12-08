# AI 기반 SOC 관제 효과 검증

Splunk 탐지 룰에 AI(Splunk MLTK) 이상탐지를 결합했을 때 과탐·미탐이 얼마나 줄어드는지 정량으로 비교한 3인 팀 프로젝트입니다.
(클라우드 엔지니어 부트캠프, 2026.08~09, 약 5주)

## 결과

| 탐지 방식 | 평균 F1 |
|---|---|
| 룰 단독 | 0.511 |
| AI 단독 | 0.643 |
| AND 결합 | 0.577 |
| OR 결합 | 0.576 |
| **공격 특성별 선택적 결합** | **0.675** |

- 룰 단독 대비 약 32% 향상
- 결론: AI를 전면 도입하기보다 공격 특성에 따라 룰과 AI를 골라 배치하는 방식이 가장 정확함
- 상세 근거: [RPT-007 탐지 성능 측정 종합 보고서](docs/RPT-007_탐지성능측정종합보고서_20260923.md)

## 내가 맡은 일

- 공격 5종(포트스캔·브루트포스·횡이동·HSS 대량조회·데이터 탈취)의 SPL 탐지 룰 설계 → [BP-004](docs/BP-004_탐지룰설계서_20260922.md)
- 정답지(ground truth) 수거·병합·채점 자동화 스크립트 제작 → [scripts/](scripts/)
- 룰 단독 / AI 단독 / 결합 3개 방식의 성능 측정과 결과 분석 → [RPT-001~004](docs/)
- 2차 재측정에서 에러 없이 틀린 값을 내던 측정 오류 5건 발견·수정 → [RPT-004 7장](docs/RPT-004_1차2차측정상세비교_20260922.md)
- 서버 VM(Ubuntu 22.04) 구축 (팀원과 공동) → [REC-006](docs/REC-006_VM구축완료기록_20260922.md)

## 실습 환경

- 노트북 1대의 VMware ESXi 위에 pfSense(중앙 라우터·방화벽), 웹서버A, 경유 서버B, HSS(유심정보 서버) VM 구성
- 공격자: Kali Linux(Raspberry Pi)
- 로그 수집: Splunk Universal Forwarder, Syslog → Splunk SIEM
- 네트워크 탐지: Suricata IDS
- 공격 시나리오: SK텔레콤 유심 정보 유출 사고의 공격 흐름을 축소 재현

## 측정 방법

1. 각 공격 스크립트가 실행 시각을 정답지로 기록
2. 5개 호스트의 정답지를 수거해 하나로 병합
3. 측정 구간을 1분 단위로 나누어 정탐(TP)·과탐(FP)·미탐(FN)·정상통과(TN) 판정
4. 공격별 Precision·Recall·F1을 구하고 평균(macro) 비교

## 폴더 구성

```
docs/      공식 문서 37종
           00_READ_FIRST  문서 목록과 읽는 순서
           PL  기획       RQ  요구사항     BP  설계
           DR  의사결정   LOG 작업기록     REC 구축 완료 기록
           RPT 측정 보고서  MIN 회의록
scripts/   collect_ground_truth.sh     정답지 수거 (Bash)
           merge_ground_truth.py       정답지 병합
           combine_alerts.py           룰·AI 탐지 결과 결합
           compare_confusion_matrix.py 혼동행렬 채점
           ground_truth_merged.csv     병합된 정답지
```

처음 보신다면 `docs/00_READ_FIRST` → `RPT-007` 순서를 권장합니다.

## 기술

VMware ESXi · pfSense · Ubuntu 22.04 · Splunk (SPL, MLTK) · Suricata · Python · Bash · Kali Linux

---

팀 프로젝트 산출물입니다. 실습 환경의 접속 비밀번호 등 인증 정보는 포함하지 않았고, IP 주소는 모두 실습용 사설 대역입니다.
