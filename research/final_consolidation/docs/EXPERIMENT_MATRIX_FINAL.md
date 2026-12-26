# Ma trận thí nghiệm cuối cùng, Stage A–G

Trạng thái: `PROVISIONAL_NOT_HUMAN_VALIDATED` · bảng sinh từ `EXPERIMENT_RESULTS_MASTER.csv`

Mỗi dòng là một cấu hình có kết quả. Chênh lệch luôn là ghép cặp theo câu hỏi, CI95 bootstrap. "–" là không báo cáo. Loại bằng chứng được giải thích ở cuối.

## Stage A: embedding và chunking (73 câu Dev)

| ID | Cấu hình | nDCG@10 | Recall@5 | MRR@10 | ΔnDCG@10 so với E004M |
|---|---|---|---|---|---|
| E000 | E5-small dense (baseline) | 0,602 | 0,637 | 0,598 | −0,175 [−0,256; −0,096] |
| E011S | E5, 900-char chunks | 0,586 | 0,664 | 0,582 | −0,190 [−0,278; −0,105] |
| E011O | E5 + overlap 150 | 0,627 | 0,644 | 0,633 | −0,149 [−0,237; −0,064] |
| E001 | E5 + structural chunking | 0,606 | 0,671 | 0,601 | −0,170 [−0,254; −0,087] |
| E001L | BM25 | 0,574 | 0,626 | 0,570 | −0,202 [−0,300; −0,103] |
| E002R | E5 + BM25 hybrid RRF | 0,603 | 0,676 | 0,583 | −0,173 [−0,264; −0,085] |
| E003D | E5 + dedup (offline replay) | 0,602 | 0,637 | 0,598 | −0,175 [−0,256; −0,096] |
| E004M | BGE-M3 dense (C00) | 0,776 | 0,799 | 0,796 | – |
| E004Q | Qwen3 embedding dense | 0,788 | 0,833 | 0,805 | +0,012 [−0,034; +0,060] |
| E021H | BGE-M3 + BM25 RRF | 0,685 | 0,731 | 0,662 | −0,091 [−0,172; −0,012] |
| E021O | BGE-M3 + overlap 150 | 0,796 | 0,813 | 0,837 | +0,019 [−0,002; +0,043] |
| E021T | BGE-M3 + structural | 0,754 | 0,806 | 0,760 | −0,022 [−0,049; +0,002] |

## Stage B: rerank, trộn điểm, chunk token (73 câu Dev)

| ID | Cấu hình | nDCG@10 | Recall@5 | MRR@10 | ΔnDCG@10 so với C00 |
|---|---|---|---|---|---|
| C00 | Dense (control) | 0,776 | 0,799 | 0,796 | – |
| R50 | Dense + rerank 50 | 0,812 | 0,881 | 0,814 | +0,036 [−0,021; +0,096] |
| C01/R30 | Dense + rerank 30 | 0,809 | 0,874 | 0,813 | +0,033 [−0,023; +0,093] |
| W90 | RRF 0.9/0.1 | 0,772 | 0,840 | 0,774 | −0,004 [−0,038; +0,031] |
| E021H | RRF 0.5/0.5 | 0,685 | 0,731 | 0,662 | – |
| BM25 | BM25 | 0,574 | 0,626 | 0,570 | – |
| TOK512 | Token chunks 512/64 | 0,776 | 0,833 | 0,800 | −0,001 [−0,023; +0,023] |
| C11 | TOK512 + rerank 30 | 0,830 | 0,861 | 0,851 | +0,054 [+0,001; +0,111] |

## Stage B, tiền xử lý (73 câu Dev)

| ID | Biến thể | ΔnDCG@10 so với P00 | Ghi chú |
|---|---|---|---|
| P01 | Noise cleaning | −0,003 [−0,016; +0,007] | – |
| P02 | Document header | +0,080 [+0,022; +0,145] | Holm p 0.012; gain sits in one document: +0.007 [-0.023; 0.038] without it |
| P02P | Wrong header (placebo) | −0,116 [−0,167; −0,067] | – |
| P03 | Table header context | −0,004 [−0,013; +0,001] | – |
| P06 | P01+P02+P03 | +0,084 [+0,023; +0,150] | Holm p 0.012; +0.012 [-0.023; 0.047] without one document |

## Stage C: generator (73 câu Dev)

| ID | Cấu hình | GAS Sonnet | GAS Sol | ΔGAS Sonnet so với G010B | ΔGAS Sol | Loại |
|---|---|---|---|---|---|---|
| G010A | Qwen3-4B BF16 | 0,338 | 0,314 | −0,118 [−0,186; −0,051] | −0,119 [−0,186; −0,055] | negative |
| G010B | Qwen3-8B BF16 | 0,456 | 0,433 | – | – | mốc |
| G010C | Qwen3-8B FP8 (W8A16) | 0,478 | 0,426 | +0,022 [−0,022; +0,069] | −0,006 [−0,036; +0,023] | insufficient evidence |
| G010D | Qwen3-14B FP8 (W8A16) | 0,485 | 0,481 | +0,029 [−0,042; +0,103] | +0,049 [−0,027; +0,126] | insufficient evidence |
| G010E | gpt-oss-20b MXFP4 (exploratory) | 0,454 | 0,428 | −0,001 [−0,084; +0,082] | −0,005 [−0,094; +0,082] | failed equivalence pilot |

