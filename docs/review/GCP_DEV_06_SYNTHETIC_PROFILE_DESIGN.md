# ScholarLens · thiết kế Synthetic Dev Profile

Trạng thái ngày 23/11/2026 · **Bản thiết kế chờ owner duyệt manifest và SEC-01 review.**

## Snapshot và manifest

Tạo `web/content/dev_synthetic/` từ các bản ghi viết riêng cho smoke. Mỗi chương trình có một kỳ tuyển và một nguồn metadata hư cấu. Tên, nhãn kỳ và tiêu đề nguồn bắt đầu bằng `[SYNTHETIC]`. Links là `null`. Chương trình, kỳ, tài liệu và con trỏ dùng namespace `SYN-*`. Trang Explore, Detail và Chat hiển thị nhãn dữ liệu thử nghiệm.

| ID chương trình | Tên hiển thị | Kỳ | Dữ kiện để kiểm Chat |
|---|---|---|---|
| `SYN-EX-AURORA` | Aurora Exchange Lab | `SYN-CYCLE-AURORA` | Trao đổi 1 kỳ, hồ sơ gồm 1 thư giới thiệu |
| `SYN-DEG-MERIDIAN` | Meridian Graduate Fellowship | `SYN-CYCLE-MERIDIAN` | Bậc thạc sĩ, hồ sơ gồm bài luận tối đa 500 từ |
| `SYN-RES-LANTERN` | Lantern Research Residency | `SYN-CYCLE-LANTERN` | Nghiên cứu 8 tuần, cần kế hoạch nghiên cứu 2 trang |

- Snapshot có version `DEV-SYNTHETIC-1`, schema và overlay riêng, danh sách nguồn tổng hợp và digest tính theo công cụ digest hiện có. Inputs chỉ gồm các fixture mới và schema công khai. Build không đọc RAW, Ground Truth, overlay HUST, Golden hoặc snapshot lịch sử.
- Publication dùng một manifest riêng theo `scholarlens-public-publication/1`, pin version và SHA-256 của snapshot. Liệt kê ba programme, ba cycle, ba nguồn synthetic `ADMITTED` và danh sách field tối thiểu. Một fixture `PENDING` có marker riêng dùng để kiểm tra dữ liệu bị loại. Giữ `PENDING_OWNER_PUBLICATION_APPROVAL` cho đến khi owner duyệt scope và digest rồi ghi `OWNER_APPROVED`, `approvedBy`, `approvedOn`, `decisionSource` có thể đối chiếu.
- Loader module đã chọn vẫn gọi `validatePublication`, `publicProjection` và kiểm tra phê duyệt như đường dẫn production. Synthetic profile chỉ phục vụ projection công khai đã duyệt. Giữ admin preview, API assertion và /api/ask demo ở trạng thái tắt trên revision thử nghiệm.

## Build và giới hạn triển khai

1. Thêm build arg tường minh `SARAG_CONTENT_PROFILE=dev-synthetic`, mặc định chọn HUST. Từ chối profile lạ và mọi tổ hợp synthetic với `SARAG_DEPLOY_CONTEXT=production` hoặc deploy context ngoài dev được phép. Dùng staging directory và module server-only do build chọn, thay vì import cả hai bộ snapshot. Runtime env không đổi được profile.
2. Cho synthetic và HUST hai image digest và label profile riêng. Production build context loại synthetic trước bước copy. Synthetic build context loại HUST metadata, HUST manifest và dữ liệu corpus. Kiểm cả hai image filesystem, output server/client, assets tĩnh và route payload bằng marker hai chiều. Production gate dùng manifest HUST hiện hành và từ chối build khi manifest còn pending.
3. Sau SEC-01 và owner phê duyệt, chạy image synthetic trên một revision dev có tag riêng và 0% traffic ở URL chính. Giữ IAM check và API private. Pipeline triển khai production cần đối chiếu đúng profile và digest trước khi cho phép rollout. Dùng database thử nghiệm riêng trên `sl-dev-pg` nếu owner cho phép cấp quyền và áp migrations cần thiết cho database đó. Giữ connection budget dưới `max_connections=25` và tách dữ liệu thử khỏi tài khoản và counters dev đang dùng.

