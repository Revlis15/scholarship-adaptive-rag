# Đơn giản hóa ScholarLens ngày 14/12/2026

## Nghiệm thu cuối ngày 14/12/2026

**CODEBASE_SIMPLIFICATION_COMPLETE_WITH_LIMITATIONS**

**Final HEAD của mã đã kiểm thử** là `3dd1fdd431243053392242e9aedbc0522f8f8fde` trên `refactor/software-engineering-optimization-20261213`. Commit chốt sau đó chỉ cập nhật báo cáo này. Xem SHA bàn giao bằng `git log -1 --format=%H -- docs/review/CODEBASE_SIMPLIFICATION_REPORT.md` tại gốc repo. Đối chiếu `git diff --name-only 3dd1fdd HEAD` khi review. Các số liệu cuối dưới đây thay cho kết quả chạy thiếu DB ở cuối báo cáo.

### Cây Git và quy mô

Đếm 632 file tracked. Cây rút gọn ở cấp thư mục chức năng, ghi thêm các điểm vào. Không tính dependencies đã cài, cache, .next, báo cáo test sinh tại máy hoặc các bản xuất tạm. Các nhánh đặt cạnh nhau trên một dòng là thư mục cùng cấp.

```text
ScholarLens-System-Optimization/
├── README.md                          Bắt đầu chạy local
├── pyproject.toml, uv.lock, .env.example   CLI, lock và cấu hình mẫu Python
├── Dockerfile, render.yaml             Đóng gói và cấu hình host API
├── .github/workflows/ci.yml            Kiểm tra tự động
├── env/                                Lock và đầu vào dependency chuyên biệt
├── web/
│   ├── package.json, package-lock.json, next.config.mjs, tsconfig.json, .env.example
│   ├── Dockerfile, netlify.toml          Đóng gói và host web
│   ├── app/
│   │   ├── page.tsx, layout.tsx, globals.css
│   │   ├── r3/                          View, controller, điều hướng
│   │   └── api/                         BFF theo route.ts
│   │       ├── ask/, chat/, health/
│   │       ├── auth/[...nextauth]/, account/, saved/
│   │       └── threads/ và threads/[id]/
│   ├── lib/                             auth.ts, assertion.mjs, origin.mjs
│   │   ├── r3/                          Model, client hỏi đáp, publication
│   │   ├── chat/                        Provider, policy, provenance
│   │   └── server/                      Pool, lưu dữ liệu, quota, dispatch
│   ├── content/                         dev_synthetic/ và hust_r3/
│   ├── publication/                     Manifest và dev_synthetic/
│   ├── public/fonts/                    Font tĩnh
│   ├── netlify/database/migrations/     SQL tài khoản, thread, reservation
│   ├── scripts/                         Build, profile, migration và smoke
│   └── tests/                           Unit, integration, HTTP và công cụ UI
├── src/sarag/
│   ├── app/                             cli.py, http.py, bootstrap.py, pg_rag.py
│   ├── contracts/                       Kiểu lỗi, ID và quy ước dùng chung
│   ├── domain/                          source/, knowledge/, index/, retrieval/, answer/, admission/
│   ├── adapters/                        parsers/, Gold, kho object và model
│   ├── jobs/                            cli.py, admission.py và elt.py
│   ├── pipeline/                        Cấu hình, retrieval, context, profiles/
│   └── storage/                         postgres.py và migrations/
├── research/stage_a_harness/            exp_config.py, driver.py, ckpt.py, netguard/, tests/
├── tests/                               Regression Python ứng dụng
├── fixtures/                            synthetic/, dev_synthetic/, sanitized_synthetic/
├── scripts/                             Hygiene, fixture, Gold, gcp/ và release/
└── docs/                                Hướng dẫn, hợp đồng, runbook
    ├── decisions/                       Quyết định thiết kế
    └── review/                          Biên bản, evidence và báo cáo này
```

