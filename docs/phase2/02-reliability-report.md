# B2 · Khi nào khách xem được hàng trở lại?

Tú · Nhánh `phase2/reliability` · [Đặc tả](02-reliability.md) · [Tái lập phép đo](../../performance/phase2/reliability/README.md) · [Dữ liệu Kaggle](../../performance/phase2/results/kaggle-r-20261214T185919Z/) · [Dữ liệu máy cá nhân](../../performance/phase2/results/local-r-20261215/)

**Kaggle CPU · 15/12/2026.** Khi MySQL hoạt động lại, khách nhận được ba phản hồi đúng liên tiếp sau **12,375 giây trên B2** và **3,686 giây trên A** theo trung vị. Trong cùng thời lượng mất kết nối, B2 giảm **95,24%** lượt vào adapter danh mục và readiness báo lỗi sau **1,607 giây**. Cả ba cặp đều đạt ba mục tiêu của kịch bản R.

Mạch bảo vệ được kết nối khi DB gặp sự cố. Đổi lại, trong 3.600 GET mỗi bản, B2 trả **ít hơn 287 phản hồi đúng**. Thời gian chờ trước lần thử kế tiếp làm khách phải đợi thêm ngay cả khi MySQL đã nhận truy vấn. Cả sáu đơn mua sau phục hồi đều khớp với kho. Kết quả này chỉ áp dụng cho cặp A và B2. Bản tích hợp C chưa được đo.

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

