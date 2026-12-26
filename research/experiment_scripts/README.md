# Mã thí nghiệm bổ sung ngày 26/12/2026

114 script này đã được dùng khi làm thí nghiệm (12/2026) nhưng nằm ngoài Git cho đến sau khi nộp đồ án. Mã trong Git của Stage C–G import một số module ở đây, nên thiếu chúng thì không thể đọc trọn hoặc chạy test. Quan trọng nhất:

| Module | Vai trò |
|---|---|
| `stage_c/execution/stagec_gas.py` | Công thức GAS (Grounded Answer Score) |
| `stage_c/design/stage_c_prompt.py`, `stage_c/prompt/grounded-v2.json` | Prompt sinh câu trả lời gốc (`grounded-v2`). G024, G024R và Adaptive dùng bản sửa quy tắc từ chối `grounded-v2-g024` |
| `stage_c/execution/stagec_judge_packets.py`, `stagec_judge_schema.py` | Gói chấm mù và schema kết quả chấm |
| `stage_c/execution_cpu/stagec_gen_cpu.py` | Sinh câu trả lời bằng vLLM trên CPU |
| `stage_a/local_baseline/e000_metrics.py` | nDCG, Recall, MRR ở cấp tài liệu |
| `stage_b/br4_weighted_rrf.py` | Weighted RRF |

**Tính nguyên trạng.** Nội dung giữ như lúc chạy. Thay đổi duy nhất: 7 file đổi xuống dòng CRLF thành LF. Đường dẫn gốc, SHA-256 gốc và SHA-256 hiện tại của từng file ở [`PROVENANCE.json`](PROVENANCE.json); `scripts/research_checks.py` đối chiếu lại. Việc bổ sung không đổi phương pháp hay kết quả.

**Cần biết khi đọc**

- Thư mục ở đây được sắp lại theo Stage. Lúc chạy, các file nằm phẳng trong thư mục làm việc, nên một số script tính đường dẫn theo cấu trúc cũ và không chạy được nếu thiếu dữ liệu khóa.
- Vài file (`preprocessing/`, `stage_a/`, `stage_c/`) còn đường dẫn tuyệt đối của máy đã chạy. Chúng được giữ để đúng với bản gốc.
- Phần lớn script vận hành cloud, sổ chi phí và công cụ đóng gói không có trong thư mục này. `stage_a/cloud/b2_official_run.py` là bộ khởi chạy Cloud Run, chỉ để đọc.