| Nhóm không chồng lấn | File | Dòng vật lý của code |
|---|---:|---:|
| Python ứng dụng và lõi dùng chung trong src/sarag | 85 | 15.256 |
| Web app và lib, kể cả CSS và declaration | 68 | 7.081 |
| SQL migration web và Python | 12 | 1.671 |
| Profile JSON | 2 | — |
| Research riêng, gồm 20 Python và .gitattributes | 21 | 5.870 |
| Test và tiện ích test ứng dụng, Python 39 và web 37 | 76 | 22.889 |
| Test research, gồm một JSON | 10 | 4.266 |
| Scripts ở gốc và web | 40 | 4.764 |
| Fixtures, content, publication và font | 47 | — |
| Cấu hình, hạ tầng, lock và file quản lý repo còn lại | 24 | — |
| README, tài liệu vận hành và decisions | 16 | — |
| docs/review | 231 | — |

**Source ứng dụng và lõi chung chiếm 153 file, 22.337 dòng** trước khi cộng SQL và profile. Tính theo vị trí Git, không suy diễn mọi module đều chạy trong từng request. Dòng vật lý gồm dòng trắng, comment và khai báo. Đếm py, ts, tsx, mts, js, mjs, css, sql, ps1 trong nhóm có số dòng. 231 file review gồm 230 file khác và báo cáo này. Không tính code đính kèm evidence vào source. Bảng 293 file ở phần so sánh trước/sau dùng phạm vi khác.

### Cách kiểm chứng bằng source

Đã đối chiếu 61 đích link Markdown tương đối của bộ tài liệu, kể cả báo cáo và trang chuyển tiếp. Kiểm tra các tên file viết trong backtick của CODEBASE_GUIDE (43) và SYSTEM_FLOWS (14) đều tìm được trong Git. Các điểm sau đã đối chiếu trực tiếp với hàm và bên gọi ở HEAD đã kiểm thử.

1. `web/app/page.tsx:18 Home` lấy viewer, snapshot và mode. `web/app/r3/App.tsx:56 R3App` dựng model với `web/lib/r3/model.ts:createModel`. Mở `Learner.tsx:130 Explore` rồi `Detail` dòng 243. Tìm nút có `a="ask"` và nhánh xử lý `data-a` trong controller.
2. `web/app/r3/controller.ts:273 ask` → `send` dòng 237. Với r3, `askBackend` trong `web/lib/r3/ask-client.mjs` gọi `web/app/api/ask/route.ts:22 POST` rồi `/api/v1/ask`. Với provider, `askProvider` dòng 261 → `sendChat` trong `web/lib/chat/chat-client.mjs` → `web/app/api/chat/route.ts:44 POST`. Chỉ provider rag đi tiếp tới `/api/v1/answer`. Synthetic-double kết thúc ở web.
3. `web/lib/chat/provider.mjs:chatMode` và `getChatProvider` chọn nhánh web. Python đọc `ApiSettings.from_env` tại `src/sarag/app/http.py:114`. `create_app` dòng 163 đăng ký route theo cấu hình. Từ `ask` dòng 308 hoặc `answer` dòng 384 theo xác thực, đọc body, validate rồi chuyển sang thread pool. Nhánh answer kiểm dispatch và replay trước khi sinh.
4. Với PostgreSQL đi từ `src/sarag/app/pg_rag.py:PgRag` tới `_current`, `_retrieve`, `pipeline/retrieval.py:Retriever` và `pipeline/context.py:assemble_context_batch`. `storage/postgres.py:PgIndexSearch` đọc index. `generator.generate` dòng 408 trong pg_rag.py đi trước lần kiểm quyền trả kết quả cuối. Phân biệt tuyến này với `jobs/elt.py:run_elt` tạo index và `research/stage_a_harness/driver.py` điều phối thí nghiệm riêng.
5. `web/lib/server/db.ts:getDb` cấp pool. `store.mjs:113 saveTurn` lưu cặp tin nhắn theo owner sau khi có kết quả. `threads/[id]/route.ts` dùng `getThread` và `withholdRevoked` trước khi trả dữ liệu. `openThread` dòng 400 loại phản hồi đã hủy, `restoreTurns` dòng 369 dựng lại từng cặp. `Chat.tsx:TurnView` và `Dialogs.tsx:Drawer` phân biệt nguồn backend với nguồn metadata. Không dùng nhãn trạng thái GEMINI để kết luận vendor.

