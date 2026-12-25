# Hồ sơ dữ liệu sản phẩm

Snapshot 24/12/2026, không đổi ở `v1.0.0-beta.4`. Đây là dữ liệu của sản phẩm, tách khỏi Research Corpus, Golden Dataset, QREL và Ground Truth.

## 1. Quy mô

| | Trước 24/12/2026 | Hiện tại | Thay đổi |
|---|---:|---:|---:|
| Chat: nguồn | 79 | **92** | +13 |
| Chat: chunk | 378 | **453** | +75 |
| Khám phá: chương trình | 20 | **30** | +10 |
| Khám phá: kỳ | 22 | **33** | +11 |
| Khám phá: nguồn | 53 | **68** | +15 |

Khám phá và Chat là hai tập khác nhau, duyệt bằng hai cổng riêng. Có thẻ trong Khám phá không có nghĩa mọi tài liệu của chương trình đó đều được dùng để trả lời.

## 2. Chat: 92 nguồn

| Đặc điểm | Số nguồn |
|---|---|
| Giữ từ index trước / mới thêm | 79 / 13 |
| Thuộc một chương trình / dùng chung cho nhiều chương trình | 78 / 14 |
| Có URL công khai / không có | 77 / 15 |

Hai số về URL đếm hai thứ khác nhau. 77/15 là trường URL trong gói nguồn của index. Trên giao diện beta.4, 90/92 nguồn có liên kết chính thức đã xác minh, 2 nguồn không có.

**Tên hiển thị.** Từ beta.4, cả 92 nguồn có tên đã được owner duyệt (`web/content/source-titles.json`). 72 nguồn có ngày công bố xác minh, 20 nguồn chưa có. Khoảng 53 tài liệu ngoài 92 nguồn, chỉ thấy ở trang chi tiết chương trình, giữ tên gốc. Tên hiển thị không làm thay đổi index.

13 nguồn mới **không có trong Research Corpus**: `HUST-043` đến `HUST-050`, `HUST-053` và `DOC-028` đến `DOC-031`.

## 3. Khám phá: 30 chương trình

| Đặc điểm | Phân bố |
|---|---|
| Loại | 15 học bổng lấy bằng, 10 trao đổi, 5 nghiên cứu |
| Nơi đến | Đài Loan 6; Nhật Bản 6; Ý 3; Ba Lan, Bồ Đào Nha, Hàn Quốc, Hoa Kỳ, Singapore mỗi nơi 2; Anh, Áo, Canada, Đức, Trung Quốc mỗi nơi 1 |
| Định dạng nguồn | 40 HTML, 28 PDF |
| Bên phát hành | 34 HUST, 33 đối tác, 1 quy định |
| Có đường dẫn chính thức | 61/68 |

Dữ liệu đầy đủ có 32 chương trình, 35 kỳ và 86 nguồn. Phần chưa được duyệt công bố không được gửi tới trình duyệt.

## 4. Quy trình đưa nguồn vào

1. Thu thập từ kênh chính thức, lưu bản gốc kèm SHA-256.
2. Parse, kiểm định vị, che tên và thông tin liên hệ cá nhân.
3. Phân loại: duyệt, HOLD, trùng hoặc ngoài phạm vi.
4. Owner ký allowlist. Dựng index, niêm phong, kiểm tra.

**Sáu nguồn vẫn HOLD:** tờ rơi TEEP, tờ rơi INTENSE, trang AGH, trang AIMHI của CCU, Google Sites thực tập CCU và thư mục chi tiết Fulbright. Lý do từng nguồn nằm trong `RELEASE_MANIFEST.json` của gói ứng viên.

## 5. Cấu hình lập chỉ mục

| | |
|---|---|
| Chunk | Cố định 1.200 ký tự, không chồng lấn |
| Embedding | `BAAI/bge-m3`, revision `57aacf8560157b7c1d4f771ce1a199877aeeec74`, 1.024 chiều, tối đa 512 token |
| Hồ sơ pipeline | `wave2-e004m-extended` |

## 6. Mã kiểm tra

| File | SHA-256 |
|---|---|
| `manifest.json` (source manifest) | `7805cfb32cd95d531cd7dea2e67d1709b78bd03cfe2a7ee573a8d24aee195a94` |
| `product-sources.v3.json` | `f5db65a99862930f59acd2656b40a5f909962f928341d60aa1866472b2f670b2` |
| `allowlist-v2.unsigned.json` (payload) | `452245100eafff0ffd310c6ef3105e1ebf191d774f26f58280e766fa0e2143de` |
| `allowlist-v2.signed.json` | `ddc4781efc8758835f2cb89782cc348b928b4b939c8798cf0033bce72bcb840b` |
| `web/publication/PUBLICATION_MANIFEST.json` | `48086af509acc68114b2762a290df49e22ab74f1885d788c160a759812a9cbd7` |
| Snapshot Khám phá, theo manifest công bố | `e36082fabeec232b8bac3169705eb3ab659c9bed353a8a9e5698d218f344d1d4` |
| `web/content/source-titles.json` | `b452469bc237c4f7028280c118de0fb83dec9b4f17c22ac4f5bd94f8c4b8052d` |

Bốn file đầu nằm trong `ScholarLens-Product-Corpus-Refresh-20261224/index_package/`. SHA-256 của các file trong repo tính trên bản checkout ở máy triển khai.

## 7. Giới hạn

- Không khẳng định đã có mọi thông báo của HUST: một số trang của các đơn vị không đọc được khi rà soát.
- Trạng thái mở hay hết hạn là chữ cố định, đúng tại 24/12/2026.
- Khi nguồn không nêu hạn nộp, giá trị hoặc điều kiện, dữ liệu để trống, không suy diễn.
