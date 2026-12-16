# Quy trình kiểm thử và đánh giá trên Kaggle CPU

[Đặc tả chung](../../PHA2_SPEC.md) · [Người 1](01-order-query.md) · [Người 2](02-reliability.md) · [Người 3](03-load-management.md) · [Người 4](04-inventory.md) · [Trình bày](06-defense.md)

> **Phạm vi thực hiện, cập nhật ngày 16/12/2026.** [Báo cáo](07-results.md) dùng bốn cặp đối chứng A/B1–B4 trên Kaggle CPU. Do giới hạn thời gian, nhóm dừng ở [kiểm thử chức năng và chạy thử C](08-integration-checklist.md). Các mục A/C về hiệu năng, tải hỗn hợp và mốc đọc bổ sung cho C bên dưới là kế hoạch ban đầu chưa thực hiện đầy đủ. Kết quả từng nhánh chưa cho biết hiệu năng chung sau tích hợp.

## 1. Mục đích và các bản so sánh

| Cặp thử | Yếu tố thay đổi | Kết quả chính | Bằng chứng đối chiếu |
| --- | --- | --- | --- |
| A ↔ B1 | Cách đọc đơn | SELECT/trang, p95 trang 100 đơn | JSON đầy đủ, phạm vi người dùng, tổng và thứ tự |
| A ↔ B2 | Mạch bảo vệ GET danh mục và readiness | Lượt vào adapter khi DB lỗi, thời gian phát hiện và phục hồi | Mốc DB thực, chuỗi trạng thái mạch và GET thành công |
| A ↔ B3 | Hạn tốc và số suất | Số đơn commit/giây, timeout, GET thành công | Tách L0, T, B, TB và từng mã từ chối |
| A ↔ B4 | Cách đọc phiếu và lịch sử | Dòng trả về, p95 điều chỉnh, bộ nhớ | Phiếu đúng mã, tồn đúng, rollback và phân trang |
| A ↔ C | Ghép bốn cải tiến | Ca chính của từng người, tải hỗn hợp và hồi quy | Kiểm tra sự tương tác giữa các thay đổi |

Đóng băng SHA ứng dụng, SHA bộ phát tải, kịch bản, ngưỡng và seed trước lượt chính. Chạy A và bản đối chiếu với **cùng chương trình phát tải**. Bộ phát tải nên nằm ở thư mục riêng, nhận URL và thông số qua biến môi trường để đo cả commit A chưa có script Pha 2. Theo dõi một biến tại một thời điểm. B2 và B3 có nhiều cơ chế nên có thêm cấu hình tắt/bật trong thí nghiệm thành phần.

## 2. Kiểm tra chức năng trước khi đo

### 2.1. Kiểm tra tự động hiện có

Từ thư mục gốc, dùng JDK 21, Maven Wrapper và Python. Trên Linux thay lệnh đầu bằng `bash mvnw -B --no-transfer-progress clean verify`.

```powershell
.\mvnw.cmd -B --no-transfer-progress clean verify
python -m unittest discover -s scripts -p "test_*.py"
python -m unittest performance.test_report
```

Ghi riêng tổng của Surefire và Failsafe, số lỗi, thất bại, bỏ qua và SHA. Test [ArchUnit](../../src/test/java/vn/edu/sales/ArchitectureTest.java) chứng minh ràng buộc phụ thuộc. [CartCheckoutTransactionTest](../../src/test/java/vn/edu/sales/api/CartCheckoutTransactionTest.java) kiểm tra hoàn tác và cạnh tranh giỏ trên H2. Xác minh thêm MySQL do hành vi khóa, JDBC và kế hoạch truy vấn phụ thuộc DB.

### 2.2. MySQL thử nghiệm riêng

Làm theo [README triển khai](../../README.md) và [workflow CI](../../.github/workflows/ci.yml) để tạo bí mật tạm, dùng đúng project Compose **mới** với volume dữ liệu riêng và cổng chưa dùng. Các lệnh sau tạo dữ liệu thật trong DB test. Không trỏ đến DB của nhóm đang làm việc. Giữ biến project trong cùng terminal để script Python truy cập đúng container.

