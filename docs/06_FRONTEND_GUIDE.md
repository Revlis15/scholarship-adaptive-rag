# 06. Hướng dẫn frontend

Sơ đồ: [`diagrams/frontend-architecture.mmd`](diagrams/frontend-architecture.mmd). Next.js 16 (App Router), React 19, TypeScript. Không dùng thư viện quản lý trạng thái hay UI kit.

## Một trang, nhiều màn hình

`web/app/page.tsx` chạy ở server: đọc phiên, lọc dữ liệu công khai, chọn cấu hình chat rồi truyền xuống `R3App`. Trong trình duyệt, màn hình được chọn theo phần hash của URL.

| Hash | Màn hình | Component |
|---|---|---|
| `#/chat` | Hỏi đáp (mặc định) | `Chat` trong `web/app/r3/Chat.tsx` |
| `#/explore` | Khám phá | `Explore` trong `web/app/r3/Learner.tsx` |
| `#/detail` | Chi tiết chương trình | `Detail` trong `web/app/r3/Learner.tsx` |
| `#/saved` | Chương trình đã lưu | `Explore` với `savedOnly` |

Danh sách đầy đủ, gồm màn hình quản trị, ở `ROUTES` trong `web/lib/r3/model.ts`. `/privacy` và `/terms` là trang Next.js riêng.

## Trạng thái: một `Controller`

`web/app/r3/controller.ts` giữ toàn bộ trạng thái và xử lý sự kiện. `R3App` đăng ký với controller và vẽ lại khi có thay đổi. Vì vậy component gần như chỉ hiển thị.

| Phương thức | Việc |
|---|---|
| `apply` | Đọc hash, đổi màn hình |
| `ask`, `send`, `askProvider` | Gửi câu hỏi, quản lý lượt đang chờ |
| `openThread`, `restoreTurns` | Mở lại hội thoại, dựng lại các lượt |
| `toggleSaved` | Lưu hoặc bỏ lưu, có hoàn tác khi lỗi |
| `signIn`, `deleteAccount` | Tài khoản |
| `click`, `submit` | Nhận sự kiện từ thuộc tính `data-*` |

## BFF: route phía server

Toàn bộ `web/app/api/**/route.ts` chạy ở server. Chúng kiểm Origin, phiên và schema trước khi chạm database hoặc API. Xem [tham chiếu API](12_API_REFERENCE.md).

| Nhóm | File đáng đọc |
|---|---|
| Hạn mức | `web/lib/server/ratelimit.mjs`, `web/lib/server/dispatch.mjs` |
| Gọi API Python | `web/lib/chat/rag-provider.mjs`, `web/lib/assertion.mjs`, `web/lib/server/gcp-id-token.mjs` |
| Lưu trữ | `web/lib/server/store.mjs` |
| Dữ liệu công khai | `web/lib/r3/publication.mjs`, `web/lib/r3/snapshot.ts` |

## Hiển thị câu trả lời

1. `validApiAnswer` từ chối phản hồi sai cấu trúc; giao diện không vẽ dữ liệu lạ.
2. `numberCitations` đổi `[E1]` thành số thứ tự người đọc thấy.
3. `answerDeadline` áp một quy tắc hạn nộp cho mọi màn hình; chỉ nhận ngày mà đoạn trích có nêu.
4. `Drawer` mở đoạn trích, ngày công bố và liên kết gốc. `publicLink` bỏ mọi liên kết có tham số truy cập.

## Dữ liệu Khám phá

`web/content/hust_r3/data.json` là ảnh chụp metadata: 32 chương trình, 35 kỳ, 86 tài liệu. `web/publication/PUBLICATION_MANIFEST.json` liệt kê từng trường được owner duyệt. Người dùng chỉ thấy phần đã duyệt: 30 chương trình, 33 kỳ, 68 nguồn. Cổng này kiểm ở lúc build (`web/scripts/check-r3-metadata.mjs`) và lúc chạy.

## Giao diện và khả năng tiếp cận

CSS nằm trong `web/app/globals.css`, không dùng framework. Có giao diện máy tính và điện thoại, điều hướng bằng bàn phím, quản lý focus khi mở ngăn nguồn. Kiểm trên trình duyệt thật bằng `web/tests/v3_browser.py`.
