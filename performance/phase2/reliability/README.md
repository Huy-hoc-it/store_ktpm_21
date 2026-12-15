# Thử nghiệm R · MySQL dừng và phục hồi

## Kaggle CPU

Nhập [Kaggle-B2.ipynb](Kaggle-B2.ipynb) vào phiên mới, chọn Accelerator **None**, bật Internet và chạy **Save & Run All**. Notebook dùng gói `mysql-server-core-8.0` trên Ubuntu để runner tự quản lý MySQL tạm. Gói `mysql-server` đầy đủ có thể lỗi ngay khi cài vì chờ dừng dịch vụ hệ thống trong container. Hãy giữ nguyên SHA trong notebook khi tái lập ba cặp.

Lượt thử ngắn và kiểm thử phải qua trước khi đo chính thức. Sau khi chạy xong, tải tệp `kaggle-r-*.zip` trong Output. Kiểm tra `environment.json` (CPU và giới hạn tài nguyên nếu có), `paired.json` và sáu thư mục kết quả. Dùng `python performance/phase2/reliability/report.py <thư-mục-kết-quả>` từ nhánh báo cáo để tạo CSV và đồ thị. Giữ riêng từng môi trường khi so sánh.

## Chạy trên máy cá nhân

Từ thư mục gốc của B2, chuẩn bị JDK 21 đầy đủ (có `jdk.attach`), MySQL Server 8 với `mysqld` trong PATH, Python 3.10+ và Git. Dùng hai checkout độc lập. Trên Linux thay `.\mvnw.cmd` bằng `bash mvnw`. Chọn đúng commit bộ đo ghi trong báo cáo trước khi build.

```powershell
git clone https://github.com/Huy-hoc-it/store_ktpm_21.git ../baseline
git -C ../baseline checkout --detach c5009257fb3488cf63ded9209795cb85cb839354
Push-Location ../baseline
.\mvnw.cmd -B --no-transfer-progress clean verify
Pop-Location
.\mvnw.cmd -B --no-transfer-progress clean verify
$r = 'performance/phase2/reliability'
python -m pip install -r "$r/requirements.txt"
python -m unittest discover -s $r
python "$r/outage.py" --jar target/single-store-service-0.0.1-SNAPSHOT.jar --circuit
python "$r/benchmark.py" --baseline ../baseline --pilot --repeat 1 --output ../pilot-r
python "$r/benchmark.py" --baseline ../baseline --repeat 3 --output ../results-r
```

- Runner dùng thư mục và cổng loopback mới cho từng lượt, tự sinh bí mật và khởi tạo MySQL với `--no-defaults`. Lệnh SHUTDOWN kiểm tra tiến trình, đường dẫn dữ liệu, cổng và schema. Khởi động lại đúng DB đó trong cùng JVM, kể cả khi lịch đo bị ngắt. Các tệp chứa bí mật và log JVM ở thư mục tạm. Giữ thư mục kết quả riêng, mỗi tên chỉ dùng một lần.
- Xác nhận sáu bảng, Flyway V1/V2 và dữ liệu demo. Seed 2101 là nhãn cố định cho fixture V2. Thử 5 client, làm nóng 30 giây trên MS-001, đo KB-001. Pilot dùng 2 giây làm nóng, dừng ở giây 3, chạy lại ở giây 10 và kết thúc ở giây 30. Lượt chính dùng các mốc 30, 60, 120 giây. Thứ tự luân phiên A–B2, B2–A, A–B2. Luôn dùng runner B2 cho cả hai.
- Mỗi giây gửi 10 GET chi tiết, tối đa 32 đang chờ. HTTP timeout 6 giây, mỗi request một kết nối, không retry. Lịch riêng cho live và ready (1 Hz, tối đa một request mỗi loại). A chỉ có live. MySQL được kiểm tra bằng kết nối riêng mỗi 200 ms, timeout kết nối 150 ms. Mốc mất và phục hồi lấy tại lúc nhận kết quả probe trực tiếp. Xem các lịch bỏ lỡ ở `metadata.json`.
- Cả hai JAR dùng Hikari 10 kết nối, chờ lấy 800 ms, validation 500 ms, JDBC connect 800 ms. Đây là cấu hình đo, tách khỏi cấu hình chạy bình thường. Lấy mẫu Hikari qua JMX local mỗi 200 ms, lấy cực đại theo giây. CPU tính cho tiến trình Java, 100% tương ứng một core. JMX chỉ bật cho bài đo.
- Trong tải chỉ có GET chi tiết gọi `findById`. Đếm dòng bắt đầu giao dịch `SimpleJpaRepository.findById` trong log JpaTransactionManager trước khi lấy kết nối, kể cả lần lấy thất bại. Đây là phép đo lượt vào adapter, khác số câu SQL MySQL nhận. Đối chiếu tổng với số GET trừ số bị ngắt và với bộ đếm trước lời gọi của B2. `events.csv` chỉ lưu thời điểm và tên sự kiện. Lượt đã được nhận có thể hoàn tất sau khi mạch mở.
- `recovery.json` lưu thời điểm theo ms từ đầu tải. GET ổn định tính tại phản hồi thứ ba liên tiếp đúng toàn bộ JSON của SKU, chỉ xét request bắt đầu sau khi DB đã lên. Mốc trống nghĩa là chưa quan sát được hoặc không áp dụng. `summary.csv` tính percentile theo hạng làm tròn lên, tách từng kết quả. `audit.json` kiểm tra một giao dịch mua sau tải, tổng tiền, đơn, dòng hàng, SALE, không có hoàn và tồn của hai SKU. Nếu kiểm tra sai, giữ lại tệp và dừng.