```powershell
$env:COMPOSE_PROJECT_NAME = "store-p2-" + [guid]::NewGuid().ToString("N").Substring(0,10)
$env:MYSQL_HOST_PORT = "13309"
$env:API_HOST_PORT = "18091"
$base = "http://127.0.0.1:$env:API_HOST_PORT"
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 240
docker compose ps
python scripts/verify_mysql.py --base-url $base
python scripts/verify_mysql.py --base-url $base --exercise-orders
python scripts/verify_mysql.py --base-url $base --exercise-cart
python scripts/verify_mysql.py --base-url $base --exercise-cart-concurrently
```

Điều kiện trước khi chạy là đã điền đủ biến theo README. Dừng ngay nếu một lệnh thất bại và lưu log đã loại thông tin nhạy cảm. Script xác minh sáu bảng, phiên bản Flyway, OpenAPI và luồng đơn/giỏ. Với hai checkout trên cùng giỏ, mong đợi 201 và 409, một đơn, một lần trừ, một SALE và giỏ rỗng. Khi chạy hồi quy B3, đặt hạn mức đủ rộng để ca này đi đến bước nghiệp vụ. L-03 và L-04 riêng kiểm tra trường hợp cố ý hết suất.

### 2.3. Cổng xác nhận trước khi ra số liệu

- Gọi được API bằng đúng tài khoản CUSTOMER và ADMIN. Kiểm tra GET công khai, yêu cầu thiếu token, sai quyền, payload lỗi và tình huống hết hàng. Xác minh `/v3/api-docs` phù hợp với code.
- Chạy đủ ca có mã Q, R, L, I trong đặc tả tương ứng. Ca không tồn tại ở A ghi rõ hành vi đối chiếu hoặc N/A. Một tính năng mới chưa có ở A không được chấm là Pha 1 hỏng.
- Tách ca giữ khóa hoặc dừng DB khỏi các bài hiệu năng bình thường. Những ca gây lỗi phải có bước phục hồi trong khối dọn dẹp dù assertion thất bại. Trước khi dừng DB, đối chiếu project, cổng và schema thử, đóng các luồng phát tải khác.
- Kiểm tra lại mã nguồn sạch, danh tính SHA và trạng thái DB sau mỗi thí nghiệm. Chỉ dọn volume do chính lượt thử tạo sau khi lưu kết quả. Không ghi file .env, token, dữ liệu cá nhân hoặc log gốc có bí mật lên Git.

## 3. Chuẩn hóa Kaggle

1. Tạo notebook CPU, Accelerator None, Internet bật để clone và cài môi trường. Ghi CPU model, số luồng, giới hạn RAM, JDK 21, Maven, phiên bản MySQL 8, Python, Locust, thư viện client, tham số JVM, pool, HTTP timeout và tên cấu hình. Cố định một JVM và một MySQL. Chạy localhost, API, DB và bộ phát tải trên cùng máy.
2. Dùng [notebook Pha 1](../../performance/kaggle_load_test.ipynb) làm mẫu. Đổi URL clone sang `https://github.com/Huy-hoc-it/store_ktpm_21.git` trong notebook Pha 2, kiểm tra SHA đủ 40 ký tự của từng bản. Không dựa vào HEAD thay đổi. Ghi riêng SHA script đo. Xác nhận Git có các commit nhánh trước khi chạy.
3. [Runner Pha 1](../../performance/kaggle_run.py) dành cho schema mới, kiểm tra V1/V2 và sáu bảng. Chuẩn bị runner riêng cho Pha 2 dùng một schema trống theo từng lượt, user có quyền trong schema đó và URL trỏ đúng schema. Áp dụng migration của chính bản chạy, kiểm tra phiên bản dự kiến theo manifest. Không bỏ kiểm tra Flyway. Cài công cụ một lần trước khi đo. Không đưa thời gian build, migration, seed hay khởi động vào độ trễ API.
4. Bắt đầu bằng một ca thử 5 người. Kiểm tra schema, cổng, dữ liệu, thời gian trên đồng hồ, log và số request. Dùng CSDL mới hoặc khôi phục cùng snapshot trước mỗi lượt. Lưu seed gợi ý `2101`, số bản ghi, tổng kiểm tra, mã SKU, phân phối đơn và tham số tạo dữ liệu. Dùng sản phẩm và tài khoản tổng hợp.
5. Chạy cùng một phiên Kaggle cho các cặp A và B tương ứng, ưu tiên cùng phiên cho toàn bộ ma trận chính. Nếu phiên bị ngắt, đối chiếu cấu hình phần cứng và phiên bản. Chạy lại cả cặp trên cấu hình cố định nếu khác. Không ghép số Docker trên máy cá nhân với Kaggle để tính phần trăm cải thiện.
6. Khởi động ứng dụng sạch mỗi lượt. Làm nóng JVM và kết nối 30 giây bằng dữ liệu riêng, loại mẫu làm nóng. Kiểm tra lại dữ liệu đo, token còn hiệu lực, pool ổn định và mạch Closed. Với ca khan hàng, khởi tạo SKU riêng sau khi làm nóng.
7. Lặp ít nhất ba lượt độc lập cho mỗi cấu hình chính. Luân phiên A–B rồi B–A để giảm ảnh hưởng thứ tự. Đánh số và lưu từng lượt. Nếu độ dao động lớn, kiểm tra tải nền và đo thêm hai lượt cho cả cặp. Không chọn ba lượt đẹp nhất.
8. Dùng timeout client 6 giây cho các phép đo mới trừ khi kịch bản công bố khác trước lúc đo. Cố định cùng giới hạn kết nối HTTP và cách tái sử dụng kết nối trên các bản. Tách lỗi kết nối, timeout đọc và HTTP 5xx. Không gửi lại tự động. Xác nhận không bị xếp hàng ngay ở bộ phát tải do pool HTTP nhỏ hơn số client.
9. Dừng gửi, chờ tối đa 30 giây cho công việc còn chạy, theo dõi truy vấn và đối soát. Với ca phục hồi, dùng cửa sổ riêng R. Nếu còn giao dịch chưa xác định hoặc phải dừng JVM, ghi `audit_valid=false` và nêu nguyên nhân. Không tính throughput đơn cuối cho lượt đó.
10. Lưu mỗi lượt trước khi đổi phiên bản. Chạy lại trường hợp chính trên C và xuất bảng so sánh. Chỉ công bố dữ liệu đã khử bí mật.

