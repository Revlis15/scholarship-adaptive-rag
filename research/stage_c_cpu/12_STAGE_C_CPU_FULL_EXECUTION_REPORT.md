# Báo cáo sinh Stage C trên CPU ngày 21/12/2026

STAGE_C_CPU_FULL_GENERATION_COMPLETED_PENDING_EVALUATION_APPROVAL

Đủ 332 lượt chính theo phạm vi A–D và 83 lượt thăm dò E. Xem 13–15 và STAGE_C_GENERATION_SUMMARY.json. Chưa chấm bằng judge, chưa chọn model. Không chạy thêm EQ-5 vì không bảo đảm trần riêng 0,10 USD kể cả staging. Pilot E vẫn FAIL và 8/9 khớp. Không chạy lại vì chất lượng hay sai khác greedy.

## Nguồn và thay đổi

Worktree ScholarLens-StageA-Remediation, local/stage-a-remediation-20261211, nền 4882bfff1411d8e8a4954d7232de8e80a41584a4, checkpoint ff37d6ca718f2d23893093235c389cd66439c2fc. Dữ liệu RP1 ở ngoài Git. Thư mục research/stage_c_cpu lưu mã V3 và metadata. Khi tái lập đặt mã trong execution_cpu/full, giữ scripts và vm gốc ở cấp trên. Dùng Python -B full/build.py từ execution_cpu với phiên bản lưu trữ riêng khi chạy mới. Không ghi đè namespace cũ. SHA package đã chạy eb5a55539401c97a0bbd6c88227a6034999de339134b8fcbd3171eb0ff1791e0, generation 1797835772425971. SHA startup 6e582e1c11b44c840eeb84fd50a77b96b8840d8ba360f2c5a2c849d9556dbe04. Giữ nguyên cấu hình suy luận V2.2 và thay đầu vào, đích, số lượt, fingerprint, kiểm tra khi khôi phục. V3 dùng bundle riêng để chuyển checkpoint sau khi mất VM vì SA chỉ tạo được object kết quả. Không có retry hay gián đoạn trong run. Đã thử bằng fixture và so sánh 415 bản trong archive với object rời. Chưa mô phỏng mất VM thật.

Đã sửa phần đuôi dư của tài liệu trước khi khóa hash tại 11. Đã kiểm tra lại mọi manifest trong full/verification.md sau khi chạy, cùng các chênh lệch lịch sử đã nêu. Không thay đổi file cũ. Bảng model tại §1 báo cáo pilot ghi sai C/D, dùng pin và trọng số đã kiểm tra. 29 test đạt, thêm hai fixture dequant và kiểm tra cú pháp bash. Không sửa test, không cài gói. Không đổi P00/C00, dữ liệu, prompt, judge hay dịch vụ sản phẩm.

## Số đo trên Xeon Platinum 8481C, torch 2.14.0+cpu và vLLM 0.34.0

|Arm|Stage s|Load s|Main s|Lặp s|Output main|Token/s main|RAM host đỉnh GiB|
|---|---:|---:|---:|---:|---:|---:|---:|
|A|100|141,5|458,96|88,18|6322|13,77|21,28|
|B|122|156,4|799,92|140,77|6681|8,35|30,41|
|C|72|176,1|1270,74|200,48|6555|5,16|23,59|
|D|131|283,6|2635,09|412,57|5767|2,19|30,83|
|E thăm dò|104|139,4|671,97|113,61|9053|13,47|27,79|

Tạo VM đến start 5,87 s. Startup guest sau khoảng 15 s từ tạo. Image 76 s. Thời gian khởi động container trong full/raw/vm/orchestrator.COMPLETE.1797835831.log. Stage gồm container và kiểm tra tệp. Mỗi model một tiến trình độc lập, giải phóng bộ nhớ trước arm kế tiếp. Main bắt đầu với engine mới, enqueue 73, lặp 10 với prefix caching bật trên cùng engine. Đây là thời gian batch gồm ghi checkpoint, không suy ra độ trễ đơn lẻ. Thời điểm request trong từng object. mem.1797835831.tsv có 1683 mẫu host và 364 tiêu đề RSS. Hai bộ ghi chung tệp làm lịch sử RSS đầu phiên không đầy đủ. Không suy ra đỉnh RSS từng arm. Đỉnh host từ sampler riêng mỗi giây trong receipt.

Probe và log xác nhận A/B BF16, C/D FP8 weight-only W8A16 CPUFp8BlockScaledMMKernel, E CPUExpertsMxfp4 W4A16 cho expert. BF16 activation, KV hiệu dụng theo cấu hình runtime auto và dtype, chưa đo byte bộ đệm độc lập. Accumulation UNVERIFIED. Không ngoại suy GPU. Xem 10 về nhiễu checkpoint và kích thước.

## Lưu trữ và chi phí

gs://scholarlens-dev-research-sl26/research-runs/GCP_RESEARCH_RP1/STAGEC-FULL-CPU-V3-20261221/ tương ứng full/raw/. Dùng full/remote_generations.json và full/SHA256SUMS_RAW.txt cho 454 object đã kiểm tra độc lập. Chạy full/qa.py G010A G010B G010C G010D G010E trên bản sao để dựng lại J000. Chỉ giữ gói judge và bảng ánh xạ ở máy nghiên cứu. Không đưa vào Git. Thời gian chạy 8466,868 s, thấp hơn dự phòng vì số token output thực tế thấp hơn giả định. Xem STAGE_C_FULL_COST_LEDGER.json. Chưa có hóa đơn đối soát.
