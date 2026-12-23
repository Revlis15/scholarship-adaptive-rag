"""Derives the Luna judge harness from the frozen Sol harness. Only the model id, paths and pinned hashes change. Sol files are read, never written."""
import datetime, hashlib
from pathlib import Path
H = Path(__file__).resolve().parent; ROOT = H.parents[1]/"stage_c/evaluation"; S = ROOT/"sol"; sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
def derive(name, *edits):
    t = (S/name).read_bytes().replace(b"gpt-6.2-sol", b"gpt-6-luna")
    for a, b in edits: assert t.count(a.encode()) >= 1, (name, a); t = t.replace(a.encode(), b.encode())
    (H/name).open("xb").write(t)
EV = 'Path(__file__).resolve().parents[2]/"stage_c/evaluation"'
derive("isolated_item.py"); derive("judge.toml"); derive("check.py"); derive("bridge.cmd")
derive("calibrate.py", ("str(Path(__file__).resolve().parents[1])", f"str({EV})"))
derive("linux.py", (sha(S/"isolated_item.py"), sha(H/"isolated_item.py")))
(H/"LUNA_AMENDMENT.md").open("x", encoding="utf8").write(f"""# Đổi judge độc lập: Sol sang Luna · khóa trước mọi lượt chấm Luna · {datetime.datetime.now(datetime.timezone.utc).isoformat()}

Owner yêu cầu ngày 23/12/2026. Mục đích: giảm quota ChatGPT.

- Model `gpt-6-luna`, reasoning `medium`, Codex CLI 0.179.0, đăng nhập ChatGPT Team. Nhà cung cấp không cho xác minh snapshot (UNVERIFIED).
- Danh mục có hai Luna. Chọn `gpt-6-luna` vì là bản hiện hành; `gpt-5.6-luna` được ghi là legacy. Không thử model kia nếu bản này không đạt.
- judge.toml {sha(H/'judge.toml')}; isolated_item.py {sha(H/'isolated_item.py')}.
- Bộ hiệu chuẩn Stage C dùng nguyên: 40+40+40+20, gói {sha(ROOT/'packages/codex_calibration.zip')}, prompt V2.1, schema V2, cùng scorer.
- Điều kiện đạt: schema hợp lệ và đủ câu; mỗi vòng nhận đúng ≥ 34/40; không bỏ sót lỗi nghiêm trọng; ổn định ≥ 0,90. Lượt đảo thứ tự chỉ báo cáo, không có ngưỡng, như Astra và Sol.
- Một lần hiệu chuẩn. Không sửa prompt, không chạy lại vì kết quả. Không đạt thì giữ Sol.

**Tình trạng F1 lúc đổi:** 73 + 10 câu đã sinh; Sonnet đã chấm và khóa 166 câu (321eed46…); Sol đã chấm 30/166 câu rồi dừng. Chưa ai mở nhãn nhánh hay tính điểm nào của F1. 30 câu Sol được giữ, không dùng và không trộn với Luna.
""")
derive("bridge.py", ("ROOT=HERE.parent\n", 'ROOT=HERE.parents[1]/"stage_c/evaluation"\n'), ('DEST=ROOT/"inbox/cal_sol"', 'DEST=HERE/"inbox/cal_luna"'), ('"sol/linux.py"', '"../../stage_f/judge_luna/linux.py"'), ("CODEX_SOL_MODEL_CHANGE_AMENDMENT.md", "LUNA_AMENDMENT.md"),
       (sha(S/"isolated_item.py"), sha(H/"isolated_item.py")), (sha(S/"calibrate.py"), sha(H/"calibrate.py")))
derive("run_verified.py", ('"sol/calibrate.py"', 'str(b.HERE/"calibrate.py")'), ('args=["packages/codex_calibration.zip","inbox/cal_sol"]', 'args=["packages/codex_calibration.zip",str(b.DEST)]'))
derive("test_bridge.py"); derive("postcheck.py", ("STAGE_C_SOL_CALIBRATION_PASSED", "LUNA_CALIBRATION_PASSED"))
print({p.name: sha(p)[:12] for p in sorted(H.glob("*.*"))})