## 4. Ma trận tải tối thiểu

| Mã | Dữ liệu và tải đo, sau warm-up | Phiên bản chính | Chỉ số cần ưu tiên |
| --- | --- | --- | --- |
| MIX | Giữ phân bố 60/15/10/10/5, nghỉ 1–3 giây, tăng 5 user/s. 60 user trong 300 giây. Chi tiết trong [tài liệu cũ](../../performance/README.md) | A, C | p95 từng endpoint, tỷ lệ lỗi, throughput. So với lượt A mới |
| Q | 1k, 10k, 100k đơn. Trang 10/20/50/100 đo SQL. Tải chính 20 client đọc trang 100 đơn trên DB 100k trong 60 giây | A, B1, C | SELECT/trang, p95 thành công, dữ liệu đầy đủ |
| R | 10 GET/giây, kiểm tra DB riêng, dừng giây 30, khởi động lại giây 60, theo dõi tối thiểu đến giây 120 | A, B2, C | Thời gian phát hiện, số lần vào adapter, phục hồi |
| L | 60 giây mỗi mức, không nghỉ giữa POST. Một SKU chung và 100 SKU phân bố đều. Thăm dò GET mỗi 200 ms | A, L0, T, B, TB, C | Đơn/giây, GET thành công, mã từ chối, timeout |
| I | 1k, 10k, 50k, 100k biến động. Một người gửi 100 điều chỉnh luân phiên +1/−1. Đo thêm 8 client riêng | A, B4, C | Số dòng đọc, p95 POST và chi phí truy vấn lịch sử |
| X | 200 khách tranh 50 món, mỗi khách mua một món. Hai checkout cùng giỏ. Mua và điều chỉnh kho đồng thời | A, C | Dữ liệu, số lần trừ/hoàn, biến động kho |

Mức L chính chọn trước từ lượt dò 10/50/100/200/400 client, ít nhất một mức bình thường và một mức cao. Cấp đủ hàng cho ca tải L, ví dụ 1.000.000 món mỗi SKU, xác minh không chạm hết hàng. Dùng 409 do hết hàng trong X để kiểm tra nghiệp vụ. Dừng tăng tải nếu máy phát tải không giữ được lịch, tài nguyên máy cạn hoặc ứng dụng cần khởi động lại. Giữ kết quả của mức dừng và đánh dấu lý do. Phân biệt số người dùng ảo với số request đang thực sự xử lý.

## 5. Đối soát sau chạy

