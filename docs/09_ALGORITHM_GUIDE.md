# 09. Hướng dẫn thuật toán

Mỗi mục nói rõ thuật toán nằm ở **sản phẩm**, **nghiên cứu** hay **sandbox**. Không thuật toán nào dưới đây là mới; đóng góp là hệ thống và phép đánh giá có kiểm soát.

| # | Thuật toán | Sản phẩm | Nghiên cứu |
|---|---|---|---|
| 1 | Dense retrieval, cosine | ✓ | ✓ |
| 2 | Chia chunk | Cố định | Cố định, theo cấu trúc, theo token |
| 3 | BM25 | – | ✓ |
| 4 | RRF và weighted RRF | – | ✓ |
| 5 | Reranking bằng cross-encoder | – | ✓ |
| 6 | Adaptive: rerank khi hai điểm đầu sát nhau | – | ✓ |
| 7 | Chọn context | Theo số từ | Theo token của Qwen |
| 8 | GAS | – | ✓ |
| 9 | nDCG, Recall, MRR | – | ✓ |
| 10 | Kiểm định thống kê | – | ✓ |
| 11 | Xác định phạm vi, tiền đề | ✓ | – |
| 12 | Giữ chỗ ngân sách | ✓ | – |

## 1. Dense retrieval

**Vấn đề.** Câu hỏi và thông báo dùng từ khác nhau, có khi khác ngôn ngữ. So khớp từ bỏ sót.

**Công thức.** Với vector đã chuẩn hóa, `cos(q, d) = q · d`. BGE-M3 cho vector 1.024 chiều.

**Vào → ra.** Câu hỏi → danh sách `(chunk_id, điểm)`, điểm cao trước, hòa thì theo `chunk_id`.

```text
v = embed(câu hỏi); chuẩn hóa v
với mỗi chunk trong phạm vi: điểm = v · vector(chunk)
trả về k chunk điểm cao nhất
```

**Mã.** Sản phẩm: `src/sarag/storage/postgres.py` `PgIndexSearch.search_dense`. Nghiên cứu: `research/stage_f/adaptive/pipeline.py` `ExactIndex`. **Tham số:** `dense_k=50`, `top_k=10`.

**Độ phức tạp.** Quét hết O(n·d). Với n = 453, d = 1.024 là rất nhỏ.

**Bằng chứng.** nDCG@10 trên 73 câu Dev: BGE-M3 0,776; E5-small 0,602; BM25 0,574. Qwen3 Embedding 0,788, chênh +0,012 [−0,034; +0,060] so với BGE-M3.

**Ưu:** nhận ra câu cùng nghĩa dù dùng từ khác; đa ngôn ngữ. **Nhược:** kém với mã số, tên riêng hiếm; cần chạy model.

**Hỏi ở hội đồng:** *Vì sao chọn BGE-M3?* Tốt hơn rõ rệt hai lựa chọn đầu; Qwen3 không được chứng minh tốt hơn.

## 2. Chia chunk

`src/sarag/pipeline/chunkers.py` có ba cách; cả ba giữ vị trí nguồn của từng chunk.

| Lớp | Cách làm |
|---|---|
| `FixedSizeChunker` | Nối các khối rồi cắt cửa sổ 1.200 ký tự, có thể cắt giữa từ. **Sản phẩm** |
| `RecursiveChunker` | Cắt theo đoạn, dòng, câu, rồi khoảng trắng |
| `SectionAwareChunker` | Không vượt ranh giới mục |

Theo token: `research/stage_a_harness/token_chunker.py`. **Kết quả:** gối đầu 150 ký tự +0,019 [−0,002; +0,043]; theo cấu trúc −0,022 [−0,049; +0,002]; 512 token −0,001 [−0,023; +0,023]. Không cách nào được chứng minh tốt hơn 1.200 ký tự.

## 3. BM25

**Công thức** (IDF kiểu Lucene, luôn không âm):

```text
IDF(t) = ln(1 + (N − df + 0,5) / (df + 0,5))
điểm(q, d) = Σ IDF(t) · tf · (k1 + 1) / (tf + k1 · (1 − b + b · |d| / avgdl))
```

`N` số chunk, `df` số chunk có từ t, `tf` số lần t xuất hiện, `|d|` độ dài, `avgdl` độ dài trung bình. **Tham số:** `k1=1,2`, `b=0,75`.

**Ví dụ.** N = 100, df = 4: IDF = ln(1 + 96,5/4,5) ≈ 3,11. Chunk dài trung bình có tf = 2: 3,11 · 2 · 2,2 / (2 + 1,2) ≈ 4,28.

**Mã.** `src/sarag/pipeline/retrieval.py` `InMemoryLexicalIndex`; tách từ `src/sarag/domain/retrieval/tokenizer.py` `VietnameseTokenizer`. Sản phẩm có mã này nhưng cấu hình `mode: dense` không gọi tới.