## Tiêu chí SEC-01 trước deploy

- Kiểm manifest pending, sai digest, sai profile, record hoặc field ngoài allowlist và link withheld. Đường dẫn deployment phải fail closed. Dữ liệu synthetic không vào production image. Dữ liệu HUST không xuất hiện trong synthetic image, HTML, React payload, static assets, API, prompt, diagnostics hoặc logs.
- Kiểm guest và user thường trên Explore, Detail, Chat, Saved và History. Credential, cookie, authorization code, payload model, nội dung câu hỏi và dữ liệu riêng không xuất hiện trong log. Giữ log kết quả ở mã lỗi và số đếm.
- Đối chiếu digest và record list trong quyết định owner với image được review. Lưu kết quả SEC-01 trước khi tạo revision.

## SEC-02 trên Cloud SQL thật sau phê duyệt

Dùng provider test double có thời điểm bắt đầu/kết thúc và lỗi định trước. Chỉ build nó vào image synthetic. Provider test double phải đi qua cùng `getChatProvider → admit → acquireLease → reserveBudget → runReserved` và cùng bảng PostgreSQL như Chat. Chạy từ một client được phép gọi Cloud Run với user test hoặc guest subject được xác thực theo topology hiện hành. Dùng ID test cố định hoặc riêng cho từng lượt. Không ghi raw user ID, IP hoặc nội dung request vào evidence. Phần kiểm tải dùng test double để giữ giới hạn tối đa hai lần gọi Gemini thật trong smoke riêng.

Với `SARAG_CLIENT_IP_MODE=auto` trên Cloud Run, guest chia sẻ một subject. Bài global concurrency cần hai tài khoản test thường có session hợp lệ và một guest làm subject thứ ba. Đối chiếu host thử nghiệm với `NEXTAUTH_URL`, origin và callback đã được owner cho phép để cookie phiên được gửi đúng host. Bài trùng subject dùng hai request của cùng user.

| Kiểm thử | Evidence mong đợi |
|---|---|
| Reservation và settlement | Tại thời điểm provider test double bắt đầu, một reservation ở trạng thái dispatch hợp lệ có slot và lease. Một request thành công chỉ có một dispatch, một lần settlement, token charge khớp quy tắc usage và không còn slot hoặc lease bị giữ. |
| Rate limit và token budget | Chạm per-minute, per-day hoặc shared budget trả 429 và `Retry-After`. Provider test double không nhận thêm lượt. Counter và reservation phản ánh đúng commit. |
| Concurrency | Hai subject hoạt động song song trong giới hạn 2 slot. Subject thứ ba gặp `503 CAPACITY` với `Retry-After` khi cả hai slot đang giữ. Request trùng subject gặp `429 BUSY` nếu còn quota nhập. Đối chiếu số dispatch, slot và mức kết nối quan sát được. |
| Dispatch lỗi | Khi DB hoặc bước xác nhận dispatch lỗi trước khi gọi provider, số lượt gọi là 0. Kiểm reservation và lease được giải phóng theo policy trước dispatch. Dùng kết nối DB thử nghiệm và fault seam chỉ nằm trong image synthetic. |
| Timeout và rollback | Sau khi đã dispatch mà usage không xác định, giữ charge bảo thủ theo policy. Chạy request hồi phục sau lease. Khi kết thúc bài thử, gỡ tag hoặc trả traffic về digest dev đã ghi, kiểm tra lại 403 từ anonymous và publication gate của URL chính. Giữ evidence DB theo scope thử nghiệm và đối chiếu không có reservation/slot dở dang. |

Trước và sau mỗi nhóm, lấy số tổng hợp từ `rate_counters`, `chat_leases`, `chat_budget_days`, `chat_reservations` và `chat_global_slots`. Ghi thời gian UTC, revision/digest, status, lỗi, `Retry-After`, số request vào test double, peak backend và kết quả cleanup. Tách kết quả rollback transaction của SEC-02 khỏi rollout rollback của Cloud Run.
