# Kiểm tra truy vấn danh sách đơn trên MySQL

## Kết quả cục bộ ngày 1–7

Đối chứng [A](results/A.csv) tại `c5009257fb3488cf63ded9209795cb85cb839354` với [B1](results/B1.csv) tại `70ece1a0ef46e0deab0e4a0145bf7c0bb546ca61`. Cả hai dùng cùng bộ kiểm tra B1, JDK 21, MySQL 8.4.13, Python 3.12 và dữ liệu cố định. Mỗi ô dưới đây là số câu lệnh trong một request. Hai cột SELECT chỉ đếm dữ liệu đơn, hai cột cuối tính cả tra cứu khách và điều khiển giao dịch.

| Trang | SELECT đơn A | SELECT đơn B1 | Tổng lệnh ADMIN A → B1 | Tổng lệnh CUSTOMER A → B1 |
| --- | ---: | ---: | ---: | ---: |
| 10 đơn | 12 | 2 | 12 → 8 | 13 → 9 |
| 20 đơn | 22 | 2 | 22 → 8 | 23 → 9 |
| 50 đơn | 52 | 2 | 52 → 8 | 53 → 9 |
| 100 đơn | 102 | 2 | 102 → 8 | 103 → 9 |
| Vượt trang, `page=20&size=10` | 2 | 1 | 2 → 7 | 3 → 8 |

[JdbcOrderPageReader](../../../src/main/java/vn/edu/sales/infrastructure/persistence/order/JdbcOrderPageReader.java) đếm trước, sau đó phân trang ID trong truy vấn con và JOIN các dòng hàng. Khi offset đã vượt tổng, chỉ cần đếm. Giao dịch đọc `REPEATABLE_READ` giữ cùng ảnh chụp cho cả hai bước. Trên máy thử, việc quản lý phiên và giao dịch thêm 6 lệnh mỗi lần đọc, nên tổng lệnh cho trang rỗng tăng. Chưa đo p95 trên Kaggle.

| Ca | Bằng chứng |
| --- | --- |
| Q-01, Q-02 | 8 phản hồi HTTP trên 4 GET có cùng mã và JSON với A. Khách chỉ thấy đơn của mình. Bộ lọc kết hợp mã và trạng thái trả đúng tổng. JVM dùng UTC, kết nối dùng `Asia/Bangkok` như Compose để kiểm tra cả trường thời gian. |
| Q-03 | 25 đơn cùng thời điểm, mỗi đơn 1–5 dòng. Các trang có 10, 10, 5 và 0 đơn, đúng thứ tự đơn và dòng hàng. |
| Q-04 | Kiểm tra trang rỗng, biên phân trang, mã, trạng thái, lỗi 400/401/403/404 và tài khoản bị khóa. |
| Q-05 | Sau khi đổi tên và giá sản phẩm rồi hủy đơn, tên và đơn giá cũ được giữ lại. Mua 3 món đơn giá 10,25 có tổng 30,75. |
| Q-06 | Trong khi admin chuyển 37 đơn từ PENDING sang CONFIRMED qua HTTP, ghi nhận 36 trang trung gian khác nhau. Mỗi GET lọc PENDING trả đúng tập còn lại, tổng và thứ tự khớp. GET cuối trả trang rỗng. |
| Q-07 | Đo 10 request ở mỗi bản theo bảng trên. B1 đạt giới hạn 3 SELECT cho trang có đơn và 2 cho trang rỗng. |

[Kiểm thử API](../../../src/test/java/vn/edu/sales/api/OrderQueryApiTest.java) và [kiểm thử lưu trữ](../../../src/test/java/vn/edu/sales/infrastructure/persistence/CartAndOrderSearchPersistenceTest.java) chạy cùng bộ hồi quy. Surefire đạt 139/139, Failsafe 2/2 và Python 29/29, không có ca bỏ qua. Cả bốn lượt [kiểm tra Docker Compose ở mục 2.2](../../../docs/phase2/05-evaluation.md) đều đạt. Hai checkout đồng thời trả 201 và 409, tạo một đơn, một SALE và dọn giỏ.

## Chạy lại

Từ thư mục gốc của B1, dùng JDK 21, Python 3.10+ và Docker. Mỗi lần chạy tạo một MySQL 8.4 riêng trên cổng ngẫu nhiên của localhost, khởi động JAR với Flyway và dừng cả hai khi kết thúc. Dữ liệu gồm 1 admin, 2 khách, 150 đơn và 450 dòng hàng. Q-06 chỉ đổi trạng thái sau khi so JSON và đếm SQL. Không dùng bộ dữ liệu này để đối soát kho hay đo p95.

```powershell
$lab = Join-Path $env:TEMP ("order-query-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path "$lab/src" | Out-Null
git archive --format=tar --output="$lab/A.tar" c5009257fb3488cf63ded9209795cb85cb839354
tar -xf "$lab/A.tar" -C "$lab/src"
& "$lab/src/mvnw.cmd" -f "$lab/src/pom.xml" -B --no-transfer-progress -DskipTests package
.\mvnw.cmd -B --no-transfer-progress clean verify
python -m unittest discover -s scripts -p "test_*.py"
python -m unittest performance.test_report
$jar = "target/single-store-service-0.0.1-SNAPSHOT.jar"
$check = "performance/phase2/order-query/verify.py"
python $check "$lab/src/$jar" "$lab/A"
python $check $jar "$lab/B1" --compare "$lab/A"
```

Mỗi thư mục đầu ra phải mới. `responses.json` lưu mã HTTP và JSON của cả bốn GET trên dữ liệu cố định. Giữ file này ở máy kiểm thử. Hai file thu được trên Windows có cùng SHA-256 `1528002e343ea0cfb1faee7a639ff076ff8977ced3429d4a7f85c1013f0233bf`. Chế độ `--compare` yêu cầu các phản hồi khớp bản A và áp giới hạn Q-07.

`sql.csv` đếm từng lệnh MySQL thực thi từ tài khoản ứng dụng trong một GET, sau khi đăng nhập và tạo dữ liệu. Từng lượt bật general log riêng và tắt ngay sau khi nhận phản hồi. Đếm `Query` và `Execute` để bao quát JDBC và JPA, bỏ qua bước chuẩn bị câu lệnh. JWT được xác minh trong ứng dụng.

- `orders` và `users` lần lượt đếm SELECT dữ liệu đơn và SELECT tài khoản.
- `control` đếm lệnh điều khiển phiên và giao dịch, gồm cả đọc biến `@@session`. `other` đếm lệnh chưa phân loại và yêu cầu rà lại bộ đếm nếu khác 0. `total` cộng cả bốn nhóm.