**Độ phức tạp.** O(|q| · n) cho mỗi câu, vì mã quét mọi chunk với từng từ của câu hỏi; cộng O(n log n) để xếp hạng.

**Ưu:** rẻ, giải thích được. **Nhược:** không hiểu từ đồng nghĩa; thông báo dùng nhiều từ chung.

## 4. Reciprocal Rank Fusion

`RRF(d) = Σ 1 / (k + hạng(d))`, `k = 60`. Trộn theo hạng nên không cần đưa hai thang điểm về một. Bản có trọng số: `Σ w · 1/(k + hạng)`.

**Ví dụ.** Chunk đứng 1 ở dense, 3 ở BM25: 1/61 + 1/63 ≈ 0,0323.

**Mã.** `src/sarag/pipeline/retrieval.py` `rrf`; trọng số `research/experiment_scripts/stage_b/br4_weighted_rrf.py` `wrrf`.

**Độ phức tạp.** O(m log m) với m là số chunk trong các danh sách.

**Bằng chứng.** Trộn đều làm nDCG@10 giảm 0,091 [−0,172; −0,012]. Không trọng số nào hơn dense. *Suy luận của tác giả, chưa kiểm riêng:* BM25 kém hơn nhiều nên kéo đoạn không phù hợp lên.

## 5. Reranking

Cross-encoder đọc câu hỏi và đoạn cùng lúc, nên xếp hạng kỹ hơn nhưng phải chạy một lần cho mỗi cặp.

```text
c = 30 chunk đầu của dense
điểm[i] = model(câu hỏi, c[i])      # theo lô 4
xếp theo điểm giảm dần; hòa thì theo hạng dense
```

**Mã.** `research/stage_f/adaptive/pipeline.py` `rerank`; `research/stage_a_harness/reranker.py` `CrossEncoderScorer`. **Tham số:** 30 ứng viên, lô 4.

**Độ phức tạp.** Mỗi câu hỏi chạy model cho 30 cặp, nên chi phí tăng tuyến tính theo số ứng viên và độ dài đoạn.

**Bằng chứng.** Trên Dev +0,033 nDCG@10 [−0,023; +0,093]. Thời gian chuẩn bị prompt trên CPU: 15,81 s so với 0,13 s.

## 6. Adaptive RAG

**Ý tưởng.** Chỉ trả chi phí rerank cho câu mà dense lưỡng lự. Khoảng cách giữa điểm thứ nhất và thứ hai (`margin12`) nhỏ nghĩa là lưỡng lự.

```text
margin12 = cos(hạng 1) − cos(hạng 2)
nếu margin12 < 0,008915301635457173: rerank 30 ứng viên (G024R)
ngược lại: giữ thứ tự dense (G024)
lấy 5 đoạn đầu trong 4.096 token → prompt → Qwen3-8B
```

**Mã.** `research/stage_f/adaptive/pipeline.py`: `Policy`, `rerank`, `Packer`, `Pipeline.prepare`. Ngưỡng khóa ở `research/stage_f/FINAL_ADAPTIVE_POLICY.json`.

**Học ngưỡng.** `research/stage_f/scripts/router.py`: `fit` thử tỷ lệ rerank 0–100 % theo bước 10 %, chọn GAS trung bình cao nhất, không vượt ngân sách 50 %. `cross_fit` chia 5 phần: ngưỡng cho mỗi phần học từ bốn phần còn lại, tránh đánh giá trên dữ liệu đã dùng để học.

**Ví dụ.** Hai điểm đầu 0,712 và 0,706: margin 0,006 < 0,0089, nên rerank. 0,74 và 0,70: không.

**Bằng chứng trên 66 câu giữ kín.** Rerank 19,7 % số câu. GAS 0,487 so với G024 0,419 và G024R 0,491. H1 chưa xác lập (p Holm = 0,086). Trung bình 3,20 s, nhưng phân vị 95 gần bằng luôn rerank: 15,95 s so với 16,76 s.

**Ưu:** ít lần rerank hơn. **Nhược:** ngưỡng học từ 73 câu; câu bị rerank vẫn chậm; tín hiệu chỉ nhìn hai điểm.

**Không được nói:** Adaptive tốt hơn, tương đương, hay rẻ hơn G024.

## 7. Chọn context

Sản phẩm `assemble_context` (`src/sarag/pipeline/context.py`): theo thứ hạng, bỏ đoạn trùng SHA-256, tối đa 8 đoạn và 3.000 từ, có thể cắt đoạn cuối. Nghiên cứu `Packer`: tối đa 5 đoạn, 4.096 token, dừng ở đoạn đầu tiên không vừa, không cắt.

## 8. Grounded Answer Score (GAS)

**Vấn đề.** Cần một số đo vừa tính đủ ý vừa tính có căn cứ.