## Stage D: context (73 câu Dev)

| ID | Cấu hình | GAS Sonnet | GAS Sol | ΔGAS Sonnet so với C00 | ΔGAS Sol | Loại |
|---|---|---|---|---|---|---|
| C00 | Dense top 5 | 0,456 | 0,433 | – | – | mốc |
| C01 | Rerank 30, top 5 | 0,501 | 0,454 | +0,046 [−0,032; +0,126] | +0,021 [−0,070; +0,112] | insufficient evidence |
| C11 | TOK512 + rerank 30, top 5 | 0,467 | 0,428 | +0,011 [−0,076; +0,097] | −0,004 [−0,093; +0,083] | insufficient evidence |

## Stage E: cấu hình cố định (73 câu Dev)

| ID | Cấu hình | GAS Sonnet | GAS Sol | ΔGAS Sonnet so với C00 | ΔGAS Sol | Loại |
|---|---|---|---|---|---|---|
| C00 | BGE-M3 dense (anchor) | 0,463 | 0,436 | – | – | mốc |
| G021 | Evidence cap 1,500 | 0,455 | 0,441 | −0,008 [−0,067; +0,050] | +0,005 [−0,046; +0,057] | insufficient evidence |
| G023 | Optional citation | 0,474 | 0,449 | +0,011 [−0,029; +0,052] | +0,013 [−0,024; +0,051] | insufficient evidence |
| G024 | Narrow abstention (Best Fixed) | 0,506 | 0,449 | +0,043 [+0,001; +0,092] | +0,013 [−0,029; +0,059] | selected on Dev, not replicated |
| G001 | E5 dense | 0,357 | 0,321 | −0,106 [−0,190; −0,027] | −0,115 [−0,198; −0,035] | negative |
| G002 | BM25 | 0,359 | 0,354 | −0,104 [−0,199; −0,014] | −0,082 [−0,183; +0,017] | negative |
| G003 | Hybrid RRF | 0,353 | 0,345 | −0,110 [−0,196; −0,027] | −0,092 [−0,178; −0,006] | negative |
| G005 | Qwen3 embedding | 0,459 | 0,434 | −0,004 [−0,076; +0,069] | −0,003 [−0,068; +0,065] | insufficient evidence |

## Stage F: định tuyến (73 câu Dev)

| ID | So sánh | ΔGAS Sonnet | ΔGAS judge thứ hai | Loại |
|---|---|---|---|---|
| F0 | margin12 trừ C00, phát lại | +0,018 [−0,024; +0,065] | +0,029 [−0,030; +0,091] (Sol) | insufficient evidence |
| A002 | định tuyến từ khóa trừ C00 | −0,010 [−0,031; 0,000] | – | negative |
| F1 | ADAPTIVE trừ G024 | +0,022 [−0,038; +0,082] | +0,035 [−0,021; +0,095] (Luna) | insufficient evidence |
| F1 | ADAPTIVE trừ G024R | +0,047 [−0,015; +0,112] | +0,021 [−0,044; +0,088] (Luna) | insufficient evidence |
| F1 | G024R trừ G024 | −0,025 [−0,112; +0,063] | +0,014 [−0,072; +0,101] (Luna) | insufficient evidence |

## Stage G: tập giữ kín, ΔGAS Sonnet

| Vai trò | So sánh | Validation (30) | Test (36) | Gộp (66) | Gộp, Luna |
|---|---|---|---|---|---|
| H1 | ADAPTIVE trừ G024 | +0,133 [+0,017; +0,267] | +0,013 [−0,006; +0,039] | +0,068 [+0,011; +0,134] | +0,071 [+0,008; +0,141] |
| H2 | G024 trừ C00 | +0,003 [−0,064; +0,092] | −0,009 [−0,056; +0,039] | −0,004 [−0,044; +0,043] | 0,000 [−0,049; +0,045] |
| H3 | ADAPTIVE trừ G024R | +0,008 [−0,117; +0,144] | −0,013 [−0,119; +0,089] | −0,003 [−0,085; +0,079] | −0,001 [−0,080; +0,076] |
| mô tả | G024R trừ G024 | +0,125 [−0,067; +0,306] | +0,026 [−0,079; +0,132] | +0,071 [−0,029; +0,175] | +0,071 [−0,030; +0,178] |
| mô tả | ADAPTIVE trừ C00 | +0,136 [−0,006; +0,297] | +0,004 [−0,038; +0,047] | +0,064 [−0,006; +0,142] | +0,070 [−0,010; +0,152] |

## Loại bằng chứng

| Nhãn trong CSV | Nghĩa |
|---|---|
| exploratory | Chạy trên Dev, không hiệu chỉnh đa so sánh |
| insufficient evidence | CI chứa 0 hoặc không đạt điều kiện đã khóa. Không có nghĩa là tương đương |
| negative | Kết quả bất lợi cho biến thể |
| selected on Dev, not replicated | Được chọn trên Dev nhưng lợi thế không lặp lại ở tập giữ kín |
| replication limitation | Hai phần cứng cho kết quả chưa khớp theo dung sai đã khóa |
| failed equivalence pilot | Runtime CPU không khớp runtime tham chiếu; chỉ thăm dò |
| confirmatory | Phân tích gộp đã định trước ở Stage G |
| not established | Giả thuyết phụ H3 không đạt |