Đối chứng [A · c500925](https://github.com/Huy-hoc-it/store_ktpm_21/tree/c5009257fb3488cf63ded9209795cb85cb839354). Ứng dụng B2 và bộ đo chung cho cả hai ở [3aee595](https://github.com/Huy-hoc-it/store_ktpm_21/tree/3aee595d71d0ffd98a0fbf58d15ca542411e1d19). Mỗi lượt có JVM mới và DB tạm. Hikari 10 kết nối, timeout lấy kết nối 800 ms, kiểm tra 500 ms. Cả A và B2 dùng bộ thông số đo này.

Mỗi lượt làm nóng 30 giây rồi gửi 10 GET chi tiết mỗi giây trong 120 giây. Yêu cầu dừng DB ở giây 30 và khởi động ở giây 60. Dùng kết nối riêng chạy `SELECT 1` mỗi 200 ms. Mốc DB mất và DB lên là lúc nhận kết quả tương ứng, có sai số lấy mẫu và thời gian kết nối. Readiness và liveness có lịch riêng 1 Hz. A chưa có readiness.

Trong cửa sổ đo, chỉ GET chi tiết dùng `findById`. Dòng mở giao dịch của JpaTransactionManager ghi nhận lượt vào JPA trước khi mượn kết nối. Một lần vào có thể thất bại trước khi MySQL nhận SQL. Đối chiếu với log mạch và số GET trừ số bị ngắt. Khi so hai lượt, bắt đầu ở mốc DB mất của từng lượt rồi dùng thời lượng ngắn hơn trong cặp. Tỷ lệ giảm được tính trên cặp trước khi lấy trung vị.

## Kết quả trên Kaggle CPU

[Notebook](../../performance/phase2/reliability/Kaggle-B2.ipynb) phiên bản 1 chạy trong 24 phút 20 giây, gồm cài đặt, kiểm thử, hai lượt thử ngắn và sáu lượt chính. Cả ba cặp dùng [cùng máy Linux](../../performance/phase2/results/kaggle-r-20261214T185919Z/environment.json) với Intel Xeon 2,20 GHz, 4 CPU, giới hạn RAM 30 GiB, JDK 21.0.13.1, Maven 3.9.11, MySQL 8.0.46 và Python 3.13.18. Tên thư mục ghi giờ UTC. Lúc bắt đầu đo là 01:59:19 ngày 15/12/2026 theo giờ Việt Nam.

### Ba cặp đo

Mỗi cặp dùng khoảng DB mất ngắn hơn trong hai lượt. Hai cột lượt vào adapter chỉ đếm trong khoảng này. Ba cột thời gian cuối tính bằng giây. Phát hiện tính từ khi MySQL mất kết nối đến khi readiness trả 503. GET ổn định tính từ khi MySQL lên đến khi hoàn tất GET đúng thứ ba liên tiếp.

| Cặp theo thứ tự chạy | DB mất chung (s) | A vào adapter | B2 vào adapter | Giảm | B2 phát hiện | A ổn định | B2 ổn định |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [1 · A → B2](../../performance/phase2/results/kaggle-r-20261214T185919Z/timeline-1.svg) | 31,412 | 315 | 23 | 92,70% | 0,804 | 3,686 | 13,160 |
| [2 · B2 → A](../../performance/phase2/results/kaggle-r-20261214T185919Z/timeline-2.svg) | 31,415 | 315 | 15 | 95,24% | 1,607 | 3,692 | 12,365 |
| [3 · A → B2](../../performance/phase2/results/kaggle-r-20261214T185919Z/timeline-3.svg) | 31,431 | 315 | 15 | 95,24% | 1,608 | 3,480 | 12,375 |

Cả ba cặp đều phát hiện trong 3 giây, phục hồi trong 15 giây và giảm ít nhất 70% lượt vào adapter. Kể cả cặp có mức giảm thấp nhất, B2 vẫn tránh được 292 trong 315 lượt. A3 có 317 lượt trong toàn bộ thời gian DB mất và 315 lượt khi rút ngắn cho khớp B2. [Bảng ghép cặp](../../performance/phase2/results/kaggle-r-20261214T185919Z/paired.csv) khớp với [kết quả tính trực tiếp trong notebook](../../performance/phase2/results/kaggle-r-20261214T185919Z/paired.json).

![Kaggle, cặp 1. Thời gian mất kết nối MySQL, readiness, trạng thái mạch, số lượt vào adapter và GET đúng theo giây](../../performance/phase2/results/kaggle-r-20261214T185919Z/timeline-1.svg)

Ở [B2 lượt 1](../../performance/phase2/results/kaggle-r-20261214T185919Z/B2/R/1/recovery.json), MySQL nhận truy vấn lại ở giây 61,647. Mạch cho thử ở giây 63,701. Một lần thử gặp `JDBCConnectionException` khiến mạch mở lại ở giây 64,503. Readiness đã trả 200 ở giây 65,271, nhưng đến giây 74,602 mạch mới cho thử tiếp. Sau ba GET thành công, mạch đóng ở giây 74,806. [Các lần chuyển trạng thái](../../performance/phase2/results/kaggle-r-20261214T185919Z/B2/R/1/events.csv) giải thích gần 10 giây chênh lệch giữa lúc readiness báo UP và lúc khách đọc được hàng ổn định.

### Kết quả của 7.200 GET

| Lượt | GET gửi | 200 đúng | 500 | 503 DB | 503 mạch | Timeout | Bỏ lỡ | Vào adapter | Ready 503 / tổng |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [A1](../../performance/phase2/results/kaggle-r-20261214T185919Z/A/R/1/) | 1200 | 856 | 344 | 0 | 0 | 0 | 0 | 1200 | — |
| [B2 · 1](../../performance/phase2/results/kaggle-r-20261214T185919Z/B2/R/1/) | 1200 | 755 | 0 | 27 | 418 | 0 | 0 | 782 | 34 / 120 |
| [B2 · 2](../../performance/phase2/results/kaggle-r-20261214T185919Z/B2/R/2/) | 1200 | 763 | 0 | 19 | 418 | 0 | 0 | 782 | 34 / 120 |
| [A2](../../performance/phase2/results/kaggle-r-20261214T185919Z/A/R/2/) | 1200 | 856 | 344 | 0 | 0 | 0 | 0 | 1200 | — |
| [A3](../../performance/phase2/results/kaggle-r-20261214T185919Z/A/R/3/) | 1200 | 856 | 344 | 0 | 0 | 0 | 0 | 1200 | — |
| [B2 · 3](../../performance/phase2/results/kaggle-r-20261214T185919Z/B2/R/3/) | 1200 | 763 | 0 | 19 | 418 | 0 | 0 | 782 | 34 / 120 |

- A trả đúng 2.568/3.600 GET (71,33%). B2 trả đúng 2.281/3.600 (63,36%), thấp hơn 7,97 điểm phần trăm. Trung vị chênh lệch thời gian phục hồi giữa B2 và A theo từng cặp là **8,895 giây**.
- B2 trả 65 lỗi `CATALOG_UNAVAILABLE` và 1.254 lỗi `CATALOG_CIRCUIT_OPEN`. Tổng số lượt mạch cho qua khớp với 2.346 lượt vào adapter. Không có lượt mới nào được nhận trong trạng thái Open. Cả ba lượt B2 đều kết thúc ở Closed.
- Liveness trả 200 cả 720 lần. Readiness có 360 lượt riêng, 102 lần trả 503. Lần chậm nhất mất 808,692 ms. Đủ 3.600 phép kiểm tra MySQL độc lập. Không bỏ lỡ lịch nào.
- Sau mỗi lượt, một đơn mua trả 201 với một dòng hàng, một phiếu SALE và không có hoàn. Tồn KB-001 từ 20 xuống 19, MS-001 vẫn là 35. Cả sáu tệp `audit.json` đều ghi `audit_valid=true`.

### Thời gian và độ trễ trên Kaggle

| Chỉ số | A · trung vị (min–max) | B2 · trung vị (min–max) |
| --- | ---: | ---: |
| Lệnh khởi động → MySQL lên (s) | 1,616 (1,614–1,816) | 1,642 (1,633–1,646) |
| DB mất → ready 503 (s) | — | 1,607 (0,804–1,608) |
| DB mất → Open (s) | — | 0,806 (0,804–1,607) |
| DB lên → ready 200 (s) | — | 3,633 (3,624–3,639) |
| DB lên → GET đầu tiên đúng (s) | 3,678 (3,474–3,685) | 12,189 (12,180–12,979) |
| DB lên → GET ổn định (s) | 3,686 (3,480–3,692) | 12,375 (12,365–13,160) |
| DB lên → Closed (s) | — | 12,374 (12,363–13,159) |
| p95 GET đúng (ms) | 7,794 (7,780–8,154) | 8,361 (8,260–8,502) |
| p95 GET mọi kết quả (ms) | 807,032 (806,633–807,059) | 8,219 (8,128–8,491) |
| p95 GET bị mạch chặn (ms) | — | 4,422 (4,180–4,444) |
| p95 readiness (ms) | — | 804,713 (804,388–804,766) |

Nhiều phản hồi 503 trả nhanh khiến p95 chung của B2 giảm mạnh. Xét riêng GET đúng, p95 trung vị của B2 cao hơn A 0,567 ms. Với ba cặp, chưa thể kết luận mức chênh lệch này sẽ lặp lại ở môi trường khác. [Bảng từng lượt](../../performance/phase2/results/kaggle-r-20261214T185919Z/comparison.csv) có đủ các mốc. Để dựng lại hai bảng CSV và ba biểu đồ, chạy `python performance/phase2/reliability/report.py performance/phase2/results/kaggle-r-20261214T185919Z` từ thư mục gốc.

## Kết quả trên máy cá nhân

Đo riêng trên Windows, Intel Core i7-14700HX, 28 luồng, RAM 16 GiB, JDK 21.0.8, Maven 3.9.11, MySQL 8.0.46, Python 3.13.0. Cả ba cặp đạt mục tiêu. Trung vị phát hiện là **0,646 giây**, mức giảm lượt vào adapter là **93,44%** và B2 ổn định muộn hơn A **9,403 giây** theo trung vị chênh lệch từng cặp. Các số dưới đây chỉ dùng dữ liệu Windows.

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
4. Kết thúc bằng đơn sau phục hồi, tồn đầu và cuối cùng phiếu SALE. Khi ghép với B3, kiểm tra riêng lỗi hết suất ghi và lỗi kết nối DB rồi đo lại trên bản tích hợp C.