### Tương thích còn giữ

| Thành phần | Lý do giữ và điều kiện gỡ |
|---|---|
| Tên state GEMINI và GeminiBody | Turn đã lưu và view dùng chung union. Chỉ đổi khi đã kiểm mọi nhánh render, provider lạ và test khôi phục. |
| /api/ask, sandbox và tuyến /api/chat | Các mode có hợp đồng, quyền và đầu ra khác nhau. Chỉ bỏ một đường khi không còn cấu hình, client, CLI hoặc test phụ thuộc và đã chuyển đổi caller. |
| /healthz, /readyz bên cạnh /health, /ready | Probe local và các host dùng tên khác nhau. Chỉ gỡ alias sau khi đối chiếu cấu hình probe từng môi trường. |
| Netlify, Render và migration dưới web/netlify | Vẫn có cấu hình host. Script migrate.mjs cũng đọc SQL này. Chỉ xem xét gỡ cấu hình host khi owner kết thúc hỗ trợ và đã kiểm rollback. Giữ lịch sử SQL. |
| SCHOLARLENS_SYSTEM_ARCHITECTURE.md | Đường dẫn cũ cho evidence. Giữ khi còn liên kết lịch sử. |

### Regression chốt

- Bản xuất `git archive HEAD` sạch. Venv mới cài bằng `uv sync --locked --extra gcp`, verify-fixtures đạt, 24 test HTTP đạt và lệnh uvicorn trong README trả ready=true, demo_enabled=false. Bộ Python đầy đủ chạy với venv riêng sẵn có đã kiểm lock và src của bản xuất. Web cài bằng npm ci offline từ lock, typecheck và Next production build đạt. Gate metadata vẫn pending.
- PostgreSQL 17.12 và pgvector 0.8.7 trong container riêng trên 127.0.0.1, tmpfs, mật khẩu ngẫu nhiên. **732/732 Python, 242/242 web, 63/63 HTTP E2E**, không skip. Đã chạy được các ca DB từng thiếu, kể cả migration, rollback và statement_timeout. Test E2E xác nhận không đọc được thread của người khác, ẩn câu trả lời khi nguồn bị thu hồi, sai index hoặc không xác minh được. Test validation và lifecycle kiểm cấu hình, lỗi HTTP, thứ tự phản hồi, hủy và ghép cặp lịch sử.
- `npm --prefix web run test:fixture` đạt 198/198 trên bản xuất đầy đủ. Không cộng tập con vào tổng. Bản đóng gói dev-synthetic có 194 đạt và 4 skip do chủ đích bỏ snapshot mặc định. Bốn ca này đạt ở cây đầy đủ. Lần đầu truyền biến profile synthetic vào cả test giả lập deploy làm 18 ca thất bại do gate từ chối profile. Đã bỏ biến khỏi môi trường chạy test, giữ nguyên gate và source.
- Chạy Next dev theo README trong bản xuất chọn dev-synthetic, DB thứ hai với migration web và synthetic-double. Chrome headless qua Playwright, 1440×900 và 390×844. Khám phá → chi tiết → Chat → gửi câu hỏi trả 200 và hiển thị câu trả lời mẫu ở cả hai kích thước. Đã xem sáu ảnh, không thấy tràn ngang trang. Không nhận pageerror. Hai container tạm, server và phiên trình duyệt đã đóng.
- Mobile là viewport mô phỏng. Không kiểm thiết bị thật, bàn phím ảo, OAuth hay provider thật. Quyền lịch sử kiểm qua test thay vì đăng nhập Chrome. Không chạy nghiên cứu hoặc Golden, không kiểm cloud hay thay đổi publication. Không có sửa đổi runtime cần thiết sau đối chiếu.

---

## Ghi nhận đợt đơn giản hóa trước khi chốt

**CODEBASE_SIMPLIFICATION_COMPLETE_WITH_LIMITATIONS** trên `refactor/software-engineering-optimization-20261213`. Điểm đầu `a2dc7443e871404b43a5f4613e22336ca0f0ca27`, worktree `ScholarLens-System-Optimization` sạch. Commit `8f7c52b` sửa ứng dụng và bổ sung test. `7732f29` hoàn tất kiểm tra provenance. Commit chứa báo cáo này chỉ sửa tài liệu. Dùng `git diff --name-status a2dc744 HEAD` để đối chiếu danh sách.