Dùng ID sản phẩm thử riêng hoặc schema mới. Lưu mốc bắt đầu, tồn đầu và ID phiếu cuối ngay sau seed. Đếm biến động thuộc chính lượt đó. Đối chiếu các đơn qua HTTP với dữ liệu DB ngay cả khi client timeout. Với hàng nghìn request, tải các tập ID và so theo lô ngoài cửa sổ đo.

1. Với mỗi sản phẩm, `tồn cuối = tồn đầu + tổng quantity_change của các phiếu mới`. Không cộng lại OPENING_BALANCE đã nằm trong tồn đầu. Tồn phải không âm.
2. Mỗi phiếu thỏa `stock_before + quantity_change = stock_after`. Kiểm tra chuỗi theo thứ tự cập nhật thực của từng sản phẩm. Đối chiếu phiếu nhập/xuất với yêu cầu đã commit.
3. Mỗi cặp đơn và sản phẩm có đúng một SALE bằng âm số lượng. Đơn CANCELLED có thêm đúng một SALE_REVERSAL bằng lượng mua. Các đơn khác không có hoàn kho. Kiểm tra cả trường hợp đơn thiếu phiếu và phiếu thiếu đơn.
4. Mỗi đơn đã commit có tổng tiền bằng tổng đơn giá chụp tại lúc mua nhân số lượng từng dòng. Cùng giỏ chỉ tạo được một đơn trong ca cạnh tranh. Giao dịch rollback không để lại phiếu hoặc đơn dở dang.
5. So số ID đơn duy nhất trả về 201 với ID trong DB và liệt kê phần chênh. Không mặc định client timeout nghĩa là lệnh chưa được thực hiện. Kiểm tra cả request bị từ chối bằng ca riêng với tài khoản hoặc SKU cô lập.

Ví dụ truy vấn chỉ đọc để kiểm tra số lần trừ và hoàn cho các đơn thử trong schema riêng. Thay tham số bằng giá trị đã bind trong script. Truy vấn phải trả **0 dòng** ở lượt hợp lệ.

```sql
SELECT o.id, i.product_id, o.status, i.quantity,
       SUM(CASE WHEN m.movement_type = 'SALE' THEN 1 ELSE 0 END) AS sales,
       SUM(CASE WHEN m.movement_type = 'SALE_REVERSAL' THEN 1 ELSE 0 END) AS reversals,
       COALESCE(SUM(m.quantity_change), 0) AS net
FROM orders o
JOIN order_items i ON i.order_id = o.id
LEFT JOIN inventory_movements m
  ON m.order_id = o.id AND m.product_id = i.product_id
 AND m.movement_type IN ('SALE', 'SALE_REVERSAL')
WHERE o.id > ?
GROUP BY o.id, i.product_id, o.status, i.quantity
HAVING sales <> 1
    OR reversals <> IF(o.status = 'CANCELLED', 1, 0)
    OR net <> IF(o.status = 'CANCELLED', 0, -i.quantity)
    OR SUM(CASE WHEN m.movement_type = 'SALE' THEN m.quantity_change ELSE 0 END) <> -i.quantity
```

Kiểm tra bổ sung các đơn không có dòng hàng và phiếu không có dòng hàng tương ứng bằng LEFT JOIN ngược. Ở ca hủy đơn từ trước, dùng danh sách đơn liên quan thay cho điều kiện ID mới. Kiểm tra đúng tổng số dòng, thứ tự và số phiếu trả về qua HTTP.

## 6. Thu thập và tính chỉ số

Bố trí `performance/phase2/results/<run_id>/<version>/<scenario>/<repeat>/`. Dùng tên tệp riêng theo lượt. Giữ thông tin môi trường và tham số đủ để chạy lại.

| Tệp bàn giao | Nội dung tối thiểu |
| --- | --- |
| `metadata.json` | run_id, SHA app và runner, timestamp UTC, phần cứng, phiên bản, JVM, cấu hình thực, seed, thời gian warm-up, thời lượng, timeout, cổng, số user |
| `requests.csv` | request_id, t_start_ms, duration_ms, scenario, route dạng mẫu, loại probe hoặc nghiệp vụ, status, error_code, outcome, order_id khi có, bytes |
| `samples.csv` | t_ms, CPU, RSS, số kết nối bận/chờ, số request ghi đang chạy, trạng thái mạch, số lần vào adapter, thời gian chờ khóa nếu có |
| `audit.json` | Số đơn, số SALE và hoàn, tồn đầu/cuối, sai lệch, ID chênh, audit_valid và lý do |
| `summary.csv` | Từng endpoint và nhóm kết quả, số mẫu, p50/p95/p99, thời lượng, throughput, các tỷ lệ và thời gian phục hồi |
| `notes.md` | Lệnh đã chạy, thay đổi ngoài kế hoạch, lỗi gặp, thời điểm dừng và khởi động DB, vị trí log an toàn và lời giải thích |

