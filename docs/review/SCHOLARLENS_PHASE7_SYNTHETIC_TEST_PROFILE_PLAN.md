# ScholarLens · Phase 7: bộ dữ liệu tổng hợp để kiểm thử toàn bộ chức năng trên GCP dev

24/11/2026 · Bản chuẩn bị, **chưa triển khai**. Code nền: `b66e1d0` (giao diện chính khi publication pending). Kế thừa [Synthetic Dev Profile design](GCP_DEV_06_SYNTHETIC_PROFILE_DESIGN.md); tài liệu này chốt cách làm theo code hiện tại và các quyết định owner cần đưa ra.

## Mục tiêu

Kiểm đầu-cuối mọi chức năng ScholarLens trên Cloud Run và Cloud SQL thật mà không cần corpus HUST:
- Khám phá, Chi tiết, Điều kiện, Hồ sơ/checklist, Mâu thuẫn và Nguồn;
- Chat AI, Lịch sử, Đã lưu, tài khoản (xoá tài khoản);
- rate limit, token budget, SEC-02 (reserve, dispatch, settle, capacity).

**Giữ nguyên:**
- Snapshot `HUST-R3-META-2.1.4` và manifest HUST (`PENDING_OWNER_PUBLICATION_APPROVAL`);
- corpus, Golden Dataset, QREL, RAW;
- image và URL chính của web dev.

## Nguyên tắc

1. **Chọn profile lúc build, không lúc runtime.**
   - Build arg `SARAG_CONTENT_PROFILE=dev-synthetic`, mặc định là `hust`.
   - Deploy gate từ chối mọi build `dev-synthetic` có `SARAG_DEPLOY_CONTEXT=production`, và từ chối profile lạ.
2. **Hai image tách biệt.**
   - Image synthetic xoá `content/hust_r3` và manifest HUST trước `next build`. Image HUST không chứa `content/dev_synthetic`.
   - Kiểm marker theo hai chiều: không có ID HUST trong image synthetic, và không có `SYN-` trong image HUST.
3. **Cùng một đường publication.**
   - Profile synthetic vẫn đi qua `validatePublication`, `publicProjection` và kiểm tra `OWNER_APPROVED` như production.
   - Không có nhánh bỏ qua gate.
4. **Chỉ owner ký duyệt.** Claude soạn manifest synthetic ở trạng thái `PENDING_OWNER_PUBLICATION_APPROVAL`. Owner tự ghi `OWNER_APPROVED`, `approvedBy`, `approvedOn` và `decisionSource` sau khi xem danh sách record và digest.
5. **Dữ liệu hư cấu.**
   - ID có tiền tố `SYN-`; tên bắt đầu bằng `[SYNTHETIC]`.
   - Link để `null`, trừ đúng một link tới trang mẫu `example.org` dùng để kiểm hiển thị link đã VERIFIED.
   - Không có tên trường, người hay email thật.

## Nội dung bộ dữ liệu (đề xuất)

| Thành phần | Số lượng | Mục đích kiểm |
|---|---|---|
| Chương trình | 4: 2 trao đổi, 1 cấp bằng, 1 nghiên cứu; 2 quốc gia hư cấu | Tab, bộ lọc quốc gia, bậc học, tìm kiếm |
| Chu kỳ/call | 5, trong đó có 1 call con (subcall) | Chọn phạm vi, nhãn chu kỳ, bảng coverage nhiều dòng |
| Nguồn (docs) | 7: 4 ADMITTED đủ ba tier, 1 PENDING, 1 REJECTED, 1 ADMITTED có link `NOT_VERIFIED` | Projection loại PENDING/REJECTED; link bị giữ lại; nút "Mở nguồn" |
| Coverage | Đủ trạng thái `SOURCED`, `PARTIAL`, `MISSING`, `NOT_FOUND`, `NOT_APPLICABLE` | Màn Điều kiện và Hồ sơ |
| Checklist override, `doc026`, `supersedes` | Mỗi loại ít nhất 1 | Checklist, trích dẫn, màn Mâu thuẫn |

Sinh dữ liệu bằng script tất định `web/scripts/make-dev-synthetic.mjs`, từ một file nguồn viết tay `web/content/dev_synthetic/source.json`. Script ghi ra `data.json`, `overlay.json`, `schema.json` (dùng schema hiện hành), `SNAPSHOT_MANIFEST.json` với digest tính bằng `snapshot-digest.mjs`, và `publication/dev_synthetic/PUBLICATION_MANIFEST.json` ở trạng thái PENDING.

## Thay đổi code dự kiến (nhỏ, có test)

1. **`lib/r3/snapshot.ts`:** nhập content qua một module chọn lúc build, ví dụ `lib/r3/content.ts` được Dockerfile/script thay theo profile. Hiện file đang import cứng `content/hust_r3`.
2. **Deploy gate (`scripts/check-r3-metadata.mjs`, `deploy-gate.mjs`):**
   - đọc profile;
   - từ chối `dev-synthetic` trong bối cảnh production;
   - thêm kiểm marker hai chiều cho output build.
