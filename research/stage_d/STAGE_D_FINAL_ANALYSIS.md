# Stage D: phân tích so sánh context · 23/12/2026

**Kết luận: không xác lập được C01 hay C11 tốt hơn C00.** Mọi khoảng tin cậy của chênh lệch GAS đều chứa 0, ở cả hai judge. Điều này không chứng minh ba cấu hình tương đương. Kết quả trên 73 câu Dev, chưa có người kiểm chứng.

Cấu hình: G010B Qwen3-8B BF16, prompt grounded-v2, greedy, cửa sổ 8.192, trần evidence 4.096, output 512, thinking tắt, CPU. Chỉ context thay đổi:

- **C00**: E004M dense, 5 đoạn đầu.
- **C01**: cùng tập đoạn, xếp lại bằng reranker R30, 5 đoạn đầu.
- **C11**: tập đoạn TOK512 (512 token, chồng 64) + R30, 5 đoạn đầu.

## GAS

| | Sonnet (chính) [CI95] | Sol (độc lập) [CI95] |
|---|---|---|
| C00 | 0,4555 [0,3710; 0,5411] | 0,4326 [0,3459; 0,5205] |
| C01 | 0,5014 [0,4163; 0,5841] | 0,4540 [0,3684; 0,5404] |
| C11 | 0,4665 [0,3850; 0,5494] | 0,4284 [0,3465; 0,5140] |

| Chênh lệch ghép cặp | Sonnet [CI95] | tăng / giảm / bằng | Sol [CI95] | tăng / giảm / bằng |
|---|---|---|---|---|
| C01 − C00 | +0,0459 [−0,0323; 0,1261] | 15 / 11 / 47 | +0,0213 [−0,0696; 0,1118] | 14 / 14 / 45 |
| C11 − C00 | +0,0110 [−0,0763; 0,0968] | 20 / 14 / 39 | −0,0043 [−0,0928; 0,0834] | 17 / 17 / 39 |
| C11 − C01 | −0,0349 [−0,1091; 0,0404] | 14 / 17 / 42 | −0,0256 [−0,1073; 0,0572] | 12 / 16 / 45 |

Bootstrap ghép cặp 10.000 mẫu, seed 1103, percentile, 73 cặp, không loại cặp nào, không hiệu chỉnh đa so sánh. `scripts/verify_analysis_d.py` tính lại từ file niêm phong, không dùng mã chấm, cho kết quả trùng.

## Thành phần (Sonnet / Sol)

| | C00 | C01 | C11 |
|---|---|---|---|
| Đúng nội dung claim bắt buộc | 0,465 / 0,460 | 0,519 / 0,487 | 0,508 / 0,470 |
| Độ đầy đủ | 0,599 / 0,575 | 0,651 / 0,638 | 0,632 / 0,590 |
| Claim trả lời có nguồn hỗ trợ | 0,747 / 0,725 | 0,801 / 0,780 | 0,734 / 0,730 |
| Citation hỗ trợ đúng | 0,748 / 0,712 | 0,768 / 0,754 | 0,682 / 0,727 |
| GAS câu trả lời được | 0,433 / 0,406 | 0,502 / 0,447 | 0,493 / 0,449 |
| Từ chối đúng ở 10 câu cần từ chối | 6 / 6 | 5 / 5 | 3 / 3 |
| Từ chối nhầm ở 63 câu trả lời được | 11 / 11 | 5 / 6 | 3 / 5 |
| Context đủ (số câu) | 42 / 40 | 48 / 45 | 50 / 48 |

- Hai khoảng tin cậy phụ không chứa 0: citation C11 − C01 theo Sonnet, −0,103 [−0,198; −0,010]. Sol không xác nhận: −0,024 [−0,106; 0,056]. Đây là một trong nhiều phép so sánh phụ, không dùng để kết luận.
- Theo loại câu, mẫu quá nhỏ, chỉ mô tả: C01 cao hơn C00 ở câu trực tiếp; C11 cao nhất ở câu nhiều nguồn; cả ba rất thấp ở câu nguồn mâu thuẫn (0,03–0,16).
- Đánh đổi quan sát được: C01 và C11 bớt từ chối nhầm, nhưng C11 cũng từ chối đúng ít hơn (3/10 so với 6/10).

## Chỉ số xác định và context

| | C00 | C01 | C11 |
|---|---:|---:|---:|
| Câu có tài liệu liên quan trong context | 89,0% | 93,2% | 93,2% |
| Token evidence trung bình / lớn nhất | 1.569 / 2.206 | 1.693 / 2.284 | 2.517 / 3.192 |
| Tỷ lệ dùng trần 4.096 | 38% | 41% | 61% |
| Câu chạm trần | 0 | 0 | 0 |
| Sai định dạng, citation không tồn tại | 0 | 0 | 0 |
| Thời gian sinh 73 câu (s) | 800 | 839 | 1.214 |
| Lặp sinh giống hệt token | 9/10 | 8/10 | 7/10 |

C11 dùng nhiều token evidence hơn C00 khoảng 60%, nên khác biệt của C11 trộn cả cách cắt đoạn lẫn độ dài. Tương quan Spearman giữa độ dài evidence và GAS gần 0 ở mọi arm.

## Độ tin cậy của judge

| | Đồng thuận Sonnet–Sol | κ |
|---|---:|---:|
| Trạng thái claim (4 mức, n=396) | 79,8% | 0,711 |
| Đúng / không đúng (n=396) | 89,4% | 0,759 |
| Từ chối (n=219) | 97,3% | 0,898 |
| Context đủ (n=219) | 91,3% | 0,839 |

- Sonnet cho điểm cao hơn Sol: C00 +0,023 (CI chứa 0), C01 +0,047 và C11 +0,038 (CI không chứa 0). Chênh lệch này không cho biết bên nào đúng hơn.
- Chấm lặp 30 mục, |ΔGAS| trung bình theo C00 / C01 / C11: Sonnet 0,025 / 0,017 / 0; Sol 0,075 / 0 / 0.
- **Điểm cần lưu ý:** C00 dùng lại kết quả chấm từ Stage C. Sol chấm lại 10 câu C00 lần này thấp hơn trung bình 0,075, vượt ngưỡng cảnh báo 0,05 đặt trước. Sonnet là 0,025, dưới ngưỡng. Quyết định không đổi vì quy tắc dựa trên Sonnet, nhưng chênh lệch C01 − C00 và C11 − C00 theo Sol có thể bị lệch do hai đợt chấm khác nhau.

## Giới hạn

- 73 câu đã dùng nhiều lần từ Stage B đến D, có nguy cơ quá khớp.
- Khoảng tin cậy rộng khoảng ±0,08–0,09, nên chênh lệch nhỏ hơn mức đó khó phát hiện.
- Gold chưa được nghiệm thu bởi người. Hai LLM đồng thuận không phải bằng chứng đúng.
- Kết quả chỉ cho một generator, 5 đoạn, một prompt, CPU. Không áp dụng cho Public Beta.
- Reranker của C11 bị cắt đầu vào ở nhiều cặp (59%, ghi nhận từ B-R6).