- Một request chỉ thuộc một nhóm kết quả cuối. Tách 2xx, hết hàng 409, 409 khác, 429, 503 vì suất, 503 do mạch, 503 do DB, các HTTP khác, timeout và lỗi truyền tải. Hạn mức và hết hàng là kết quả có chủ ý trong ca tương ứng. Vẫn đếm chúng trong tổng lượt gửi.
- `Tỷ lệ GET phục vụ được = GET 200 có dữ liệu đúng / tổng GET đã gửi trong tải`. Báo kèm số probe theo lịch nhưng chưa phát và số GET timeout. Dùng lịch độc lập với POST. Ghi GET đầu tiên thành công sau tải và mốc ba GET liên tiếp cùng thành công để kiểm tra ổn định.
- `Tỷ lệ timeout = số request timeout / tổng request đã gửi` của cùng loại. `Tỷ lệ từ chối = (429 + 503 do hết suất) / tổng POST`. Báo riêng 503 vì hạ tầng và mạch. Khi mẫu số bằng 0 ghi N/A.
- `RPS phục vụ thành công = số phản hồi đúng 2xx / số giây đo`. `Đơn commit/giây = số đơn mới duy nhất trong DB / số giây từ lần gửi đầu tới lúc xử lý xong lượt cuối`. Loại thời gian chuẩn bị và chạy truy vấn kiểm kê. Nếu không xác nhận được mốc kết thúc, để trống chỉ số thứ hai.
- Với request đã hoàn thành hoặc hết hạn, dùng thời gian quan sát phía client. Timeout là giới hạn dưới của độ trễ thực. Báo p50/p95/p99 theo từng endpoint trên tất cả mẫu và riêng nhóm thành công, kèm n. Sắp tăng, chọn vị trí `ceil(p × n)` tính từ 1. Không trộn percentile theo phép lấy trung bình giữa các endpoint. Không trộn percentile của log Locust đã làm tròn với mẫu thô.
- Trình bày từng lượt rồi dùng trung vị của ba giá trị cùng kịch bản và khoảng nhỏ nhất–lớn nhất. `Giảm p95 (%) = 100 × (p95_A − p95_B) / p95_A`. `Tăng throughput (%) = 100 × (B − A) / A`. Nếu A bằng 0 dùng chênh lệch tuyệt đối. Phân biệt điểm phần trăm và phần trăm tương đối.
- Mục tiêu định lượng ở từng nhánh là giả thuyết kiểm chứng. Nếu chậm hơn hoặc chưa kết luận vì dữ liệu ít, nêu thẳng và giữ log. Kết quả đúng nghiệp vụ là điều kiện độc lập với tốc độ.

## 7. Ca giao thoa khi tích hợp

| Ca | Phối hợp | Cách xác nhận |
| --- | --- | --- |
| X-01 | B1 và B3 | Khi đặt hàng cùng SKU, đồng thời xem lịch sử và danh mục bằng token hợp lệ. Đơn phải thuộc đúng người, trang không mất dòng |
| X-02 | B2 và B3 | Với MySQL khỏe, tạo 429/503 do đầy suất. Mạch danh mục không mở vì các lỗi này. Readiness không tiêu suất ghi |
| X-03 | B2 và B4 | Dừng DB test trong ca đọc kho. Xác nhận không trả kết quả giả. Khi DB lên, tra phiếu đã commit và đối soát lại |
| X-04 | B3 và B4 | Cùng SKU, điều chỉnh và mua đồng thời. Đếm riêng từ chối, hết hàng, lượt commit. Đơn và kho khớp sau tải |
| X-05 | C | Chạy lại hồi quy, OpenAPI, khởi động Docker mới, checkout cạnh tranh và mua sau khi DB phục hồi |

Mỗi người giữ script kiểm thử của mình. Người 3 ghép lệnh phát tải, người 4 rà kiểm kê, người 2 duyệt hợp đồng lỗi, người 1 tổng hợp bảng. Chỉ ghi đạt cho ca có thể chỉ ra SHA, cấu hình, dữ liệu và kết quả tương ứng.
