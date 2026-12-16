# Pha 2 · Kiến trúc hệ thống bán hàng một cửa hàng

Nhóm giữ kiến trúc ba tầng của Pha 1 và cải tiến bốn luồng xử lý. Mỗi thí nghiệm chạy lại bản A và phiên bản thay đổi riêng trên cùng cấu hình Kaggle CPU. Các ca kiểm thử tích hợp kiểm tra quyền truy cập, tính nhất quán giữa đơn và kho, thu hồi tài nguyên và khả năng phục hồi.

[Tổng quan](README_PHA2.md) · [Quy trình đo](docs/phase2/05-evaluation.md) · [Kết quả](docs/phase2/07-results.md) · [Kiểm thử chức năng](docs/phase2/08-integration-checklist.md)

## 1. Phạm vi và phân công

| Phụ trách | Thay đổi | Chỉ số đánh giá |
|---|---|---|
| Thái · B1 | [CQRS cho danh sách đơn](docs/phase2/01-order-query.md) | Số truy vấn mỗi trang, p95 đọc đơn và thông lượng |
| Tú · B2 | [Ngắt mạch và giám sát MySQL](docs/phase2/02-reliability.md) | Thời gian phát hiện và phục hồi, số lượt gọi tầng dữ liệu khi mất kết nối |
| Mạnh · B3 | [Hạn tốc và giới hạn đồng thời](docs/phase2/03-load-management.md) | Đơn ghi thành công mỗi giây, p95 xem hàng, tỷ lệ từ chối và hết thời gian |
| Huy · B4 | [Điều chỉnh kho và đọc lịch sử](docs/phase2/04-inventory.md) | Số dòng trả về khi tìm phiếu, p95 điều chỉnh theo kích thước lịch sử |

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

### Sau khi tích hợp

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

Phạm vi chính dừng ở bốn thay đổi trên. Tách microservice, DB đọc riêng, hàng đợi bất đồng bộ, thay đổi trạng thái đơn, thêm khóa chống gửi lặp hay thay quy tắc cập nhật sản phẩm sẽ làm thay đổi thêm nhiều yếu tố thí nghiệm. Ghi những đề xuất đó vào phần giới hạn nếu có bằng chứng. Các ngưỡng, cách đặt đường dẫn và thư viện cụ thể là quyết định triển khai của nhóm.

## 4. Hợp đồng bắt buộc khi tích hợp

1. **Phân lớp.** Duy trì [ArchitectureTest](src/test/java/vn/edu/sales/ArchitectureTest.java). Tầng application chỉ dùng Java, domain và hợp đồng ứng dụng. Spring, SQL, JPA và JDBC ở các lớp bên ngoài. Dùng khai báo package thực tế vì thư mục `services` hiện chứa cả package `service` và `services`.
2. **Quyền.** Public xem sản phẩm đang hoạt động. CUSTOMER chỉ đọc đơn của mình, đặt và checkout bằng tài khoản hợp lệ. ADMIN quản lý kho và xem đơn toàn hệ thống. Giữ kiểm tra quyền trước khi tính hạn mức. Không ghi JWT, mật khẩu, dữ liệu người nhận hoặc chuỗi kết nối vào kết quả công khai.
3. **Đơn và kho.** Giữ giá tại thời điểm đặt, số lượng dương, trạng thái `PENDING → CONFIRMED → SHIPPING → COMPLETED` và quy tắc hủy hiện hành. Không cho tồn âm. Mỗi dòng đơn có một biến động SALE. Hủy hợp lệ hoàn đúng một lần bằng SALE_REVERSAL. Lỗi ghi giữa chừng phải rollback cả nghiệp vụ. Giỏ chỉ được dọn khi checkout thành công.
4. **Giao tiếp.** Giữ trường, kiểu, mã HTTP và phân quyền Pha 1 trừ các bổ sung ở bảng dưới. Lỗi dùng [ApiError](src/main/java/vn/edu/sales/api/system/common/ApiError.java) gồm `timestamp, status, code, message, path, fields`. Cho phép `fields=null`. Readiness có hợp đồng tối giản riêng.
5. **Cơ sở dữ liệu.** Giữ Flyway V1/V2 và schema H2. Tận dụng khóa và chỉ mục đang có. Mọi đề xuất thay đổi schema cần có số đo giải thích, migration mới, kiểm tra trên DB trống và DB Pha 1 đã có dữ liệu. Đặc tả chính không yêu cầu migration mới.

| Phụ trách | Thay đổi công khai | Giữ tương thích |
| --- | --- | --- |
| Thái | Bốn GET danh sách đơn đổi cách lấy dữ liệu | Giữ JSON, sắp xếp, phân trang, bộ lọc và quyền |
| Tú | Thêm `GET /api/health/ready`. GET danh mục có thể trả `503 CATALOG_UNAVAILABLE` hoặc `503 CATALOG_CIRCUIT_OPEN` | Giữ `GET /api/health` và các lỗi nghiệp vụ |
| Mạnh | Hai POST tạo đơn và checkout có thể trả `429 ORDER_RATE_EXCEEDED` hoặc `503 ORDER_CAPACITY_EXCEEDED`, có `Retry-After` | Request bị từ chối chưa vào transaction. Không tự gửi lại POST khi chưa biết kết quả |
| Huy | Thêm `GET /api/admin/products/{productId}/inventory/page` | GET lịch sử cũ vẫn trả mảng. POST điều chỉnh vẫn trả phiếu vừa tạo |
