# Kịch bản demo và vấn đáp (6–8 phút)

1. Giới thiệu đề 09 và mục tiêu: ước lượng cân nặng từ ảnh cùng số đo cơ thể. Nêu rõ mô hình hiện dùng dữ liệu tổng hợp, chưa có MAE trên người thật.
2. Mở camera localhost hoặc chọn ảnh được phép. Nhập vòng eo và chiều cao đo thật; nếu dùng vật mốc, đánh dấu bốn điểm và giải thích điều kiện cùng mặt phẳng.
3. Phân tích ảnh; giải thích mốc tư thế, đặc trưng ảnh, cân nặng và BMI là kết quả minh họa. Lưu kết quả, mở Lịch sử, tìm mã phân tích.
4. Khởi động lại ứng dụng và xác nhận bản ghi còn lưu. Tải ảnh trắng để minh họa xử lý ảnh thiếu mốc; có thể nhập số đo sai để minh họa kiểm tra dữ liệu.
5. Kết thúc bằng các giới hạn và việc cần làm: thu thập dữ liệu có đồng ý, đánh giá trên số đo thật, kiểm tra webcam vật lý.

## Giải thích phần cốt lõi

Trace `vision.calibrated_height`: nhận 4 cặp pixel, chiều dài vật mốc cm, kích thước ảnh; kiểm tra cấu trúc và giới hạn tọa độ; math.dist tính chiều dài 2 đoạn; từ chối đoạn quá nhỏ; lấy body/ref × reference_cm; kiểm tra miền chiều cao rồi trả float. Ví dụ body 340 px, ref 200 px, ref 100 cm → 170 cm. Sai số đánh dấu và phối cảnh lan sang BMI qua bình phương chiều cao.

Trace `model.predict`: kiểm tra JSON schema/feature/units/sklearn và demo flag; vector [height_cm, waist_cm, shoulder_ratio]; dot product với hệ số + intercept; kiểm tra kết quả hữu hạn, miền kg; trả weight và metadata. Weight thật không xuất hiện ở đầu vào dự đoán.

## Câu hỏi cần nắm

- Tại sao Flask? Python đảm nhiệm ảnh, mô hình, BMI và SQLite; browser chỉ preview/camera/hiển thị.
- Tại sao chia theo participant_id? Cùng người xuất hiện cả train/test có thể làm đánh giá quá lạc quan. Nhóm giữ ảnh cùng người cùng tập, seed 42 tái tạo split.
- MAE là gì? Trung bình trị tuyệt đối |dự đoán − tham chiếu|, đơn vị kg hoặc cm. Hai cấu hình dùng cùng tập test. Kết quả synthetic chỉ chứng minh script chạy.
- Mốc đầu từ Pose? Pose không có đỉnh đầu; đặc trưng dùng nose-to-foot span, chiều cao vật mốc dùng điểm người dùng xác nhận riêng.
- Lưu dữ liệu gì? UUID, thời gian UTC và số đo/kết quả/model; không lưu ảnh.
- Vì sao chưa nộp là mô hình chính xác? Chưa có dữ liệu đo thật đại diện. Phải thu mẫu hợp lệ và chạy lại đánh giá, không suy độ chính xác từ dữ liệu tổng hợp.

Trước buổi thi: thay tên/MSSV; đăng ký phạm vi với giảng viên; chuẩn bị ảnh được phép; mở `docs/slides.html` toàn màn hình hoặc dùng PDF slide dự phòng.
