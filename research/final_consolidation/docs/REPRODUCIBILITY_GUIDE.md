# Hướng dẫn tái lập

Mức tái lập khác nhau theo từng phần. Bảng này nói rõ phần nào lặp lại được chính xác.

| Phần | Tái lập | Cần gì |
|---|---|---|
| Bảng, hình và số trong gói này | chính xác | Python 3, matplotlib 3.10.5, thư mục nghiên cứu đã khóa |
| Thống kê từ điểm đã khóa | chính xác (seed 1103) | mã phân tích từng Stage, điểm đã khóa |
| Truy hồi BGE-M3 | khớp giữa máy cục bộ và Cloud Run theo dung sai đã khóa | model đúng revision |
| Truy hồi Qwen3-Embedding | **chưa xác minh** giữa hai phần cứng | – |
| Sinh câu trả lời | **không bảo đảm từng token**; câu lặp giống 8–10/10 ở Stage G | đúng image, model, seed, cách gộp lô |
| Chấm bằng LLM | **không chính xác**; Sonnet lặp giống 19/20 | phiên bản judge có thể đổi theo nhà cung cấp |

## 1. Kiểm tra dữ liệu đã khóa

Đặt `R` là `…/phase11_research_initialization/research_profile_20261215`.

```
python -X utf8 R/stage_g/scripts/verify_freezes.py <file_ket_qua_moi.json>
```

Script băm lại manifest của mọi Stage và ghi kết quả ra file mới. Kết quả lần đóng này nằm ở `integrity/`. Manifest của bộ dữ liệu dùng CRLF, nên kiểm bằng Python thay cho `sha256sum -c`.

## 2. Dựng lại bảng và hình

```
python -X utf8 scripts/build_data.py
python -X utf8 scripts/build_tables.py
python -X utf8 scripts/charts.py
```

- `build_data.py` chỉ đọc file đã khóa. Số nào chép từ bảng báo cáo đều được tìm lại trong đúng file nguồn; thiếu một số thì script dừng.
- `data/SOURCES.csv` ghi SHA-256 của các báo cáo đã dùng để đối chiếu. Mỗi dòng trong `EXPERIMENT_RESULTS_MASTER.csv` có tên nguồn và SHA-256.
- Script cần thư mục nghiên cứu gốc nằm cạnh thư mục gói này, hoặc đường dẫn tới `local_execution_20261123` trong biến môi trường `SL_HANDOFF`.

## 3. Chạy lại phân tích từng Stage

Mã nằm trong Git, nhánh `local/stage-a-remediation-20261211`, thư mục `research/`. Commit đóng Stage G là `40b2ac2`.

| Stage | Mã chính |
|---|---|
| A, B | `research/stage_a_harness/` |
| C | `research/stage_c_cpu/` |
| D | `research/stage_d/scripts/analyze_d.py` |
| E | `research/stage_e/scripts/analyze_e.py`, `select_e.py` |
| F | `research/stage_f/scripts/` |
| G | `research/stage_g/scripts/analyze_g3.py`; kiểm độc lập bằng `recompute_g.py` |

Điểm thô, bảng ánh xạ nhánh và đáp án nằm ngoài Git. Một bản sao Git đơn lẻ không đủ để chạy lại phân tích.

## 4. Pin quan trọng

| Thành phần | Pin |
|---|---|
| Embedding | BAAI/bge-m3 `57aacf8560157b7c1d4f771ce1a199877aeeec74` |
| Generator | Qwen/Qwen3-8B `b968826d9c46dd6066d109eabc6255188de91218` |
| Runtime | vLLM 0.34.0 CPU, image digest `b14c3a46…` |
| Chính sách Adaptive | `margin12` < 0,008915301635457173, `FINAL_ADAPTIVE_POLICY.json` |
| Bộ dữ liệu | `SL26-HISTORICAL-EVAL-FROZEN-V1`, manifest `e5daef57…` |

## 5. Không làm khi tái lập

- Không ghi đè thư mục đã khóa; luôn ghi ra thư mục mới.
- Không dùng 66 câu giữ kín để chọn cấu hình hoặc ngưỡng mới.
- Không gộp điểm chấm lại với điểm đã khóa.
