# B2 · Khi nào khách xem được hàng trở lại?

Tú · Nhánh `phase2/reliability` · [Đặc tả](02-reliability.md) · [Tái lập phép đo](../../performance/phase2/reliability/README.md) · [Dữ liệu từng lượt](../../performance/phase2/results/local-r-20261215/)

**Kết quả trên máy cá nhân.** B2 giảm trung vị **93,44%** số lượt vào adapter danh mục trong cùng thời lượng mất kết nối MySQL. Readiness báo 503 muộn hơn phép kiểm tra MySQL độc lập **0,646 giây** theo trung vị. Khi MySQL hoạt động lại, ba GET đúng liên tiếp xuất hiện sau **13,481 giây** ở B2 và **4,085 giây** ở A. Tính trên từng cặp rồi lấy trung vị, B2 phục vụ ổn định muộn hơn A **9,40 giây**.

**3/3 cặp** đạt đồng thời ba mốc cục bộ gồm phát hiện trong 3 giây, phục hồi trong 15 giây và giảm ít nhất 70% lượt vào adapter. Chưa có số đo trên Kaggle CPU và bản tích hợp C. [Notebook Kaggle](../../performance/phase2/reliability/Kaggle-B2.ipynb) dùng cùng hai SHA với báo cáo này.

Đợt 15/12/2026 đo lại sau khi tách phần xử lý trạng thái mạch và cập nhật kiểm thử. [Báo cáo lần trước](https://github.com/Huy-hoc-it/store_ktpm_21/blob/537abe922ebf92cce52f2d99714085e9b2086404/docs/phase2/02-reliability-report.md) và [dữ liệu B2 ea11f99](../../performance/phase2/results/local-r-20261214/) được lưu riêng.

## Thiết kế

Trước thay đổi, ba GET danh mục gọi trực tiếp repository sau khi kiểm tra đầu vào. Khi MySQL dừng, mỗi lượt vẫn thử mở giao dịch. Liveness trả 200 vì JVM vẫn nhận request.

```mermaid
flowchart LR
    subgraph A["Pha 1"]
        G["GET danh mục"] --> P["ProductService"] --> M[(MySQL)]
        H["GET health"] --> J["Tiến trình UP"]
    end
    subgraph B["B2"]
        R["GET danh mục"] --> V["Kiểm tra đầu vào"] --> C{"catalog-read"}
        C -->|Cho qua| D[(MySQL)]
        C -->|Từ chối| E["503 CATALOG_CIRCUIT_OPEN"]
        D -->|Lỗi kết nối khi đọc| F["503 CATALOG_UNAVAILABLE"]
        Q["GET ready"] --> S["SELECT 1"] --> D
        W["Đặt hàng và kho"] --> D
        L["GET health"] --> U["Tiến trình UP"]
    end
```

- `GET /api/health` giữ JSON và healthcheck Compose cũ. `GET /api/health/ready` công khai, chỉ trả 200 `{"status":"UP"}` hoặc 503 `{"status":"DOWN"}`. Một worker không có hàng đợi mượn kết nối chung và chạy `SELECT 1`. Câu lệnh có timeout một giây. Tổng thời gian đợi của caller mặc định 1.500 ms. Nếu worker bận, probe kế trả DOWN ngay. JDBC có thể dọn tài nguyên muộn hơn khi driver chậm đáp ứng ngắt.
- Các GET `/api/products`, `/api/products/search` và `/api/products/{id}` đi qua một mạch trong JVM. Mỗi lượt được nhận gọi adapter đúng một lần. Khóa chỉ bảo vệ phép cập nhật trạng thái. Kết quả đến muộn của thế hệ trước không đổi trạng thái hiện tại. Khi gặp lỗi kết nối trong Half-Open, mạch mở lại ngay. Sau ba lần thử thành công, mạch đóng với cửa sổ mới.
- Lỗi hạ tầng và lượt bị chặn dùng hai mã 503 riêng, cùng `ApiError` và `Retry-After` ít nhất một giây. Khi Open, thời gian chờ được làm tròn lên theo phần còn lại. Phân trang sai vẫn 400. ID thiếu vẫn 404 khi đã truy vấn được. Lỗi nghiệp vụ và lỗi SQL do lập trình không đóng góp mẫu. Không tự gửi lại request. Lỗi ghi, phân quyền và hạn mức đặt hàng nằm ngoài mạch.
- Trong lượt dò, có 7 HTTP 500 khi MySQL đóng kết nối ngay lúc bắt đầu giao dịch. Lần tái hiện ghi nhận `CannotCreateTransactionException`, `TransactionException` và `SQLException` với thông báo `Connection is closed`. [Bản sửa](https://github.com/Huy-hoc-it/store_ktpm_21/commit/8b15a25) giới hạn trường hợp không có SQLState vào đúng ngữ cảnh này. Cũng quan sát được `CommunicationsException`, SQLState `08S01` và `JDBCConnectionException`. Kết quả bên dưới đo lại sau sửa.

## Cách đọc số liệu

Đối chứng [A · c500925](https://github.com/Huy-hoc-it/store_ktpm_21/tree/c5009257fb3488cf63ded9209795cb85cb839354). Ứng dụng B2 và bộ đo chung cho cả hai ở [3aee595](https://github.com/Huy-hoc-it/store_ktpm_21/tree/3aee595d71d0ffd98a0fbf58d15ca542411e1d19). Windows, Intel Core i7-14700HX, 28 luồng, RAM 16 GiB, JDK 21.0.8, Maven 3.9.11, MySQL 8.0.46, Python 3.13.0. Mỗi lượt có JVM mới và DB tạm. Hikari 10 kết nối, timeout lấy kết nối 800 ms, kiểm tra 500 ms. Cả A và B2 dùng bộ thông số đo này.

Mỗi lượt làm nóng 30 giây rồi gửi 10 GET chi tiết mỗi giây trong 120 giây. Yêu cầu dừng DB ở giây 30 và khởi động ở giây 60. Dùng kết nối riêng chạy `SELECT 1` mỗi 200 ms. Mốc DB mất và DB lên là lúc nhận kết quả tương ứng, có sai số lấy mẫu và thời gian kết nối. Readiness và liveness có lịch riêng 1 Hz. A chưa có readiness.

Trong cửa sổ đo, chỉ GET chi tiết dùng `findById`. Dòng mở giao dịch của JpaTransactionManager ghi nhận lượt vào JPA trước khi mượn kết nối. Một lần vào có thể thất bại trước khi MySQL nhận SQL. Đối chiếu với log mạch và số GET trừ số bị ngắt. Khi so hai lượt, bắt đầu ở mốc DB mất của từng lượt rồi dùng thời lượng ngắn hơn trong cặp. Tỷ lệ giảm được tính trên cặp trước khi lấy trung vị.

## Kết quả trên máy cá nhân

| Chỉ số | A · trung vị (min–max) | B2 · trung vị (min–max) |
| --- | ---: | ---: |
| DB mất → ready 503 (s) | — | 0,65 (0,64–0,65) |
| DB mất → Open (s) | — | 1,45 (1,45–1,46) |
| DB lên → ready 200 (s) | — | 4,22 (4,08–4,37) |
| DB lên → GET ổn định (s) | 4,085 (0,299–4,817) | 13,481 (13,234–13,488) |
| p95 GET đúng (ms) | 28,57 (27,71–31,88) | 29,06 (27,76–31,23) |
| p95 GET mọi kết quả (ms) | 825,84 (825,79–835,30) | 28,94 (28,19–30,90) |
| p95 GET bị mạch chặn (ms) | — | 26,68 (26,05–27,47) |
| p95 readiness (ms) | — | 827,31 (822,92–828,69) |

![Đường thời gian A và B2 trong cặp đầu tiên](../../performance/phase2/results/local-r-20261215/timeline-1.svg)

A `c500925` · B2 và runner `3aee595`. Biểu đồ hiển thị cặp đầu theo thứ tự chạy. Thứ tự trong ba cặp là A–B2, B2–A, A–B2.

[A1](../../performance/phase2/results/local-r-20261215/A/R/1/) / [B2 lượt 1](../../performance/phase2/results/local-r-20261215/B2/R/1/) / [Hình 1](../../performance/phase2/results/local-r-20261215/timeline-1.svg) · [A2](../../performance/phase2/results/local-r-20261215/A/R/2/) / [B2 lượt 2](../../performance/phase2/results/local-r-20261215/B2/R/2/) / [Hình 2](../../performance/phase2/results/local-r-20261215/timeline-2.svg) · [A3](../../performance/phase2/results/local-r-20261215/A/R/3/) / [B2 lượt 3](../../performance/phase2/results/local-r-20261215/B2/R/3/) / [Hình 3](../../performance/phase2/results/local-r-20261215/timeline-3.svg)

### Số phản hồi và lần vào adapter

| Bản · lượt | GET | 200 đúng | 500 | 503 DB | 503 mạch | Timeout | Bỏ lỡ | Live 200 | Ready 503 | Probe ready | Vào JPA |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A · 1 | 1200 | 903 | 297 | 0 | 0 | 0 | 0 | 120 | 0 | 0 | 1200 |
| B2 · 1 | 1200 | 756 | 0 | 27 | 417 | 0 | 0 | 120 | 34 | 120 | 783 |
| A · 2 | 1200 | 854 | 346 | 0 | 0 | 0 | 0 | 120 | 0 | 0 | 1200 |
| B2 · 2 | 1200 | 756 | 0 | 26 | 418 | 0 | 0 | 120 | 34 | 120 | 782 |
| A · 3 | 1200 | 852 | 348 | 0 | 0 | 0 | 0 | 120 | 0 | 0 | 1200 |
| B2 · 3 | 1200 | 756 | 0 | 26 | 418 | 0 | 0 | 120 | 34 | 120 | 782 |

Ở B2, 1.253 GET nhận `CATALOG_CIRCUIT_OPEN` trước adapter, 79 nhận `CATALOG_UNAVAILABLE` khi gặp lỗi DB. Không có lượt nào được mạch cho qua khi đang Open. Mỗi lượt có 120 lần gọi readiness. Probe chậm nhất mất 841,7 ms.

### Thời gian và tần suất

Các cột thời gian tính bằng giây. Cột khởi động đo từ lệnh start tới khi SELECT 1 thành công. Phát hiện và mở mạch tính từ lúc DB mất. Bốn cột cuối tính từ khi DB lên. GET ổn định là thời điểm hoàn tất phản hồi đúng thứ ba liên tiếp trong nhóm bắt đầu sau mốc DB lên. Dấu gạch ngang chỉ tính năng chưa có trên A.

| Bản · lượt | MySQL khởi động | Phát hiện | Mở mạch | Ready 200 | GET đầu | GET ổn định | Đóng mạch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A · 1 | 0,616 | — | — | — | 0,100 | 0,299 | — |
| B2 · 1 | 1,252 | 0,640 | 1,455 | 4,217 | 13,274 | 13,481 | 13,479 |
| A · 2 | 1,430 | — | — | — | 4,078 | 4,085 | — |
| B2 · 2 | 1,218 | 0,649 | 1,454 | 4,368 | 13,307 | 13,488 | 13,486 |
| A · 3 | 0,824 | — | — | — | 4,815 | 4,817 | — |
| B2 · 3 | 1,472 | 0,646 | 1,449 | 4,083 | 13,054 | 13,234 | 13,232 |

Ở lượt B2 đầu tiên, MySQL nhận kết nối lại ở giây 61,254, readiness trả 200 ở giây 65,471 và mạch đóng ở giây 74,733. [Lịch chuyển trạng thái](../../performance/phase2/results/local-r-20261215/B2/R/1/events.csv) ghi nhận 12 lượt thử Half-Open. Ở giây 64,433, một lượt thử gặp JDBCConnectionException khiến mạch mở trở lại. Khoảng chờ 10 giây giải thích vì sao readiness đã trả 200 mà danh mục vẫn bị chặn. Mạch chỉ đóng sau ba lượt thử thành công.

| Cặp | DB mất (s) | A · lượt | B2 · lượt | Giảm |
| --- | ---: | ---: | ---: | ---: |
| 1 | 30,255 | 303 | 21 | 93,07% |
| 2 | 30,863 | 309 | 20 | 93,53% |
| 3 | 30,468 | 305 | 20 | 93,44% |

Mức giảm trung vị là 93,44%, dao động từ 93,07% đến 93,53%. Xem [bảng từng lượt](../../performance/phase2/results/local-r-20261215/comparison.csv) và [cửa sổ ghép cặp](../../performance/phase2/results/local-r-20261215/paired.csv). Chạy `python performance/phase2/reliability/report.py performance/phase2/results/local-r-20261215` để dựng lại bảng và biểu đồ.

### Chi phí và giới hạn

Tổng GET đúng là **2.609/3.600** trên A và **2.268/3.600** trên B2. B2 có ít hơn 341 phản hồi đúng. Bản A phục hồi sau 0,299 đến 4,817 giây, dao động lớn hơn B2. Ba cặp chưa đủ để kết luận về mức chênh lệch ở môi trường khác. Cả ba cặp đều dùng thời gian Open 10 giây. Nếu ưu tiên phục vụ khách ngay sau phục hồi, cần thử thời gian Open ngắn hơn trong một thí nghiệm riêng.

Mạch giảm số lần chờ lấy kết nối nhưng vẫn có thể trả 503 khi DB đã lên. Khi mở, mạch đợi 10 giây rồi mới cho thử theo request tiếp theo. Nếu cả ba lượt thử đều thành công, mạch đóng. Một lỗi hạ tầng có thể mở lại mạch ngay. Cần xem p95 riêng của GET đúng vì nhiều lỗi trả nhanh làm p95 tổng hợp giảm. Readiness thêm tối đa một truy vấn mỗi giây theo lịch đo. Pool bận cũng có thể làm probe báo DOWN khi MySQL vẫn chạy. Một cửa sổ lỗi ngắn hoặc ngưỡng quá thấp có thể chặn nhầm lượt đọc tốt.

Trong cả sáu lượt, mỗi lần mua sau phục hồi tạo một đơn 201, một dòng có giá 890.000 đồng, đúng một SALE, không có hoàn. KB-001 giảm từ 20 xuống 19, MS-001 giữ nguyên 35. Lượt mua nằm ngoài thời gian phát tải. Sáu lượt này chỉ so sánh A và B2, không bật giới hạn ghi của B3.

## Kiểm thử và bằng chứng

| Ca | Bằng chứng |
| --- | --- |
| R-01, R-02 | [Kiểm thử API](../../src/test/java/vn/edu/sales/api/CatalogReliabilityTest.java) kiểm tra JSON, phân trang sai, ID thiếu, tìm kiếm rỗng và số mẫu mạch. |
| R-03, R-04 | [Kiểm thử mạch](../../src/test/java/vn/edu/sales/infrastructure/reliability/CatalogCircuitTest.java) dùng đồng hồ giả, 5 lỗi trên 10 mẫu, cửa sổ trượt, giới hạn lượt thử, mở lại và kết quả muộn. |
| R-05, R-06 | [Thử MySQL thật](../../performance/phase2/reliability/outage.py) và các tệp `requests.csv`, `events.csv`, `audit.json` ghi hành vi mất DB, kết nối lại và một giao dịch mua sau tải. |
| R-07, R-08 | Cưỡng bức Open khi DB khỏe, xác nhận ready 200, đặt đơn 201 và đọc được phiếu kho. 50 GET trải đều trên ba đường dẫn bị từ chối, số lượt vào adapter giữ nguyên. |
| Pool bận | [Kiểm thử Hikari](../../src/test/java/vn/edu/sales/infrastructure/persistence/JdbcDatabaseProbeTest.java) giữ hết kết nối trong pool một suất, kiểm tra probe trả về trước timeout chờ pool. |

`clean verify` trên B2 có 160 Surefire và 2 Failsafe, bản A có 135 và 2, không lỗi và không bỏ qua. Python B2 có 28 kiểm thử trong scripts, 2 kiểm thử báo cáo Pha 1 và 3 kiểm thử bộ đo R.

Trên Docker Compose với MySQL 8.4 và JRE 21, JAR B2 dùng cho đợt đo này đã qua bốn lệnh `verify_mysql.py`. Hai yêu cầu checkout đồng thời trên cùng giỏ trả 201 và 409, tạo một đơn, một SALE, tồn giảm từ 17 còn 15 và giỏ trống. Readiness trả UP. Kiểm tra Docker chạy riêng sau sáu lượt đo trên MySQL 8.0.46.

## Demo 100 giây

1. Trong 20 giây đầu, chỉ ra liveness vẫn xanh trên A khi GET thật gặp lỗi. Xác định vùng DB mất bằng kết nối giám sát độc lập.
2. Trong 30 giây tiếp, chỉ ra thời điểm mạch mở, lỗi trả về trước và sau mốc đó. Phân biệt giao dịch đã vào trước lúc mở với lượt mới bị chặn.
3. Dành 30 giây cho thời điểm DB lên, ready 200, nhóm Half-Open cuối với ba GET đúng liên tiếp. Nêu khoảng chờ thêm do mạch.
4. Kết thúc bằng đơn sau phục hồi, tồn đầu và cuối cùng phiếu SALE. Hướng kiểm tra tiếp theo là đo lại trên Kaggle CPU và kiểm tra mã lỗi khi tích hợp với B3.
