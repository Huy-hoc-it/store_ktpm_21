# Kiểm tra truy vấn danh sách đơn trên MySQL

[Bàn giao B1 và biểu đồ](HANDOFF.md) · [Kịch bản 3 phút](DEFENSE.md) · [Bảng đối chứng của nhóm](../../../docs/phase2/07-results.md) · [Ảnh demo dự phòng](results/demo.svg)

## Kết quả cục bộ ngày 1–7

Đối chứng [A](results/A.csv) tại `c5009257fb3488cf63ded9209795cb85cb839354` với [B1](results/B1.csv) tại `70ece1a0ef46e0deab0e4a0145bf7c0bb546ca61`. Cả hai dùng cùng bộ kiểm tra B1, JDK 21, MySQL 8.4.13, Python 3.12 và dữ liệu cố định. Mỗi ô dưới đây là số câu lệnh trong một request. Hai cột SELECT chỉ đếm dữ liệu đơn, hai cột cuối tính cả tra cứu khách và điều khiển giao dịch.

| Trang | SELECT đơn A | SELECT đơn B1 | Tổng lệnh ADMIN A → B1 | Tổng lệnh CUSTOMER A → B1 |
| --- | ---: | ---: | ---: | ---: |
| 10 đơn | 12 | 2 | 12 → 8 | 13 → 9 |
| 20 đơn | 22 | 2 | 22 → 8 | 23 → 9 |
| 50 đơn | 52 | 2 | 52 → 8 | 53 → 9 |
| 100 đơn | 102 | 2 | 102 → 8 | 103 → 9 |
| Vượt trang, `page=20&size=10` | 2 | 1 | 2 → 7 | 3 → 8 |

[JdbcOrderPageReader](../../../src/main/java/vn/edu/sales/infrastructure/persistence/order/JdbcOrderPageReader.java) đếm trước, sau đó phân trang ID trong truy vấn con và JOIN các dòng hàng. Khi offset đã vượt tổng, chỉ cần đếm. Giao dịch đọc `REPEATABLE_READ` giữ cùng ảnh chụp cho cả hai bước. Trên máy thử, việc quản lý phiên và giao dịch thêm 6 lệnh mỗi lần đọc, nên tổng lệnh cho trang rỗng tăng.

| Ca | Bằng chứng |
| --- | --- |
| Q-01, Q-02 | 8 phản hồi HTTP trên 4 GET có cùng mã và JSON với A. Khách chỉ thấy đơn của mình. Bộ lọc kết hợp mã và trạng thái trả đúng tổng. JVM dùng UTC, kết nối dùng `Asia/Bangkok` như Compose để kiểm tra cả trường thời gian. |
| Q-03 | 25 đơn cùng thời điểm, mỗi đơn 1–5 dòng. Các trang có 10, 10, 5 và 0 đơn, đúng thứ tự đơn và dòng hàng. |
| Q-04 | Kiểm tra trang rỗng, biên phân trang, mã, trạng thái, lỗi 400/401/403/404 và tài khoản bị khóa. |
| Q-05 | Sau khi đổi tên và giá sản phẩm rồi hủy đơn, tên và đơn giá cũ được giữ lại. Mua 3 món đơn giá 10,25 có tổng 30,75. |
| Q-06 | Trong khi admin chuyển 37 đơn từ PENDING sang CONFIRMED qua HTTP, ghi nhận 36 trang trung gian khác nhau. Mỗi GET lọc PENDING trả đúng tập còn lại, tổng và thứ tự khớp. GET cuối trả trang rỗng. |
| Q-07 | Đo 10 request ở mỗi bản theo bảng trên. B1 đạt giới hạn 3 SELECT cho trang có đơn và 2 cho trang rỗng. |

[Kiểm thử API](../../../src/test/java/vn/edu/sales/api/OrderQueryApiTest.java) và [kiểm thử lưu trữ](../../../src/test/java/vn/edu/sales/infrastructure/persistence/CartAndOrderSearchPersistenceTest.java) chạy cùng bộ hồi quy. Surefire đạt 139/139, Failsafe 2/2 và Python 29/29, không có ca bỏ qua. Cả bốn lượt [kiểm tra Docker Compose ở mục 2.2](../../../docs/phase2/05-evaluation.md) đều đạt. Hai checkout đồng thời trả 201 và 409, tạo một đơn, một SALE và dọn giỏ.

## Ngày 8 · Kaggle CPU