```text
điểm(ý) = 1,0 nếu đúng và context hỗ trợ
          0,5 nếu đúng một phần và context hỗ trợ
          0   trong các trường hợp còn lại
GAS(câu) = trung bình điểm các ý bắt buộc
câu cần từ chối: 1 nếu từ chối phù hợp, ngược lại 0
GAS(cấu hình) = trung bình trên các câu
```

**Ví dụ.** Ba ý: đúng có căn cứ, đúng một phần có căn cứ, đúng nhưng context không có. GAS = (1 + 0,5 + 0)/3 = 0,5.

**Mã.** `research/experiment_scripts/stage_c/execution/stagec_gas.py`: `claim_credit`, `score_item`, `aggregate`.

**Lưu ý.** GAS 0,49 không có nghĩa "49 % câu đúng". Người chấm từng ý là model ngôn ngữ, chưa được người kiểm.

## 9. Chỉ số truy hồi

`research/experiment_scripts/stage_a/local_baseline/e000_metrics.py`, tính ở **cấp tài liệu**:

- `Recall@5`: tỷ lệ tài liệu liên quan nằm trong 5 tài liệu đầu.
- `MRR@10`: 1/hạng của tài liệu liên quan nhất đầu tiên.
- `nDCG@10 = DCG / IDCG`, `DCG = Σ mức / log2(hạng + 1)`, mức 0–3, dạng tuyến tính.

Quyển đồ án (công thức 5.2) viết nDCG với mức nhị phân. Hai cách cho cùng kết quả, vì cả 165 phán quyết của bộ dữ liệu đều có mức 3 và hệ số chung triệt tiêu trong tỷ số.

**Ví dụ nDCG** (minh họa công thức tổng quát, không lấy từ bộ dữ liệu). Hai tài liệu mức 3 và 1, kết quả xếp ngược: DCG = 1 + 3/1,585 = 2,893; IDCG = 3 + 1/1,585 = 3,631; nDCG = 0,797.

## 10. Kiểm định thống kê

| Bước | Mã | Ý nghĩa |
|---|---|---|
| Bootstrap ghép cặp | `stagec_gas.py` `paired`, `analyze_fg.py` `boot` | 10.000 lần lấy lại, khoảng tin cậy 95 % |
| Sign-flip | `analyze_fg.py` `sign_flip` | p hai phía; đổi dấu các chênh lệch khác 0 |
| Holm | `analyze_fg.py` `holm` | Hiệu chỉnh cho hai giả thuyết chính H1, H2 |
| Bootstrap theo cụm | `analyze_g.py` `cluster_boot` | Câu chung nguồn được lấy cùng nhau |
| Trung vị ba lượt | `luna3.py` | Giảm nhiễu của judge Luna |

`analyze_fg.py` ở `research/stage_f/scripts/`; `analyze_g.py`, `analyze_g3.py` và `luna3.py` ở `research/stage_g/scripts/`.

**Vì sao H1 có khoảng tin cậy không chứa 0 mà vẫn "chưa xác lập"?** Quy tắc đặt trước đòi cả p Holm ≤ 0,05. p là 0,086, dựa trên 9 câu có điểm khác nhau. Khi các câu chung nguồn được lấy cùng nhau, khoảng tin cậy là [−0,009; +0,165] và chứa 0.

## 11. Xác định phạm vi và tiền đề (sản phẩm)

`src/sarag/app/product_scope.py`. `entities` tìm tên riêng hoặc viết tắt; từ xuất hiện ở hơn 25 % tài liệu (`GENERIC_SHARE`) bị coi là từ chung. `resolve` chọn tập tài liệu; Nhiều chương trình được nêu cùng lúc thì mỗi nhóm tài liệu được tìm riêng và kết quả xếp xen kẽ. `check_premise` so câu hỏi với danh mục: sai quốc gia hoặc loại chương trình thì dừng; lệch năm hoặc bậc học chỉ thêm ghi chú. Quy tắc cố định, không học máy; có thể bỏ sót cách diễn đạt lạ.

## 12. Giữ chỗ ngân sách (sản phẩm)

```text
giữ chỗ = ước lượng token vào + token ra tối đa, trong một transaction
đánh dấu DISPATCHED ngay trước khi gọi
xong: tính đúng usage; không rõ usage thì tính đủ phần đã giữ
API báo chưa gọi model: 0
nhà cung cấp từ chối trước khi sinh: phần ước lượng đầu vào
timeout hoặc lỗi khác: tính đủ phần đã giữ
```

`web/lib/server/ratelimit.mjs` `reserveBudget`, `settleBudget`; `web/lib/server/dispatch.mjs` `runReserved`. Chi phí USD được giữ riêng ở API: `src/sarag/app/llm_budget.py` `PgSpendLedger`.
