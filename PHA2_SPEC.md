# Pha 2 · Kiến trúc hệ thống bán hàng một cửa hàng

**Câu hỏi cần trả lời khi bảo vệ** — Khi số đơn và lịch sử kho tăng, nhiều khách mua cùng một sản phẩm hoặc MySQL ngừng phục vụ, thay đổi nào giúp cửa hàng phản hồi nhanh hơn, phát hiện lỗi sớm hơn và vẫn ghi đúng đơn, kho và nhật ký?

Đây là đặc tả triển khai và đánh giá cho bốn thành viên trong 10 ngày làm việc. Tuần thứ ba dành cho kiểm chứng lại. Mỗi thành viên có một nhánh chạy được từ Pha 1, một thí nghiệm đối chứng và một phần trình bày. Các con số nghiệm thu do nhóm đề xuất để kiểm chứng. Chỉ ghi kết quả đạt sau khi có dữ liệu.

> **Phạm vi thực hiện, cập nhật ngày 16/12/2026.** [Báo cáo](docs/phase2/07-results.md) dùng bốn cặp đối chứng A/B1–B4 trên Kaggle CPU. Do giới hạn thời gian, nhóm dừng ở [kiểm thử chức năng và chạy thử C](docs/phase2/08-integration-checklist.md). Các mục A/C về hiệu năng, tải hỗn hợp và mốc đọc bổ sung cho C bên dưới là kế hoạch ban đầu chưa thực hiện đầy đủ. Kết quả từng nhánh chưa cho biết hiệu năng chung sau tích hợp.

## 1. Đọc phần nào, giao sản phẩm gì?

| Người | Nhánh và phiên bản thử | Đặc tả chi tiết | Câu hỏi khi demo | Người kiểm tra chéo |
| --- | --- | --- | --- | --- |
| 1 | `phase2/order-query` · B1 | [CQRS cho danh sách đơn](docs/phase2/01-order-query.md) | Tăng trang từ 10 lên 100 đơn có làm tăng số câu SQL? | 4 |
| 2 | `phase2/reliability` · B2 | [Circuit Breaker và Health Endpoint Monitoring](docs/phase2/02-reliability.md) | Khi MySQL dừng, bao lâu thì phát hiện, bao nhiêu lần còn gọi DB và khi nào phục vụ lại? | 3 |
| 3 | `phase2/load-management` · B3 | [Throttling và Bulkhead](docs/phase2/03-load-management.md) | Khi nhiều khách tranh một mã hàng, khách khác có xem hàng được và bao nhiêu đơn thực sự hoàn tất? | 2 |
| 4 | `phase2/inventory` · B4 | [Repository và truy xuất lịch sử kho](docs/phase2/04-inventory.md) | Vì sao nhập một món lại cần tải cả lịch sử và làm thế nào để trả đúng phiếu vừa ghi? | 1 |

Đọc tiếp [quy trình kiểm thử và đánh giá trên Kaggle CPU](docs/phase2/05-evaluation.md) trước khi đo. Dùng [mẫu kết quả và kịch bản bảo vệ](docs/phase2/06-defense.md) khi tổng hợp. Các tệp, nhánh và biến cấu hình được giao bên dưới là sản phẩm cần xây dựng trong Pha 2.

## 2. Căn cứ và giới hạn của kết luận Pha 1

