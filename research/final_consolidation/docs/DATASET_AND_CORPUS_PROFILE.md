# Hồ sơ dữ liệu nghiên cứu

Bộ `SL26-HISTORICAL-EVAL-FROZEN-V1`, khóa bằng SHA-256, 250/250 file khớp · mốc dữ liệu 16/11/2026 · hình 1

## Corpus

- **105 tài liệu** ở cấu hình Extended, dùng cho mọi kết quả chính. Cấu hình Strict có 90 tài liệu.
- 15 tài liệu CTSV không rõ ngày công bố chỉ có trong Extended.
- Tổng cộng 38 tài liệu không có ngày công bố trong manifest. 67 tài liệu còn lại trải từ 01/2026 đến 11/2026.
- BGE-M3 với chunk 1.200 ký tự tạo 438 chunk.

## Câu hỏi

| Loại (Extended) | Dev | Validation | Test | Tổng |
|---|---:|---:|---:|---:|
| Trả lời trực tiếp | 41 | 27 | 27 | 95 |
| Nhiều nguồn | 18 | 0 | 2 | 20 |
| Nguồn mâu thuẫn | 4 | 1 | 2 | 7 |
| Cần từ chối | 10 | 2 | 5 | 17 |
| **Tổng** | **73** | **30** | **36** | **139** |

- Bộ gốc có 150 câu (75 / 30 / 45). Extended bỏ 11 câu.
- Có 165 phán quyết liên quan (QREL) ở cấp tài liệu và 179 ở cấp ý.
- **Phân bố loại câu không giống nhau giữa các tập.** Dev có 18 câu nhiều nguồn, Validation không có câu nào. Vì vậy so sánh Dev với tập giữ kín không chỉ phản ánh khái quát hóa.

## Phụ thuộc giữa các câu

- Dev: 73 câu nối thành 15 cụm nguồn; cụm lớn nhất 17 câu.
- Giữ kín: 66 câu, 48 cụm nguồn; cụm lớn nhất 3 câu.
- Hai nguồn xuất hiện ở nhiều tập: POSTECH (3 câu) và DiscoverNUS (1 câu). Phân tích độ nhạy bỏ bốn câu này không đổi kết luận.

## Tình trạng xác nhận

- Payload bộ câu hỏi đã được owner ký. Trạng thái chấp nhận Ground Truth trong bộ khóa vẫn là `PENDING`; tài liệu này không thay đổi trạng thái đó.
- Dữ liệu giữ kín đã mở ở Stage G. **Không dùng lại nó như dữ liệu chưa thấy** trong nghiên cứu sau.

## Tách khỏi dữ liệu sản phẩm

Nguồn sản phẩm cập nhật sau 16/11/2026 nằm trong gói `PRODUCT_CORPUS_REFRESH_RELEASE_CANDIDATE`. Không nguồn nào trong đó được đưa vào corpus, câu hỏi hay kết quả nghiên cứu.