3. **`web/Dockerfile`:** thêm `ARG SARAG_CONTENT_PROFILE`; xoá thư mục content của profile kia trước khi build; thêm label `org.scholarlens.content-profile`.
4. **Chat provider test double** (`CHAT_PROVIDER=synthetic-double`):
   - **Phạm vi:** chỉ có trong image synthetic, bị loại khi build profile `hust`.
   - **Hành vi:** trả câu trả lời cố định, có độ trễ và lỗi theo kịch bản.
   - **Đường đi:** qua đúng `admit → lease → reserve → authorize dispatch → settle`.

   Bộ test này phục vụ ma trận SEC-02 mà không tốn quota LLM.
5. **Test:** unit và e2e cho profile mới; kiểm production build từ chối synthetic; snapshot-digest cho bộ synthetic.

## Triển khai trên GCP dev, không tạo hạ tầng mới

| Hạng mục | Đề xuất | Lựa chọn khác |
|---|---|---|
| Revision | Image synthetic chạy ở revision có tag `synth`, 0 % traffic trên service `scholarlens-web`. URL chính giữ image HUST-pending | Tạm thay revision chính trong cửa sổ test, rồi rollback |
| OAuth | `NEXTAUTH_URL` của revision tag là URL tag. Owner thêm redirect URI `https://synth---scholarlens-web-ymldt56cyq-as.a.run.app/api/auth/callback/google` vào client ScholarLens Web | Dùng phương án thay revision chính, không cần URI mới |
| Database | Database mới `scholarlens_synth` trong instance `sl-dev-pg` sẵn có (không thêm chi phí). Áp migration web bằng job `scholarlens-web-migrate` với secret DSN riêng | Dùng chung DB `scholarlens` và dọn dữ liệu test sau mỗi đợt |
| Truy cập | Web vẫn private; mở `allUsers` tạm thời chỉ khi owner thử bằng trình duyệt, rồi đóng lại. API luôn private | — |
| Chat | Mặc định dùng `synthetic-double`. Gemini/OpenAI live chỉ chạy khi đủ điều kiện đã thống nhất (RPM/TPM/RPD; Project ID và spend limit), tối đa 2 prompt mỗi provider | — |

## Ma trận nghiệm thu Phase 7

| Nhóm | Tiêu chí PASS |
|---|---|
| Publication | Manifest synthetic PENDING thì giao diện chính rỗng (như `b66e1d0`). Sau khi owner ký thì đúng 4 chương trình. PENDING/REJECTED không có trong HTML, payload hay API. HTML không có ID HUST nào |
| Khám phá → Chi tiết → Điều kiện/Hồ sơ/Mâu thuẫn | Desktop và mobile; nút "Mở nguồn" và drawer nguồn; link chưa VERIFIED bị ẩn |
| Tài khoản | Đăng nhập, đăng xuất, đăng nhập lại không trùng bản ghi. Lưu và bỏ lưu chương trình. Lịch sử chat lưu, mở và xoá được. Xoá tài khoản kéo theo xoá dữ liệu liên quan |
| Chat (test double) | Guest và user đều có câu trả lời; giới hạn input; CSRF/origin; 422 khi có field lạ |
| Rate limit và budget | 429 kèm `Retry-After` khi vượt giới hạn mỗi phút, mỗi ngày và token budget. Test double không nhận thêm lượt nào |
| SEC-02 | 2 slot bận thì subject thứ 3 nhận `503 CAPACITY`. Request trùng subject nhận `429 BUSY`. Lỗi trước dispatch thì 0 lượt gọi. Sau timeout thì charge bảo thủ. Kết thúc đợt: 0 reservation mở, 0 slot bị giữ |
| Log | Không có code OAuth, token, cookie, nội dung câu hỏi hay DSN; callback vẫn bị loại khỏi log |
| Dọn dẹp | Gỡ tag, đóng `allUsers`, URL chính vẫn trả 403 cho truy cập ẩn danh và vẫn ở trạng thái HUST-pending |

**Ngoài phạm vi:** RAG evaluation, benchmark embedding, corpus thật, Netlify/Render, push GitHub, tạo hạ tầng mới (database trong instance sẵn có cần owner đồng ý riêng).

**Tuỳ chọn 7C, cần owner đồng ý riêng:** nối `/api/ask` của web vào FastAPI với index tổng hợp `dev-synthetic-smoke` đã có từ ELT smoke. Mục đích là kiểm đường RAG đầu-cuối bằng dữ liệu tổng hợp, không phải để đánh giá chất lượng.

## Owner cần quyết định trước khi triển khai

1. Duyệt phạm vi bộ dữ liệu ở trên (số chương trình, các trạng thái cần có).
2. Chọn cách deploy: revision tag `synth` (cần thêm redirect URI), hay tạm thay revision chính.
3. Chọn database: tạo `scholarlens_synth` trong `sl-dev-pg`, hay dùng chung `scholarlens`.
4. Xác nhận Chat dùng `synthetic-double` làm mặc định. Gemini/OpenAI live vẫn chờ đủ metadata.
5. Có làm tuỳ chọn 7C hay không.

Sau khi code và dữ liệu sẵn sàng, Claude gửi danh sách record và digest để owner tự ký manifest synthetic. Chỉ sau bước đó mới deploy revision synthetic.