**Mốc A** là [`c5009257fb3488cf63ded9209795cb85cb839354`](https://github.com/Huy-hoc-it/store_ktpm_21/tree/c5009257fb3488cf63ded9209795cb85cb839354). Mã ứng dụng, `pom.xml` và bộ phát tải Pha 1 trùng với commit `941ec24` đã đo. Có thể đối chiếu bằng `git diff 941ec24 c500925 -- src pom.xml performance/locustfile.py performance/kaggle_run.py`.

[Báo cáo Kaggle Pha 1](performance/REPORT.md) ghi nhận 13.943 request ở bốn mức tải trong CSV, 0 lỗi. [CSV mức 60 người dùng](performance/results/20261021T023505Z/high_stats.csv) ghi 8.765 request, 29,27 request/giây và p95 tổng hợp 82 ms. Riêng lịch sử đơn có p95 10 ms, tạo đơn 25 ms. Số liệu cuối HTML và CSV thuộc hai thời điểm chụp khác nhau. Nhóm dùng CSV xuyên suốt bảng trên.

Mỗi người dùng [đợi 1–3 giây, mua một sản phẩm riêng và chỉ khoảng 5% tác vụ là đặt đơn](performance/locustfile.py). Chưa thể suy ra giới hạn chịu tải, chi phí xử lý lịch sử lớn hay thời gian phục hồi khi MySQL dừng. Cần đo lại A với từng kịch bản mới, cùng cấu hình và dữ liệu như phiên bản cải tiến.

| Mã | Quan sát có thể kiểm tra trong mã nguồn | Giả thuyết cần kiểm chứng |
| --- | --- | --- |
| Q | [OrderService.search](https://github.com/Huy-hoc-it/store_ktpm_21/blob/c5009257fb3488cf63ded9209795cb85cb839354/src/main/java/vn/edu/sales/application/services/OrderService.java#L98) gọi tìm từng đơn sau bước lấy ID | Tải cả trang theo lô giảm số lượt đi lại giữa ứng dụng và DB, nhất là trang lớn |
| R | [HealthController](src/main/java/vn/edu/sales/api/system/HealthController.java#L9) trả UP theo trạng thái tiến trình | Một phép kiểm tra MySQL có giới hạn và cơ chế ngắt mạch làm giảm thời gian phát hiện lỗi và số lượt gọi vô ích |
| L | [Khóa ghi sản phẩm](src/main/java/vn/edu/sales/infrastructure/persistence/product/SpringDataProductRepository.java#L25) được lấy khi đặt hàng | Nhiều giao dịch cùng chờ một sản phẩm có thể chiếm tài nguyên của truy vấn đọc |
| I | [InventoryService.adjust](src/main/java/vn/edu/sales/application/services/InventoryService.java#L34) lấy cả lịch sử để tìm phiếu vừa ghi | Tra theo mã phiếu và phân trang sẽ giảm số dòng truyền, thời gian giữ giao dịch và bộ nhớ |

## 3. Kiến trúc và quyết định chung

Giữ một ứng dụng Spring Boot, một MySQL và kiến trúc phân lớp. Mỗi thay đổi đi qua cổng của tầng ứng dụng. Luồng đặt đơn, trừ kho, ghi lịch sử và dọn giỏ tiếp tục dùng giao dịch hiện có. API trả kết quả cuối của thao tác đồng bộ.

### Trước khi cải tiến

```mermaid
flowchart LR
    Client --> Security[Spring Security và JWT]
    Security --> API[Controller]
    API --> Service[Service nghiệp vụ]
    Service --> Port[Repository và Store]
    Port --> Data[JPA và JDBC]
    Data --> DB[(MySQL)]
    API --> Health[Health trả UP]
```

### Khi ghép bốn nhánh

```mermaid
flowchart LR
    Client --> S[Security và phân quyền]
    S --> Q[1. Đọc danh sách đơn] --> QR[Query repository] --> DB[(MySQL)]
    S --> R[2. Đọc danh mục] --> CB[Circuit Breaker] --> PR[Product repository] --> DB
    S --> W[3. Đặt đơn và checkout] --> Gate[Throttling] --> Slots[Bulkhead ghi] --> TX[Giao dịch hiện có] --> DB
    S --> I[4. Điều chỉnh và lịch sử kho] --> IR[Đọc theo mã và theo trang] --> DB
    S --> Live[Health kiểm tra tiến trình]
    S --> Ready[2. Readiness] --> Probe[Truy vấn nhẹ có giới hạn] --> DB
```

Sơ đồ chỉ mô tả các luồng bị tác động. Các nhánh dùng chung MySQL. Ngắt mạch của danh mục chỉ áp dụng cho thao tác đọc công khai. Kiểm tra readiness đi trực tiếp tới MySQL. Bộ giới hạn ghi chỉ áp dụng cho hai POST đã chỉ định. Sửa sản phẩm, hủy đơn, đăng nhập, đọc đơn và quản trị kho không đi qua bộ giới hạn này.

### Liên hệ kiến thức trong bài giảng

| Tài liệu và trang PDF | Quyết định áp dụng | Đánh đổi cần báo cáo |
| --- | --- | --- |
| `5-Designing Architecture.pdf` tr. 3–4, 9–16, 21–29 | Chọn mục tiêu chất lượng, dựng kịch bản, thiết kế, kiểm chứng và đánh giá lại | Ghi giả thuyết trước khi xem kết quả |
| `3-Kieu kien truc.pdf` tr. 3–7 và `3.1-Persistence-Layer.pdf` tr. 2–10 | Giữ các lớp và Repository, Data Mapper, Unit of Work | Tránh thêm một lớp chỉ chuyển tiếp lời gọi |
| `DB - Design pattern.pdf` tr. 3–7 | Tách trách nhiệm đọc và ghi ở mức logic, dùng chung MySQL | Thêm truy vấn và ánh xạ riêng, tránh chi phí đồng bộ hai DB |
| `Thiết kế cho độ tin cậy - Design pattern.pdf` tr. 6–17 | Circuit Breaker, Health Endpoint Monitoring, Bulkhead | Phải chọn ngưỡng, có thể tạm từ chối thao tác và tốn thêm truy vấn kiểm tra |
| `Thiết kế cho hiệu năng & chịu tải - Design pattern.pdf` tr. 6–7, 11, 19 | Throttling phía nhận | Giảm thời gian chờ nhưng có thể giảm số khách đặt được hàng |
| `2-Quality%20Attributes-v2.5.pdf` tr. 9–11, 22–24 | Theo dõi lỗi, giảm phụ thuộc và chi phí đọc ghi | Đánh giá cả tính đúng, tài nguyên và thời gian phản hồi |

Phạm vi chính dừng ở bốn thay đổi trên. Tách microservice, DB đọc riêng, hàng đợi bất đồng bộ, thay đổi trạng thái đơn, thêm khóa chống gửi lặp hay thay quy tắc cập nhật sản phẩm sẽ làm thay đổi thêm nhiều yếu tố thí nghiệm. Ghi những đề xuất đó vào phần giới hạn nếu có bằng chứng. Tên pattern dùng theo slide. Các ngưỡng, cách đặt đường dẫn và thư viện cụ thể là quyết định triển khai của nhóm.

## 4. Hợp đồng bắt buộc khi tích hợp

1. **Phân lớp.** Duy trì [ArchitectureTest](src/test/java/vn/edu/sales/ArchitectureTest.java). Tầng application chỉ dùng Java, domain và hợp đồng ứng dụng. Spring, SQL, JPA và JDBC ở các lớp bên ngoài. Dùng khai báo package thực tế vì thư mục `services` hiện chứa cả package `service` và `services`.
2. **Quyền.** Public xem sản phẩm đang hoạt động. CUSTOMER chỉ đọc đơn của mình, đặt và checkout bằng tài khoản hợp lệ. ADMIN quản lý kho và xem đơn toàn hệ thống. Giữ kiểm tra quyền trước khi tính hạn mức. Không ghi JWT, mật khẩu, dữ liệu người nhận hoặc chuỗi kết nối vào kết quả công khai.
3. **Đơn và kho.** Giữ giá tại thời điểm đặt, số lượng dương, trạng thái `PENDING → CONFIRMED → SHIPPING → COMPLETED` và quy tắc hủy hiện hành. Không cho tồn âm. Mỗi dòng đơn có một biến động SALE. Hủy hợp lệ hoàn đúng một lần bằng SALE_REVERSAL. Lỗi ghi giữa chừng phải rollback cả nghiệp vụ. Giỏ chỉ được dọn khi checkout thành công.
4. **Giao tiếp.** Giữ trường, kiểu, mã HTTP và phân quyền Pha 1 trừ các bổ sung ở bảng dưới. Lỗi dùng [ApiError](src/main/java/vn/edu/sales/api/system/common/ApiError.java) gồm `timestamp, status, code, message, path, fields`. Cho phép `fields=null`. Readiness có hợp đồng tối giản riêng.
5. **Cơ sở dữ liệu.** Giữ Flyway V1/V2 và schema H2. Tận dụng khóa và chỉ mục đang có. Mọi đề xuất thay đổi schema cần có số đo giải thích, migration mới, kiểm tra trên DB trống và DB Pha 1 đã có dữ liệu. Đặc tả chính không yêu cầu migration mới.

| Chủ sở hữu | Thay đổi công khai | Giữ tương thích |
| --- | --- | --- |
| 1 | Bốn GET danh sách đơn đổi cách lấy dữ liệu | Giữ JSON, sắp xếp, phân trang, bộ lọc và quyền |
| 2 | Thêm `GET /api/health/ready`. GET danh mục có thể trả `503 CATALOG_UNAVAILABLE` hoặc `503 CATALOG_CIRCUIT_OPEN` | Giữ `GET /api/health` và các lỗi nghiệp vụ |
| 3 | Hai POST tạo đơn và checkout có thể trả `429 ORDER_RATE_EXCEEDED` hoặc `503 ORDER_CAPACITY_EXCEEDED`, có `Retry-After` | Request bị từ chối chưa vào transaction. Không tự gửi lại POST khi chưa biết kết quả |
| 4 | Thêm `GET /api/admin/products/{productId}/inventory/page` | GET lịch sử cũ vẫn trả mảng. POST điều chỉnh vẫn trả phiếu vừa tạo |

## 5. Kế hoạch làm việc độc lập

Mỗi người tách nhánh từ cùng một commit chứa tài liệu này và code A. Ghi lại `git rev-parse HEAD` trước khi triển khai. Đối chứng luôn checkout đúng SHA A trong mục 2. Từng nhánh phải build và chạy với ba phần còn lại ở trạng thái Pha 1. Không lấy thay đổi của người khác làm điều kiện để bắt đầu đo.

| Mốc | Người 1 | Người 2 | Người 3 | Người 4 |
| --- | --- | --- | --- | --- |
| Ngày 1–2 | Sinh đơn nhiều dòng, đo số SQL A | Dựng ca mất DB riêng, ghi mốc thời gian | Đo tải cùng SKU và nhiều SKU, xác nhận số kết nối | Sinh lịch sử có thể đối soát, đo số dòng A |
| Ngày 3–5 | Luồng đọc theo lô và kiểm tra phân quyền | Ngắt mạch, kiểm tra sống và sẵn sàng | Giới hạn tốc độ và số thao tác đang chạy | Tra phiếu theo mã, thêm API đọc theo trang |
| Ngày 6–7 | Test so khớp JSON, biên phân trang | Test chuyển trạng thái và phục hồi | Test bốn cấu hình, đảm bảo trả suất | Test rollback, nhập kho đồng thời với mua |
| Ngày 8 | Chốt SHA B1, chạy đối chứng | Chốt SHA B2, chạy đối chứng | Chốt SHA B3, chạy đối chứng | Chốt SHA B4, chạy đối chứng |
| Ngày 9–10 | Tổng hợp bảng và ghép tài liệu | Rà OpenAPI và mã lỗi trên C | Điều phối lượt đo chung, lưu cấu hình | Kiểm kê DB sau tích hợp, rà CSV |
| Tuần 3 dự phòng | Đo lại ca dao động lớn | Lặp thí nghiệm sự cố | Kiểm chứng ngưỡng trên dữ liệu mới | Kiểm tra bộ dữ liệu lớn và diễn tập demo |

**Tránh xung đột.** Người 1 giữ luồng đọc đơn. Người 2 giữ danh mục công khai, readiness và quy tắc cấp quyền của endpoint mới. Người 3 đặt bộ giới hạn ở tầng web sau xác thực và phân quyền. Người 4 giữ API, service và adapter kho. Mỗi người dùng lớp cấu hình riêng. Nếu cần chung thư viện, chốt phiên bản trong `pom.xml` một lần hoặc dùng các dependency tối thiểu theo từng nhánh và hợp nhất khi ghép. Không sửa chung file cấu hình chỉ để lưu thông số một lần đo.

**Tích hợp.** Mỗi nhánh gửi PR có test, số đo và ghi chú hợp đồng API. Tạo `phase2/integration` từ mốc tài liệu, lần lượt ghép B1, B4, B2, B3 và chạy hồi quy sau từng bước. Mỗi người chịu trách nhiệm sửa lỗi thuộc phạm vi mình. Người 2 xuất lại [OpenAPI](docs/openapi.json) một lần sau khi ghép và kiểm tra mã lỗi mới. Ghi SHA C, chạy toàn bộ ca giao thoa trước khi kết luận. Nếu sửa C, ghi SHA mới và đo lại những ca bị ảnh hưởng.

## 6. Điều kiện hoàn thành

- [ ] Từng người nộp mô tả vấn đề, sơ đồ trước và sau, lựa chọn và đánh đổi, code, kiểm thử tự động, lệnh tái lập, dữ liệu thô đã làm sạch, biểu đồ và kết luận.
- [ ] A, B1–B4 và C xác định được bằng SHA. JUnit, ArchUnit, kiểm thử Python, Docker MySQL và các ca nghiệp vụ liên quan đều có kết quả, gồm cả số ca bị bỏ qua.
- [ ] Hợp đồng HTTP và dữ liệu phải đúng. Mục tiêu hiệu năng nào chưa đạt được ghi rõ, kèm số đo và giả thuyết giải thích. Không loại lượt xấu để đạt mục tiêu.
- [ ] Chạy đối chứng chính trên cùng Kaggle CPU, lưu phiên bản môi trường, lịch tải và thông số cấu hình. Phân biệt kết quả cục bộ, dữ liệu Pha 1 có sẵn và kết quả đo lại.
- [ ] Cả nhóm trình bày được một trường hợp cải thiện, chi phí phát sinh và một giới hạn còn tồn tại của từng quyết định. Có bản demo dự phòng từ dữ liệu đã lưu.
