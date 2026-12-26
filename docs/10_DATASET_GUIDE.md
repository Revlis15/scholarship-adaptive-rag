# 10. Hướng dẫn dữ liệu

## Bốn tập dữ liệu khác nhau

| Tập | Quy mô | Ở đâu |
|---|---|---|
| Khám phá (sản phẩm) | 30 chương trình, 33 kỳ, 68 nguồn được công bố | Trong repository: `web/content/hust_r3/` |
| Index hỏi đáp (sản phẩm) | 92 nguồn, 453 chunk, mốc 24/12/2026 | Không công bố; danh mục nguồn ở `deploy/product-api/product-sources.v3.json` |
| Corpus và bộ câu hỏi nghiên cứu | 105 tài liệu, 438 chunk; 139 câu, mốc 16/11/2026 | Không công bố |
| Fixture tổng hợp | Tài liệu hư cấu cho test | Trong repository: `fixtures/` |

Khám phá và hỏi đáp được duyệt riêng. Một chương trình có trong Khám phá có thể có tài liệu mà hỏi đáp không dùng.

## Bộ câu hỏi nghiên cứu

| Loại | Dev | Validation | Test | Tổng |
|---|---:|---:|---:|---:|
| Trả lời trực tiếp | 41 | 27 | 27 | 95 |
| Nhiều nguồn | 18 | 0 | 2 | 20 |
| Nguồn mâu thuẫn | 4 | 1 | 2 | 7 |
| Cần từ chối | 10 | 2 | 5 | 17 |
| **Tổng** | **73** | **30** | **36** | **139** |

- Bộ gốc có 150 câu. 11 câu bị bỏ vì cần ít nhất một tài liệu không được nhận vào corpus; 9 trong số đó thuộc tập Test. Hồ sơ không giải thích vì sao tập trung ở đó.
- QREL: 165 phán quyết cấp tài liệu, 179 cấp ý. Thang mức liên quan là 0–3, nhưng mọi phán quyết trong bộ này đều là mức 3.
- Loại câu phân bố không đều giữa các tập, nên không so trực tiếp Dev với tập giữ kín.
- Đáp án và QREL chưa được chuyên gia độc lập xác nhận.

Nguồn: [hồ sơ dữ liệu nghiên cứu](../research/final_consolidation/docs/DATASET_AND_CORPUS_PROFILE.md).

## Dữ liệu nào được phân phối?

| Dữ liệu | GitHub | ZIP nộp | Lý do |
|---|---|---|---|
| Fixture tổng hợp | Có | Có | Không phải dữ liệu thật |
| Metadata Khám phá | Có | Có | Phần hiển thị được owner duyệt từng trường trong `web/publication/PUBLICATION_MANIFEST.json`; file còn mục chưa duyệt, giao diện không hiện |
| Danh mục nguồn sản phẩm (tên, URL công khai) | Có | Có | Không chứa nội dung tài liệu |
| Số liệu tổng hợp và báo cáo nghiên cứu | Có | Có | Không chứa câu hỏi hay đáp án |
| Văn bản nguồn, chunk, vector | Không | Không | Bản quyền của đơn vị ban hành; có thể có dữ liệu cá nhân |
| Câu hỏi, đáp án, QREL | Không | Không | Dữ liệu khóa; trạng thái chấp nhận vẫn `PENDING` |
| Điểm chấm thô, bảng ánh xạ nhánh | Không | Không | Giữ tính mù của đánh giá |
| Tài khoản, hội thoại | Không | Không | Dữ liệu cá nhân |

## Cấu trúc file Khám phá

`web/content/hust_r3/data.json`, schema ở `schema.json` cùng thư mục:

File có 32 chương trình, 35 kỳ và 86 tài liệu; `publicProjection` chỉ đưa ra 30, 33 và 68 mục đã duyệt.

- **Chương trình:** mã, tên, quốc gia, loại, bậc học, các ô thông tin kèm tham chiếu nguồn.
- **Kỳ:** mã, chương trình, nhãn, ngày công bố.
- **Tài liệu:** mã, tiêu đề, đơn vị, loại, liên kết công khai.

`null`, `UNKNOWN` hoặc `UNVERIFIED` nghĩa là chưa xác minh; giao diện nói rõ điều đó.

## Thêm nguồn cho sản phẩm

1. Tải và làm sạch: `scripts/product_corpus/` ghi lại cách đã làm với 13 nguồn mới.
2. Owner ký allowlist; approver ghi phê duyệt: `sarag-job approve-seal`.
3. Dựng index mới: `sarag-job elt`. Index cũ không bị sửa.
4. Chuyển API sang index mới, khai báo index cũ là index lịch sử.

Mã parse của 79 nguồn trước đó không có trong repository; chúng đến từ gói đã làm sạch tháng 11/2026.