**Ca chính đạt mục tiêu.** Khi admin đọc 100 đơn đầu trên 100.000 đơn, trung vị p95 giảm **54,48%** so với A. Thông lượng thành công tăng từ 11,883 lên 24,200 yêu cầu/giây. Cả 6 lượt của ca này đều không có lỗi.

[Notebook](phase-2-order-query-performance-benchmark-cqrs.ipynb) dùng A `c5009257` và B1 `35c8191e` trong cùng [môi trường Kaggle](../results/Q-20261214T190558Z-ee587e/environment.json). Mỗi lượt khởi động JVM và tạo dữ liệu mới với seed `2101`. Sau 30 giây làm nóng, 20 client đọc liên tục trong 60 giây, timeout 6 giây, không thử lại.

[Ma trận ban đầu](../results/Q-20261214T190558Z-ee587e/comparison.csv) có 3 cặp mỗi cấu hình. Bảng ghi trung vị p95 của các yêu cầu thành công, tính bằng ms. Dấu âm ở cột cuối nghĩa là B1 chậm hơn.

| Người đọc | Đơn trong DB | Đơn/trang | A | B1 | Giảm p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Admin | 1.000 | 100 | 988,505 | 331,766 | 66,44% |
| Admin | 10.000 | 100 | 1.102,995 | 571,613 | 48,18% |
| Admin | 100.000 | 100 | 2.135,036 | 971,949 | 54,48% |
| Khách | 100.000 | 20 | 901,815 | 375,229 | 58,39% |
| Khách | 100.000 | 100 | 1.463,115 | 4.071,094 | −178,25% |

Trong 104.713 yêu cầu chính, 104.712 trả đúng dữ liệu. [B1 lượt 2 của khách đọc 100 đơn](../results/Q-20261214T190558Z-ee587e/B1/me100-100000/2/summary.csv) có một timeout. Giữ mẫu này trong nhóm `all`. Hai lượt thử 5 client được lưu riêng trong `pilot`.

### Kiểm chứng ca khách đọc 100 đơn

Cùng phiên Kaggle, [hai cặp bổ sung](../results/Q-20261214T203454Z-81f9d7/comparison.csv) chạy B1–A rồi A–B1. Cả **17.047 yêu cầu** trả đúng JSON. Cả 4 lượt khớp dữ liệu và 13 phản hồi kiểm tra với lần đo gốc. Hai trung vị p95 lần lượt là 1.529,21 ms cho A và 476,44 ms cho B1, giảm **68,84%** trong hai cặp này.

| Lượt | p95 A (ms) | p95 B1 (ms) | RPS A | RPS B1 | Hikari A bận / chờ | Hikari B1 bận / chờ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1.473,144 | 4.071,094 | 17,333 | 7,417 | — | — |
| 2 | 1.414,165 | 4.126,596 | 18,000 | 7,383 | — | — |
| 3 | 1.463,115 | 455,717 | 17,233 | 128,150 | — | — |
| 4 | 1.552,279 | 483,628 | 16,583 | 121,867 | 10 / 9 | 4 / 0 |
| 5 | 1.506,141 | 469,245 | 17,333 | 128,333 | 10 / 9 | 4 / 0 |

Hai cột cuối là trung vị số kết nối bận và số luồng chờ. Dấu — nghĩa là chưa đo. [Bộ đo bổ sung](../results/Q-20261214T203454Z-81f9d7/runner.py) ghi 240 mẫu Hikari qua JMX và CPU của MySQL. Vì đã thêm quan sát, giữ riêng kết quả ba cặp ban đầu và hai cặp bổ sung. `me100-100000` có cả lượt nhanh lẫn lượt chậm, chưa đủ căn cứ kết luận B1 luôn nhanh hơn A.

**Kiểm tra nguyên nhân.** Trong [lượt 4](../results/Q-20261214T203454Z-81f9d7/B1/me100-100000/4/explain.json) và [lượt 5](../results/Q-20261214T203454Z-81f9d7/B1/me100-100000/5/explain.json), MySQL dùng chỉ mục `uk_order_items_order_product` để lấy dòng hàng theo 100 ID đơn. Cả hai lượt có lúc phải chờ kết nối, nhưng trung vị là 0. Bộ đếm trong `sql.csv` dùng để xem chi phí truy vấn. Số yêu cầu và tỷ lệ lỗi lấy từ `requests.csv`.

