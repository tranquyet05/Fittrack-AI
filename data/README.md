# Quy trình thu dữ liệu

Chỉ dùng người trưởng thành đồng ý tham gia và ảnh có quyền sử dụng. Dùng mã P001, không dùng tên thật. Mỗi ảnh cùng người giữ nguyên participant_id. Không đưa ảnh riêng tư vào ZIP.

CSV mẫu để trống có chủ đích. image_path tương đối với thư mục CSV. height_cm: chiều cao đo đứng thẳng không giày bằng thước; waist_cm: đo ngang eo, thở bình thường, không siết; weight_kg: cân tham chiếu đã kiểm tra, cùng buổi chụp. Lặp phép đo và ghi quy trình, thiết bị, ngày đo, quyền sử dụng trong biên bản riêng. Không nhập cân nặng vào ứng dụng dự đoán.

Chụp một người chính diện toàn thân, giữ máy thẳng, thấy đầu và bàn chân, đủ sáng, không che mốc; không dùng ảnh nhiều người. Vật mốc thẳng đứng phải cùng mặt phẳng, có chiều dài thật reference_cm. reference_points_json là chuỗi JSON CSV được quote đúng, chứa 4 tọa độ pixel: vật mốc trên/dưới, đỉnh đầu, chạm sàn. Tọa độ dùng ảnh đã xoay EXIF và thu nhỏ cạnh dài tối đa 1600 như ứng dụng; image_width/image_height cùng hệ tọa độ đó.

Không thêm vòng hông vì dữ liệu hiện chưa có trường nhất quán. synthetic.csv sinh bằng make_demo.py, toàn bộ là dữ liệu tổng hợp; shoulder_ratio tổng hợp không được xem là đặc trưng trích từ ảnh người thật. Luồng thật bắt buộc trích lại đặc trưng bằng MediaPipe, không tin đặc trưng nhập trong CSV.

Split 75/25 theo participant_id, seed 42. Hai hồi quy dùng cùng test set. Cần thu đủ mẫu đa dạng trước khi kết luận; ngưỡng tối thiểu 5 ID chỉ phục vụ chạy script, không bảo đảm giá trị khoa học. Báo cáo số người, số ảnh, nguồn dữ liệu, MAE kg, dự đoán từng mẫu, MAE cm và luồng dùng chiều cao ảnh khi có nhãn. Chưa có MAE thực nghiệm thật.