## Owner nên bắt đầu ở đâu?

Mở [README](../../README.md), rồi [CODEBASE_GUIDE](../CODEBASE_GUIDE.md). Thử lần theo `Card` → chọn kỳ → `Controller.ask`. Ghi lại URL mà client sẽ gọi trước khi đọc [SYSTEM_FLOWS](../SYSTEM_FLOWS.md). Sau đó xem [ARCHITECTURE](../ARCHITECTURE.md) và [DEVELOPMENT](../DEVELOPMENT.md). Cách tự kiểm tra hữu ích là giải thích được vì sao có thể thấy câu trả lời nhưng chưa có lịch sử lưu trong DB.

## Cấu trúc và thay đổi

| Trước | Sau | Lý do |
|---|---|---|
| `web/app`, `web/lib`, `web/tests` | Giữ vị trí. `app/r3/controller.ts` tách `restoreTurns` khỏi `openThread`. `lib/r3/model.ts` giải thích tên state cũ. | Đọc request, cancellation và điều hướng liền mạch. Kiểu `StoredMessage` và `Turn[]` cho phép bỏ ép kiểu kết quả. Vẫn dùng provider được lưu. |
| `src/sarag/app/http.py` | Sáu cặp biến tùy chọn và field trong một bảng tại `ApiSettings.from_env`. Chuyển rate sang int riêng. Ba điểm bắt lỗi dùng `ValueError`. | Giữ mặc định nếu rỗng. Pydantic ValidationError kế thừa ValueError trong lock hiện tại. Vẫn kiểm model và trả 422. |
| `tests/test_http_api.py` và `web/tests/history-lifecycle.test.mjs` | Bổ sung trường hợp biên cấu hình, ghép cặp thiếu, kỳ khác chương trình và provenance. | Kiểm hành vi có thể quan sát. |
| `web/tests/phase9c-remediation.test.mjs` | Giữ kiểm tra view và route. Chuyển hai kiểm tra phụ thuộc tên biến sang kiểm tra giá trị thực ở test lịch sử. | Lần đầu suite web báo một lỗi do regex đòi `a.provider`. Test mới kiểm provider chưa biết, nhãn rỗng và đủ hai nhãn Gemini. |
| `web/package.json` | `test` dùng `test:fixture` cộng ba file metadata, unit và publication. | Đối chiếu danh sách trước/sau cho cùng 22 file. Chỉ còn một danh sách chung 19 file. E2E riêng giữ nguyên. |
| `README.md` dài và `docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md` | README dẫn vào bốn tài liệu ở `docs/`. Chuyển phần kiến trúc sang `ARCHITECTURE.md`. Giữ liên kết chuyển tiếp ở tên cũ vì biên bản lịch sử có tham chiếu. Chuyển hướng dẫn harness và đóng gói sang `DEVELOPMENT.md`. Thêm `CODEBASE_GUIDE.md` và `SYSTEM_FLOWS.md`. | Tách đọc code, lần request, tra cấu hình và vận hành. Không sửa biên bản cũ. |

Không đổi tên, xóa hoặc di chuyển source, migration, fixture hoặc script. `src/sarag/{domain,adapters,storage,pipeline,jobs}`, `research/`, `env/`, `scripts/`, `fixtures/` và `reports/` vẫn giữ vai trò cũ. Không có thay đổi source ở các nhóm này. Giữ tách biệt mã nghiên cứu, hồ sơ `docs/review/` và output bỏ qua bởi Git.

## Đo trước và sau

Phạm vi đếm là file Git có đuôi py, ts, tsx, mts, mjs, js, sql, ps1, sh, yml, yaml, toml, json và Dockerfile, bỏ tên chứa lock và cây docs, fixtures, web/content, research. Có test, manifest công bố và cấu hình. So sánh với `a2dc744` bằng cách đếm dòng vật lý kể cả dòng trống, không phải LOC nghiệp vụ.

