# CSV không nằm trong Git

Quy tắc hygiene của repository không cho commit file dữ liệu ngoài `fixtures/synthetic/`. `EXPERIMENT_RESULTS_MASTER.csv` và thư mục `data/` vì vậy chỉ có trong gói `ScholarLens-Final-Research-Consolidation-20261224`. SHA-256 của chúng nằm trong `SHA256SUMS.txt`; kiểm bản Git bằng `sha256sum -c --ignore-missing SHA256SUMS.txt`.

Dựng lại CSV: chạy `scripts/build_data.py` với biến `SL_HANDOFF` trỏ tới thư mục nghiên cứu đã khóa.
