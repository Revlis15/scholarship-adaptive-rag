# Mã xử lý nguồn dữ liệu sản phẩm (24/12/2026)

Các script đã dùng để cập nhật kho dữ liệu sản phẩm từ 79 lên 92 nguồn. Trước 26/12/2026 chúng nằm ngoài Git; ở đây giữ nguyên nội dung (hai file đổi CRLF thành LF). Đây là hồ sơ để đọc, không phải công cụ chạy lại ngay: chúng cần bản gốc của nguồn, danh sách tên cần che và index trước đó, đều không công bố.

| Thứ tự | Script | Việc làm |
|---|---|---|
| 1 | `fetch_candidates.py` | Tải trang thông báo và tài liệu đính kèm công khai, lưu theo SHA-256 |
| 2 | `parse_lib.py` | Đọc HTML bằng lxml, PDF bằng pdfplumber; giữ vị trí khối; che tên và liên hệ cá nhân |
| 3 | `build_sanitized.py` | Tạo tài liệu đã che dữ liệu cá nhân, đúng schema của `src/sarag/adapters/gold.py` |
| 4 | `technical_qa.py` | Kiểm tra kỹ thuật các tài liệu đã tạo |
| 5 | `product_ids.py`, `product_catalog.py` | Gán mã nguồn và dựng danh mục 92 nguồn |
| 6 | `build_index_package.py` | Tạo manifest và allowlist chưa ký để owner duyệt |

Bước tiếp theo là job ELT trong `src/sarag/jobs/elt.py`; xem [hướng dẫn dữ liệu](../../docs/10_DATASET_GUIDE.md). Phiên bản thư viện khi chạy nằm trong `requirements-parse.lock.txt`.

**Giới hạn:** 79 nguồn trước đó đến từ gói dữ liệu đã làm sạch từ tháng 11/2026. Mã thu thập và parse của đợt đó không có trong repository này.