| Chỉ dấu | Trước | Sau |
|---|---:|---:|
| File trong phạm vi và số thư mục cha sâu nhất tính từ root | 293 / 5 | 293 / 5 |
| Dòng vật lý | 51.902 | 51.988 |
| Khối 10 dòng trùng nguyên văn, tính lượt dư kể cả cửa sổ chồng nhau trong py, ts, tsx, mjs | 33 | 33 |
| Nút If và For trong AST của ApiSettings.from_env | 8 | 3 |
| Dòng openThread đến trước deleteThread, bỏ dòng trống ngoài cùng | 32 | 19 |
| Lượt ghi đường dẫn tests/ trong npm scripts | 46 | 27 |
| Cài dependency app / tiến trình để chạy web và API | 2 / 2 | 2 / 2 |

Số dòng tăng chủ yếu do thêm test và trình bày từng trường của turn. Một phần trách nhiệm chuyển hàm, độ phức tạp toàn chương trình chưa được đo. Không giảm số biến cấu hình hay số bước hệ thống cần. README nay đưa ra một cặp lệnh khởi động có kết quả mong đợi và phân biệt ba đường chạy probe, test cục bộ và runtime có quyền.

Không thấy file trùng nguyên văn dài hơn 10 dòng trong tập đếm. Các đoạn tương tự ở fixture test, chữ ký `consume` trong replay và đối chiếu Gold không đủ cơ sở để gộp trách nhiệm. Git chỉ theo dõi một `fixtures/synthetic/gold_adapter_cases.jsonl`. Không gỡ dependency. `starlette.testclient.httpx.__name__` trả `httpx2` và `react-dom` là peer của Next trong lock. Không phát hiện import bỏ quên bằng Ruff và kiểm TypeScript bổ sung. Phép quét không chứng minh mọi export hoặc script đều có người dùng bên ngoài. Không đo hay suy diễn tăng tốc.

## Bằng chứng local ban đầu trước khi bổ sung PostgreSQL

Windows, Python 3.12.13, Node 22.14.0, npm 11.18.0. Xuất snapshot từ Git vào thư mục tạm riêng trong worktree. Không mang .env hoặc node_modules vào bản xuất. Dùng venv riêng đã có, chỉ định src của bản xuất cho pytest. Web cài riêng từ cache npm offline theo lock. Không lấy số pass của đợt trước cộng vào.

| Kiểm tra | Kết quả |
|---|---|
| Trước và sau tách hàm | 24 test HTTP API và 2 test lifecycle đạt ở cả hai lần. Sau cập nhật C7 chạy lại 2 lifecycle và 12 remediation đều đạt. |
| Python trên bản xuất `8f7c52b` | 655 đạt, 77 bỏ qua vì thiếu DB thử riêng. Sau đó chỉ thay hai test web và tài liệu. |
| Ruff check, format --check, mypy strict | Đạt. Format 138 file, mypy 85 file. `uv lock --check --offline` đạt, sync --check xác nhận 56 package đã khớp. Không cài lại Python từ đầu. |
| Import, CLI | Nạp được ba entry point. Help của sarag và sarag-job, verify-fixtures, ingest t06_table_ok --chunk thành công. |
| Web trên bản xuất `7732f29` | npm ci offline cài 64 package. Typecheck, kiểm noUnusedLocals và noUnusedParameters, Next production build đạt. Gate kiểm 281 file build, publication vẫn pending. |
| npm test | 239 đạt, 3 bỏ qua cần PostgreSQL thật. |
| npm run test:fixture | 195 đạt, 3 bỏ qua. Đây là tập con. Lần chạy trên bản xuất cũ còn lỗi regex C7 được loại khỏi kết luận. |
| HTTP E2E | 62 đạt, 1 bỏ qua vì PGlite không kiểm được statement_timeout của server. |
| Khởi động local | Uvicorn loopback 18371 trả ready=true, demo_enabled=false. Next dev loopback 18372 trả HTTP 200. Đã đóng hai tiến trình do đợt này mở. |
| Repository | Kiểm tra hygiene, git diff --check và đích liên kết Markdown tương đối của bộ tài liệu. |
