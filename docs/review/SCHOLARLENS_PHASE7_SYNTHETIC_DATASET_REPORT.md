# ScholarLens · Phase 7A: bộ dữ liệu tổng hợp và content profile

24/11/2026 · Branch `deploy/gcp-dev-v1.2` · commit `c5214be` (triển khai) + `e37598e` (sửa nhỏ).

**Trạng thái:** `SYNTHETIC_DATASET_READY — PUBLICATION_OWNER_APPROVED` (`02bf7b6`)

## Bộ dữ liệu `DEV-SYNTHETIC-1`

| Thành phần | Số lượng | Ghi chú |
|---|---|---|
| Chương trình | 4 | 2 trao đổi, 1 cấp bằng, 1 nghiên cứu; 2 quốc gia hư cấu (Nordhaven, Valdoria) |
| Chu kỳ | 5 | Thêm 1 dòng call con `SYN-ROW-BOREAL-2027-C2` (subcall) |
| Nguồn | 7 | 5 ADMITTED (tier hust/partner/reg), 1 PENDING, 1 REJECTED |
| Coverage | 6 dòng × 9 nhóm | Đủ trạng thái: SOURCED, PARTIAL, MISSING, NOT_FOUND, NOT_APPLICABLE, HISTORICAL, UNSPECIFIED, NOT_CAPTURED |
| Link | 2 | `example.org`: 1 link VERIFIED (được hiển thị), 1 link NOT_VERIFIED (bị ẩn) |

- **Nhận diện:** mọi ID bắt đầu bằng `SYN-`; tên chương trình và tiêu đề nguồn bắt đầu bằng `[SYNTHETIC]`.
- **Nhãn trên UI:** dải thông báo ghi "[SYNTHETIC] Dữ liệu thử nghiệm hư cấu…". Ở chế độ Chat, dải thông báo ghi "synthetic-double (TEST DOUBLE)".
- **Không dùng dữ liệu thật:** không có người, email (trừ `@example.invalid` của tài khoản test), nguồn hay ID nào của HUST.

## Sinh tất định và provenance

- **Nguồn duy nhất:** `web/scripts/make-dev-synthetic.mjs`. Chạy với `--check` để kiểm các file sinh ra không lệch khỏi script.
- **Đầu ra:**
  - `web/content/dev_synthetic/` gồm `data`, `overlay`, `schema` (chung schema HUST, chỉ là cấu trúc), `url-policy` và `SNAPSHOT_MANIFEST.json`;
  - `web/publication/dev_synthetic/PUBLICATION_MANIFEST.json`;
  - `fixtures/dev_synthetic/html/*.html` cùng `elt_manifest.json` (RAW cho Phase 7C, cùng 7 nguồn).
- **Provenance:** `sourceSha256` là SHA-256 của chính script sinh dữ liệu. Digest tính bằng định dạng `hust-r3-snapshot-digest/1`, trên đường dẫn `web/content/dev_synthetic`.

## Content profile lúc build

- **Chọn profile:** build arg `SARAG_CONTENT_PROFILE`, mặc định `hust`. Script `scripts/select-content-profile.mjs` chạy trong Dockerfile trước `npm run build`.
- **Image synthetic:** xoá snapshot HUST, manifest HUST và hai công cụ export HUST.
- **Image HUST:** xoá dữ liệu synthetic, test double `synthetic-double` và các script Phase 7.
- **Build production:** `contentProfile()` từ chối profile synthetic khi có tín hiệu deploy Netlify hoặc `SARAG_DEPLOY_CONTEXT`. Test `phase7.test.mjs` kiểm hành vi này.
- **Quét build output hai chiều:**
  - build synthetic không được chứa `hust-0`, `doc-0`, `hust-r3-meta-`, `erasmus`, `ulsan`;
  - build HUST không được chứa `syn-doc-`, `syn-ex-`, `dev-synthetic-1`.

  Cả hai build đều đạt 0 vấn đề.
- **Image synthetic `c5214be` (bản manifest còn pending):** không có thư mục `content/` nào trong image. Các chuỗi khớp mẫu HUST chỉ là tên phiên bản trong hai script công cụ; hai script này đã được loại ở `e37598e`.
- **Publication gate:** không đổi. Profile synthetic vẫn đi qua `validatePublication`, `publicProjection` và yêu cầu `OWNER_APPROVED` khi chạy trên Cloud Run.

## Gói phê duyệt manifest synthetic

| Trường | Giá trị |
|---|---|
| `publicationId` | `DEV-SYNTHETIC-PUBLICATION-1` |
| `snapshotVersion` | `DEV-SYNTHETIC-1` |
| `snapshotSha256` | `493c9753f012d869f8d2b2180ba37413b2e4c2f34445d8e5d426efe5790f5653` |
| Chương trình công bố | `SYN-EX-AURORA`, `SYN-EX-BOREAL`, `SYN-DEG-MERIDIAN`, `SYN-RES-LANTERN` |
| Chu kỳ công bố | `SYN-CY-AURORA-2027`, `SYN-CY-BOREAL-2027`, `SYN-CY-BOREAL-2028`, `SYN-CY-MERIDIAN-2027`, `SYN-CY-LANTERN-2027` |
| Nguồn công bố (ADMITTED) | `SYN-DOC-AURORA-CALL`, `SYN-DOC-BOREAL-PARTNER`, `SYN-DOC-MERIDIAN-GUIDE`, `SYN-DOC-LANTERN-CALL`, `SYN-DOC-REGULATION` |
| Nguồn không công bố | `SYN-DOC-MERIDIAN-DRAFT` (PENDING), `SYN-DOC-LANTERN-OLD` (REJECTED) |
| Field công bố | Giống đề xuất HUST: không có `ver`, `sha`, `linkAudit`. Link chỉ hiện khi nguồn ADMITTED và link đã VERIFIED |
| Không công bố | `issues`, overlay `admin` |

Cập nhật 24/11/2026: owner phê duyệt bằng tin nhắn, đúng digest và phạm vi ở trên. Commit `02bf7b6` đặt `status: OWNER_APPROVED`, với `approvedBy`, `approvedOn` và `decisionSource` chép nguyên văn từ tin nhắn của owner. Phê duyệt này chỉ áp dụng cho dữ liệu synthetic trên GCP dev. Claude không tự ký thay owner.

Manifest HUST `HUST-R3-PUBLIC-PROPOSAL-1` vẫn giữ `PENDING_OWNER_PUBLICATION_APPROVAL`, không đổi.

## Kiểm thử local

- **Web:** unit 190 pass, 0 fail, 3 skip (có test mới `phase7.test.mjs`, 7 test). Build HUST đạt; e2e HUST 57 pass, 0 fail, 1 skip. Build synthetic đạt.
- **Python:** 426 pass (gồm `test_phase7_synthetic.py`, chạy với PostgreSQL 17 + pgvector cục bộ). ruff và mypy đạt.
- **Đầu-cuối local:** harness `scripts/phase7-functional.mjs` đạt **31/31** kiểm tra. Hệ thống gồm web synthetic, FastAPI dùng backend Postgres và PostgreSQL cục bộ. Chi tiết trong báo cáo chức năng.
