# Kiểm thử FitTrack AI

## Kiểm tra bản mã nguồn hiện tại

- `scripts/check_flows.py` chạy với SQLite tạm, kiểm tra phân tích ảnh, CSRF, đăng ký và đăng nhập.
  Ca kiểm thử hai tài khoản xác nhận hồ sơ, lịch sử và kế hoạch được tách riêng,
  dữ liệu cá nhân hóa được lấy từ đúng tài khoản và phiên cũ hết hiệu lực sau khi đăng xuất.
- `scripts/browser_checks.py` mở cả năm màn hình, chạy MediaPipe với ảnh kiểm thử, lưu/xóa kết quả, lưu hồ sơ, kiểm tra thông báo thiếu khóa AI, tạo/sửa/xóa cả hai loại kế hoạch mẫu và kiểm tra tràn ngang ở 390 px và 320 px.
- Sao lưu ảnh minh chứng và kết quả cũ trong `evidence/` được giữ lại. Các lượt chạy mới in kết quả ra màn hình và dùng SQLite tạm.

## Bằng chứng của bản ngày 2026-12-01

All automated cases below passed in evidence/test_run.txt. This is engineering evidence, not real weight validation.

| ID | Input | Expected | Actual / status |
|---|---|---|---|
|01|Vendor pose image, height 170, waist 80; analyze/save twice, recreate app|33 landmarks, valid BMI, one saved UUID after restart|Pass; real detector and demo regressor; no true weight label|
|02|Bytes `broken` as JPEG|Readable-image error, no save|400; Pass|
|03|White PNG 400×600|Missing landmarks|400; Pass|
|04|Waist NaN; missing height with no reference|Reject invalid measurements|400 in both requests; Pass|
|05|Reference span 200 px, body 340 px, reference 100 cm; missing/coincident points|170 cm; reject bad calibration|170 cm and ValueError; Pass; geometry only|
|06|70 kg, 175 cm|BMI 22.857142857|Equal within unittest tolerance; Pass|
|07|Missing JSON, incompatible schema, demo disabled|Model not ready / compatibility errors|ValueError; Pass|
|08–10|Optional planning module: missing configuration, simulated responses/errors and plan validation|Clear error handling; save valid plan and reject invalid structure|Passed with simulated provider responses; live service not tested|
|11|Profile avoid field, sample workout and meal|Snapshot preserved, two plans after restart|Pass; samples only|
|12|POST without CSRF token|Reject request|403; Pass|

Browser checks: actual upload and MediaPipe processing, save and retrieve history, sample-plan editing, 390px layout and JavaScript errors: **Pass**. Screenshots and browser_summary.json contain observed evidence. The vendor photograph is deliberately absent from screenshots and ZIP; the result screenshot contains numerical output only.

Not run: physical webcam capture, real permission-denial prompt, frontal subject with true anthropometric measurements, marked-reference height MAE, measured-human weight MAE. To complete: use a consenting adult and measured reference, log true height/weight only in evaluation CSV, then run evaluate.py without --synthetic. Do not claim real-world accuracy until measured and evaluated.

Known limits: single Pose detector cannot establish person count; the model has no real calibration; reference calibration assumes a coplanar object; stored JSON fields require Python-side validation; the application supports one local profile.
