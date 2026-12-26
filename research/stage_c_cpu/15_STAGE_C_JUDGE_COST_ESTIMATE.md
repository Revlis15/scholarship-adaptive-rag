# Ước lượng trước khi gọi judge

|Judge và phạm vi|Mục|Phiên|Token vào|Token ra|
|---|---:|---:|---:|---:|
|Claude Dev gồm lặp|395|17|731445|65443|
|Codex Dev gồm lặp|395|395|1278411|65443|
|Codex calibration và probe|140|140|249818|23195|

Mỗi judge chấm 292 + 24 lặp chính và 73 + 6 lặp thăm dò. Dùng full/prepare.py với tokenizer.json G010A đã kiểm SHA qua stdin làm proxy cục bộ. Đếm JSONL thực tế cộng prompt V2.1 và schema V2 một lần mỗi phiên. Output giả định trung bình 140 judgment synthetic Claude V2.1. Chưa tính reasoning, tool, cache, wrapper, khác biệt tokenizer và độ dài câu trả lời. Không coi đây là số đo token nhà cung cấp.

Theo 06, chi phí inference GCP tăng thêm cho mỗi judge là 0 USD. Chi phí nhà cung cấp phụ thuộc gói owner, chưa xác minh đơn giá. Nếu tính theo triệu token, Claude khoảng 0,731445 × giá vào + 0,065443 × giá ra. Codex kể cả calibration khoảng 1,528229 × giá vào + 0,088638 × giá ra theo đơn giá riêng. Không quy đổi thành chi phí API khi chưa có đơn giá. Chi thực tế cho gọi judge trong phiên này 0 USD.