Ở ô 8 của [notebook](phase-2-order-query-performance-benchmark-cqrs.ipynb), một schema B1 riêng giữ thống kê của `order_items` lúc còn rỗng rồi nạp 300.000 dòng. Sau đó chỉ cập nhật thống kê bằng `ANALYZE TABLE order_items` trên cùng dữ liệu. Mỗi trạng thái có một lần gọi chuẩn bị và 7 GET đơn lẻ.

| Thống kê của bảng dòng hàng | Cách JOIN | Dòng kiểm tra mỗi lệnh lấy trang | Trung vị 7 GET |
| --- | --- | ---: | ---: |
| Còn cũ | Quét 300.000 dòng hàng và dùng hash join | 300.500 | 324,375 ms |
| Đã cập nhật | Tra chỉ mục theo ID đơn | 800 | 30,291 ms |

Dữ liệu và JSON giữ nguyên. Thí nghiệm tái hiện được mức chậm tương tự hai lần gọi đơn lẻ trước lượt 1 và 2 của B1 (341,148 và 296,080 ms). Hai lượt đó thiếu `EXPLAIN` và số liệu Hikari nên chưa thể xác nhận nguyên nhân cụ thể. Không đưa các GET đối chứng vào p95 chịu tải.

### Tái lập phép đo Kaggle

1. Chạy ô 1–6 theo [notebook](phase-2-order-query-performance-benchmark-cqrs.ipynb), kiểm tra `PILOT PASS` trước ô 5. ZIP ô 6 có sẵn thư mục mã lần đo, giải nén vào `performance/phase2/results/`.
2. Giữ nguyên phiên, chạy ô 7 sau khi có đủ 5 cấu hình. ZIP ô 7 chứa trực tiếp các tệp, giải nén vào `performance/phase2/results/<mã ZIP>/`. Mỗi đường dẫn chỉ chứa mã lần đo một lần. Kiểm tra `parent_run` trong [môi trường bổ sung](../results/Q-20261214T203454Z-81f9d7/environment.json).
3. Ô 8 chạy thí nghiệm SQL độc lập sau ô 7. Để chuẩn hóa **một đợt đo mới**, chạy `ANALYZE TABLE orders, order_items` sau khi nạp dữ liệu ở cả A và B1, trước khi làm nóng. Ghi SHA bộ đo mới và giữ số liệu tách khỏi các lượt trên.

## Chạy lại kiểm thử cục bộ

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

## Ngày 9–10 · Tái lập bằng chứng bàn giao

`verify.py` cũng ghi `demo.json` sau khi đổi giá qua API admin và kiểm tra lại đơn cũ. [Dữ liệu demo A](results/demo-A.json) và [B1](results/demo-B1.json) lấy từ các JAR `c5009257` và `e406dd90`. Thời gian từng lần gọi bao gồm xử lý phản hồi ở client. Khi bật general log chỉ dùng chúng để minh họa, không so với p95 Kaggle.

Từ thư mục gốc, dùng Python 3.10 trở lên. Lệnh đầu chỉ đọc các lượt đã lưu, kiểm tra SHA bộ đo, đối soát dữ liệu, tính lại p50/p95/p99 rồi dựng bốn SVG và [phụ lục CSV](results/runs.csv). Lệnh thứ hai dùng JAR B1 đã build ở trên và tự tạo MySQL tạm.

```powershell
$q = "performance/phase2/order-query"
python "$q/figures.py"
python "$q/check_shared_sku.py" $jar "$lab/x01-b1.json"
```

X-01 tạo 200 khách, kho 50 món, dùng 8 luồng đọc lịch sử trong khi đặt đơn. Thời gian chờ HTTP là 20 giây để kiểm tra chức năng. Sau tải, script so lại lịch sử từng khách và đối chiếu ID đơn, dòng hàng, SALE và tồn với DB. Mỗi tệp đầu ra phải dùng tên mới.

Các lệnh sau dành riêng cho JAR đã có B4 và B3. Đặt `$combinedJar` trỏ đến tệp nhóm muốn kiểm tra. [Báo cáo ghép thử](../../../docs/phase2/07-results.md#hồi-quy-ghép-thử-tại-máy) và [bản ghi cục bộ](results/regression.json) nêu các phiên bản đã dùng. B1 chạy độc lập không cần các lệnh này.

```powershell
python "$q/verify.py" $combinedJar "$lab/combined" --compare "$lab/A"
python "$q/check_inventory_page.py" $combinedJar
python "$q/check_shared_sku.py" $combinedJar "$lab/x01-off.json"
python "$q/check_shared_sku.py" $combinedJar "$lab/x01-tb.json" --limits
```
