# Báo cáo đóng nghiên cứu ScholarLens

24/12/2026 · gói `FINAL_RESEARCH_AND_THESIS_EVIDENCE_PACKAGE`

| Hạng mục | Trạng thái |
|---|---|
| Research experiments | **COMPLETED** (Stage A–G) |
| Final evaluation | **COMPLETED** |
| Human audit | **NOT_CONDUCTED — OWNER DECISION** |
| Human validation | **NOT_ESTABLISHED** |
| Trạng thái nghiên cứu | **PROVISIONAL_NOT_HUMAN_VALIDATED** |

## 1. Kết quả cuối

- **H1, H2:** chưa đủ bằng chứng. **H3:** chưa xác lập.
- Adaptive giảm số lần rerank (13/66 so với 66/66) và thời gian trung bình đến prompt (3,20 s so với 15,81 s) so với luôn rerank.
- Chưa chứng minh Adaptive vượt trội hay không kém. "Chưa đủ bằng chứng" không có nghĩa là tương đương.
- Kết quả không áp dụng cho ScholarLens Public Beta.

## 2. Kiểm tra toàn vẹn

Mọi manifest được băm lại hai lần, trước và sau khi tổng hợp. Cả hai lần đều khớp.

| Bản khóa | File khớp |
|---|---:|
| Stage A | 1.676/1.676 |
| Stage B | 93/93 |
| Tiền xử lý, bản khóa và kết quả | 36/36 và 65/65 |
| Stage C | 2.476/2.476 |
| Stage D | 1.385/1.385 |
| Stage E | 4.451/4.451 |
| Stage F0; A002; F1 giao thức; F1 kết quả | 8/8; 6/6; 48/48; 28/28 |
| Stage G, trước khi mở; Validation | 20/20; 384/384 |
| Stage G, bản khóa nghiên cứu (kiểm một lần) | 4.234/4.234 |
| Bộ dữ liệu (kiểm một lần) | 250/250 |

Corpus, Golden, QREL, Ground Truth, cách chia tập, cấu hình, câu trả lời thô, điểm judge và sổ sai lệch không bị sửa.

## 3. Đính chính khi tổng hợp

Báo cáo gốc được giữ nguyên. Gói này dùng giá trị từ JSON đã khóa.

- Bảng GAS trong `FINAL_EVALUATION_REPORT.md` ghi G024R trên Test là 0,407. Giá trị gốc là 0,40648, làm tròn thành **0,406**.
- Một số giá trị khác có thể lệch 0,001 so với báo cáo cũ do cách làm tròn. Gói này làm tròn nửa lên từ giá trị đầy đủ.
- Không đính chính nào đổi kết luận.

## 4. Nội dung gói

- `docs/`: 13 tài liệu của brief, thêm sửa đổi về human audit.
- `EXPERIMENT_RESULTS_MASTER.csv`: 209 dòng kết quả, mỗi dòng có nguồn và SHA-256.
- `figures/`: 16 hình, mỗi hình có SVG và PNG. `data/`: dữ liệu của hình. `scripts/`: mã dựng lại.
- `thesis/`: đề cương kèm ánh xạ bằng chứng, danh mục hình và bảng, bản nháp nội dung, phần triển khai sản phẩm.
- `integrity/`: kết quả băm lại.

## 5. Việc còn lại

- Phần tổng quan tài liệu tham khảo của luận văn chưa có trong gói này; tác giả cần viết và kiểm chứng trích dẫn.
- Trạng thái chấp nhận Ground Truth trong bộ khóa vẫn là `PENDING`.
- Mọi tuyên bố mạnh hơn cần dữ liệu giữ kín mới và giao thức mới. Không mở lại Stage A–G.

Chi phí của đợt tổng hợp: 0 USD. Không chạy thí nghiệm, sinh hay chấm mới.
