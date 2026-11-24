# Kiểm tra truy vấn danh sách đơn trên MySQL

Chạy ở thư mục gốc với JDK 21, Python 3.10+ và Docker. Mỗi lần chạy tạo một MySQL 8.4 riêng trên cổng ngẫu nhiên của localhost, khởi động JAR với Flyway và dừng cả hai khi kết thúc. Dữ liệu chỉ dùng để đọc, gồm 1 admin, 2 khách, 150 đơn và 450 dòng hàng. Không dùng bộ dữ liệu này để đối soát kho hay đo p95.

```powershell
$lab = Join-Path $env:TEMP ("order-query-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path "$lab/src" | Out-Null
git archive --format=tar --output="$lab/A.tar" c5009257fb3488cf63ded9209795cb85cb839354
tar -xf "$lab/A.tar" -C "$lab/src"
& "$lab/src/mvnw.cmd" -f "$lab/src/pom.xml" -B --no-transfer-progress -DskipTests package
.\mvnw.cmd -B --no-transfer-progress clean verify
$jar = "target/single-store-service-0.0.1-SNAPSHOT.jar"
$check = "performance/phase2/order-query/verify.py"
python $check "$lab/src/$jar" "$lab/A"
python $check $jar "$lab/B1" --compare "$lab/A"
```

Mỗi thư mục đầu ra phải mới. `responses.json` lưu mã HTTP và JSON của cả bốn GET trên dữ liệu cố định. Giữ file này ở máy kiểm thử. Chế độ `--compare` yêu cầu các phản hồi khớp bản A và áp giới hạn Q-07.

`sql.csv` đếm từng lệnh MySQL thực thi từ tài khoản ứng dụng trong một GET, sau khi đăng nhập và tạo dữ liệu. Từng lượt bật general log riêng và tắt ngay sau khi nhận phản hồi. Đếm `Query` và `Execute` để bao quát JDBC và JPA, bỏ qua bước chuẩn bị câu lệnh. JWT được xác minh trong ứng dụng.

- `orders` và `users` lần lượt đếm SELECT dữ liệu đơn và SELECT tài khoản.
- `control` đếm lệnh điều khiển phiên và giao dịch. `other` đếm lệnh còn lại. `total` cộng cả bốn nhóm.
- [Số đo A](results/A.csv) trên MySQL 8.4.13 cục bộ ghi nhận 12, 22, 52, 102 SELECT dữ liệu cho trang 10, 20, 50, 100 đơn. Trang vượt phạm vi dùng 2 SELECT. GET của khách thêm một SELECT tài khoản.
