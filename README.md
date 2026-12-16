# Single Store Service · Hệ thống bán hàng một cửa hàng

Backend REST cho khách mua hàng và nhân viên quản lý sản phẩm, đơn hàng, tồn kho. Ứng dụng Spring Boot trao đổi JSON, xác thực bằng JWT và lưu dữ liệu trên MySQL. Có thể chạy nhanh bằng H2 hoặc khởi động API cùng MySQL bằng Docker Compose.

[Đặc tả nghiệp vụ](https://docs.google.com/document/d/1xJSMMyIZH-bQcznc303Pgg2bISfpnnQMS04c3AmLzeQ/edit?tab=t.0#heading=h.bu5gafmtg044) · [OpenAPI](docs/openapi.json) · [Cài đặt](#7-cài-đặt-và-chạy) · [Kiểm thử](#9-kiểm-thử-và-xử-lý-lỗi)

## Pha 2 · Bốn quyết định kiến trúc

Pha 1 đã xử lý được quy trình mua hàng. Khi cửa hàng đông khách, dữ liệu tích lũy hoặc MySQL gặp sự cố, mỗi tác vụ gặp một vấn đề riêng. Nhóm chạy lại Pha 1 (A, `c500925`) để so sánh với từng thay đổi độc lập trên Kaggle CPU.

| Phụ trách | Vấn đề và cách xử lý | Kết quả chính | Chi phí hoặc giới hạn |
|---|---|---|---|
| Thái · [B1](performance/phase2/order-query/HANDOFF.md) | Trang 100 đơn cần 102 truy vấn dữ liệu đơn. Tách luồng đọc theo CQRS, lấy cả trang trong 2 truy vấn | p95 trang quản trị trên 100.000 đơn giảm từ 2.135 xuống 972 ms (**54,48%**) | Trang 100 đơn của khách có hai lượt chậm và một yêu cầu hết thời gian |
| Tú · [B2](docs/phase2/02-reliability-report.md) | Tách kiểm tra tiến trình và khả năng truy cập MySQL, ngắt mạch đọc danh mục khi mất kết nối | Số lượt gọi tầng dữ liệu khi sự cố giảm từ 315 xuống 15 (**95,24%**) | Sau khi MySQL sẵn sàng, xem hàng ổn định chậm hơn A 8,689 giây |
| Mạnh · [B3](performance/phase2/results/kaggle-l-20261216T034033Z/README.md) | Hạn tốc và giới hạn số yêu cầu đặt hàng đồng thời để giảm cạnh tranh kết nối | 15 khách tranh một mã, p95 xem hàng từ 141,816 ms ở A xuống 28,935 ms khi bật cả hai | Đơn/giây giảm từ 51,14 xuống 41,14. Nhóm chọn tắt cả hai mặc định |
| Huy · [B4](performance/phase2/inventory/RESULTS.md) | Tìm một phiếu theo mã tham chiếu thay cho tải toàn bộ lịch sử kho | Với 100.000 phiếu, p95 điều chỉnh giảm từ 634,32 xuống 36,87 ms (**94,19%**) | Ở 1.000 phiếu, p95 tăng 5,29%. Trang lịch sử sâu vẫn tốn chi phí |

**Cách đọc** · p95 là mốc thời gian mà khoảng 95% yêu cầu trong nhóm đo hoàn tất. Mỗi dòng tóm tắt ba lượt cho mỗi điều kiện. Môi trường có CPU Intel Xeon 2,20 GHz, 4 luồng và giới hạn RAM 30 GiB. Chỉ so sánh các phiên bản trong cùng kịch bản.

**Phạm vi** · Nhóm công bố bốn đối chứng A/B. Bản tích hợp C tại `bef5759` có [kiểm thử chức năng](performance/phase2/results/local-c-bef5759/README.md) và [12 lượt chạy thử](performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/README.md) với cấu hình cũ. Nhóm chưa đo chính thức hiệu năng toàn hệ thống sau khi ghép. Các tỷ lệ trong bảng không cộng được thành mức cải thiện chung.

[Phân công và đặc tả](PHA2_SPEC.md) · [Quy trình đo](docs/phase2/05-evaluation.md) · [Bảng đối chứng và dữ liệu](docs/phase2/07-results.md) · [Kiểm tra nghiệm thu](docs/phase2/08-integration-checklist.md) · [Bài đo ban đầu của Pha 1](performance/REPORT.md)

## 1. Bài toán và phạm vi
- Dịch vụ REST phục vụ website bán hàng, từ đăng ký tài khoản và chọn sản phẩm đến theo dõi đơn hàng.
- Cửa hàng cần công bố sản phẩm, tiếp nhận đơn của khách, kiểm soát tồn kho và theo dõi trạng thái đơn.
- Phạm vi chỉ một cửa hàng và một nguồn tồn kho cho mỗi sản phẩm. Đơn lưu thông tin người nhận tại thời điểm mua.

| Tác nhân | Chức năng |
| --- | --- |
| Public | Xem/tìm sản phẩm `ACTIVE`, đăng ký và đăng nhập |
| CUSTOMER | Xem tài khoản, đổi mật khẩu, giỏ hàng, đặt/xem/tìm đơn của mình, hủy `PENDING` |
| ADMIN | Đổi mật khẩu, quản lý sản phẩm/kho, xem đơn toàn hệ thống và đổi trạng thái |

## 2. Nghiệp vụ
### 2.1. Nghiệp vụ quản lý định danh và tài khoản
- Khách hàng: Đăng ký tài khoản mới, đăng nhập nhận JWT Token, tra cứu thông tin cá nhân (`/api/users/me`), đổi mật khẩu với các ràng buộc về độ an toàn.
- Phân quyền:
  * `PUBLIC`:  Xem thông tin sản phẩm, đăng ký, đăng nhập, kiểm tra hệ thống chạy thành công.
  * `CUSTOMER`: Quản lý giỏ hàng cá nhân, đặt hàng, tra cứu lịch sử đơn hàng, hủy đơn hàng cá nhân.
  * `ADMIN`: Quản trị danh mục sản phẩm, quản trị kho hàng, điều chỉnh số lượng tồn kho, quản lý và cập nhật trạng thái đơn hàng toàn hệ thống.
### 2.2. Nghiệp vụ quản lý sản phẩm và tồn kho
- Danh mục sản phẩm:
  * Tra cứu, tìm kiếm sản phẩm theo từ khóa, xem chi tiết sản phẩm và trạng thái kinh doanh (`ACTIVE`, `INACTIVE`).
  * Admin thực hiện thêm mới, cập nhật thông tin sản phẩm, cập nhật nhanh số lượng hàng tồn hoặc xóa sản phẩm.
- Quản trị kho:
  * Theo dõi chính xác lượng tồn kho của từng sản phẩm.
  * Ghi lại chi tiết lịch sử xuất/nhập/điều chỉnh kho (loại giao dịch SALE, ADJUSTMENT, ghi chú, người thực hiện, thời gian, số lượng thay đổi).
### 2.3. Nghiệp vụ giỏ hàng
- Giỏ hàng gắn liền với từng khách hàng đăng nhập. 
- Thêm mới sản phẩm vào giỏ, cập nhật số lượng, xóa từng món hoặc xóa toàn bộ giỏ. 
- Thanh toán nhanh: Chuyển toàn bộ các mặt hàng hợp lệ trong giỏ hàng thành đơn hàng chính thức. 
### 2.4. Nghiệp vụ đặt hàng và xử lý đơn hàng
- Tạo đơn hàng:
  * Hỗ trợ tạo đơn trực tiếp hoặc tạo đơn từ giỏ hàng.
  * Kiểm tra tính khả dụng của sản phẩm và lượng tồn kho thực tế trước khi xác nhận đơn.
- Theo dõi và tìm kiếm đơn hàng:
  * Khách hàng: Xem chi tiết đơn hàng, danh sách các đơn hàng đã đặt, tìm kiếm theo mã đơn hoặc trạng thái đơn hàng (PENDING, CONFIRMED, SHIPPING, COMPLETED, CANCELLED).
  * Khách hàng được quyền tự hủy đơn nếu đơn vẫn ở trạng thái `PENDING`.
- Quản lý đơn hàng phía Admin: Quản trị viên duyệt và cập nhật tuần tự các trạng thái của đơn hàng từ lúc tiếp nhận đến khi giao hàng thành công hoặc hủy đơn.

## 3. Công nghệ sử dụng
| Thành phần | Lựa chọn |
| :--- | :--- |
| Ngôn ngữ | Java 21 |
| Framework | Spring Boot 3.5, Spring Security |
| Truy cập dữ liệu | Spring Data JPA/Hibernate kết hợp Spring JDBC |
| Cơ sở dữ liệu | MySQL 8.4 khi chạy Docker, H2 trong bộ nhớ khi chạy mặc định. |
| Build | Maven Wrapper |
| Đóng gói | Docker, Docker Compose |

## 4. Kiến trúc

Ứng dụng có ba tầng. API nhận yêu cầu, xác thực và kiểm tra quyền. Tầng nghiệp vụ áp dụng quy tắc bán hàng và gọi các giao diện lưu trữ. Tầng truy cập dữ liệu hiện thực các giao diện bằng JPA hoặc JDBC. [Kiểm thử ArchUnit](src/test/java/vn/edu/sales/ArchitectureTest.java) kiểm tra các ràng buộc phụ thuộc.

```mermaid
flowchart TB
    API["REST API và Spring Security"] --> Q["B1 · Đọc trang đơn theo quyền"]
    API --> P["B2 · Tra cứu danh mục"]
    API --> F{"B3 · Nhận yêu cầu đặt hàng?"}
    API --> I["B4 · Điều chỉnh kho"]
    F -->|Có| O["Tạo đơn, trừ kho, ghi phiếu"]
    F -->|Hết hạn mức hoặc suất| E["429 hoặc 503 kèm Retry-After"]
    Q --> QR["OrderPageReader · Chọn trang rồi ghép dòng hàng"]
    P --> CB{"Mạch cho phép đọc?"}
    CB -->|Có| PR["Kho dữ liệu sản phẩm"]
    CB -->|Tạm ngừng| U["503 kèm Retry-After"]
    O --> W["Giao dịch bán hàng"]
    I --> IR["InventoryStore · Tìm phiếu theo mã"]
    QR --> DB[("MySQL dùng chung")]
    PR --> DB
    W --> DB
    IR --> DB
    H["Kiểm tra sẵn sàng"] -->|SELECT 1| DB
```

Trong một giao dịch bán hàng, hệ thống tạo đơn, trừ tồn và ghi phiếu bán. Khi thanh toán giỏ hàng, hệ thống còn xóa giỏ trong giao dịch đó. Lỗi ghi phiếu khiến giao dịch hoàn tác. Tên và giá sản phẩm tại thời điểm mua được lưu trong đơn. Khi hủy đơn hợp lệ, hệ thống hoàn tồn và lưu biến động kho.

- Đơn đi theo `PENDING → CONFIRMED → SHIPPING → COMPLETED`. Đơn hủy có trạng thái `CANCELLED`.
- Sản phẩm bị xóa chuyển sang trạng thái `INACTIVE`.
- B1 và B4 giảm lượng dữ liệu cần đọc. B2 và B3 có thể trả lỗi sớm, vì vậy đánh giá cả thời gian chờ và số thao tác thành công.

## 5. Sơ đồ ER
![Sơ đồ quan hệ dữ liệu](images/ER.png)

## 6. API

### Tình trạng dịch vụ và danh mục công khai

| Phép kiểm tra | Kết quả |
| --- | --- |
| `GET /api/health` | Kiểm tra tiến trình, giữ nguyên healthcheck của Docker |
| `GET /api/health/ready` | Thử `SELECT 1` trên pool ứng dụng. Trả 200 với `{"status":"UP"}` hoặc 503 với `{"status":"DOWN"}` |
| Ba GET sản phẩm bên dưới | Lỗi kết nối trả 503 `CATALOG_UNAVAILABLE`. Mạch từ chối trả 503 `CATALOG_CIRCUIT_OPEN`. Cả hai có `Retry-After` theo giây |

Truyền các biến sau cho JAR hoặc Compose. Đây là mặc định của nhánh B2. Giao dịch đơn hàng, checkout và điều chỉnh kho giữ đường truy cập cũ.

| Biến | Mặc định | Tác dụng |
| --- | ---: | --- |
| `DB_PROBE_TIMEOUT_MS` | 1500 | Thời gian chờ tối đa của readiness tính bằng ms |
| `CATALOG_WINDOW` | 20 | Số kết quả gần nhất được xét |
| `CATALOG_MIN_CALLS` | 10 | Số mẫu tối thiểu trước khi đánh giá |
| `CATALOG_FAILURE_PERCENT` | 50 | Tỷ lệ lỗi hạ tầng để mở mạch, tính bằng % |
| `CATALOG_OPEN_SECONDS` | 10 | Thời gian chờ trước khi thử lại |
| `CATALOG_HALF_OPEN_CALLS` | 3 | Số lượt thử tối đa, cần đủ số lượt thành công để đóng mạch |

[Báo cáo B2 và biểu đồ phục hồi](docs/phase2/02-reliability-report.md) · [Cách chạy thử MySQL riêng](performance/phase2/reliability/README.md)

### 6.1. Tài khoản và sản phẩm
| Method | Đường dẫn | Quyền | Mục đích |
| :--- | :--- | :--- | :--- |
| POST | `/api/auth/register` | Public | Đăng ký tài khoản người dùng mới |
| POST | `/api/auth/login` | Public | Đăng nhập hệ thống bằng email và mật khẩu, trả về JWT Access Token |
| GET | `/api/users/me` | authenticated | Lấy thông tin cá nhân của tài khoản đang đăng nhập (id, email, họ tên, danh sách roles) |
| POST | `/api/users/me/password` | authenticated | Đổi mật khẩu cá nhân |
| GET | `/api/products` | public | Lấy danh sách sản phẩm có phân trang |
| GET | `/api/products/search` | public | Tìm kiếm sản phẩm theo từ khoá kết hợp phân trang |
| GET | `/api/products/{id}` | public | Lấy chi tiết thông tin của 1 sản phẩm theo ID |
| POST | `/api/products` | ADMIN | Tạo mới 1 sản phẩm (SKU, tên, mô tả, giá, tồn kho) |
| PUT | `/api/products/{id}` | ADMIN | Cập nhật toàn bộ thông tin sản phẩm (tên, mô tả, giá, số lượng tồn) |
| PATCH | `/api/products/{id}/stock` | ADMIN | Cập nhật nhanh số lượng tồn kho của sản phẩm |
| DELETE | `/api/products/{id}` | ADMIN | Xoá 1 sản phẩm |

### 6.2. Giỏ hàng, đơn hàng và kho
| Method | Đường dẫn | Quyền | Mục đích |
| :--- | :--- | :--- | :--- |
| GET | `/api/cart` | CUSTOMER | Lấy danh sách các sản phẩm và số lượng hiện có trong giỏ hàng của user đăng nhập |
| PUT | `/api/cart/items/{productId}` | CUSTOMER | Thêm sản phẩm vào giỏ hoặc cập nhật số lượng 1 sản phẩm trong giỏ |
| DELETE | `/api/cart/items/{productId}` | CUSTOMER | Xoá 1 sản phẩm cụ thể ra khỏi giỏ hàng |
| DELETE | `/api/cart` | CUSTOMER | Xoá sạch toàn bộ sản phẩm trong giỏ hàng |
| POST | `/api/cart/checkout` | CUSTOMER | Đặt hàng nhanh từ toàn bộ các mặt hàng đang có trong giỏ ( tự động tạo đơn hàng và làm trống giỏ ) |
| POST | `/api/orders` | CUSTOMER | Tạo đơn hàng trực tiếp bằng cách truyền danh sách sản phẩm và địa chỉ đặt hàng |
| GET | `/api/orders/me` | CUSTOMER | Lấy danh sách lịch sử đơn hàng của chính tài khoản đang đăng nhập |
| GET | `/api/orders/me/search` | CUSTOMER | Tìm kiếm / lọc đơn hàng của chính user theo mã hàng hoặc trạng thái |
| GET | `/api/orders/{id}` | CUSTOMER | Xem chi tiết thông tin đơn hàng cụ thể thuộc quyền sở hữu của user |
| PATCH | `/api/orders/{id}/cancel` | CUSTOMER | Huỷ đơn hàng của chính mình (chỉ cho phép khi đơn ở trạng thái hợp lệ để huỷ) |
| GET | `/api/admin/orders` | ADMIN | Lấy toàn bộ đơn hàng của tất cả khách hàng trong hệ thống (hỗ trợ lọc theo trạng thái và phân trang) |
| GET | `/api/admin/orders/search` | ADMIN | tìm kiếm đơn hàng toàn hệ thống theo mã đơn hoặc trạng thái |
| GET | `/api/admin/orders/{id}` | ADMIN | Xem chi tiết thông tin bất kì đơn hàng nào theo ID |
| PATCH | `/api/admin/orders/{id}/status` | ADMIN | Cập nhật tiến trình trạng thái đơn hàng (CONFIRMED, SHIPPING, COMPLETED, CANCELLED) |
| GET | `/api/admin/products/{productId}/inventory` | ADMIN | Xem lịch sử biến động / xuất nhập tồn kho của 1 sản phẩm cụ thể |
| GET | `/api/admin/products/{productId}/inventory/page?page=0&size=20` | ADMIN | Xem lịch sử kho theo trang, tối đa 100 phiếu mỗi trang |
| POST | `/api/admin/products/{productId}/inventory/adjustments` | ADMIN | Tạo phiếu điều chỉnh số lượng tồn kho ( tăng / giảm số lượng và ghi chú lý do ) |

Khi bật giới hạn, `POST /api/orders` và `POST /api/cart/checkout` dùng chung hạn mức và suất ghi.
Cả hai có thể trả `ApiError` trước khi bắt đầu giao dịch, nên yêu cầu bị từ chối chưa tạo đơn, trừ kho hay xóa giỏ.

| Phản hồi | Điều kiện | `Retry-After` |
| --- | --- | --- |
| `429 ORDER_RATE_EXCEEDED` | Bật `ORDER_THROTTLE_ENABLED` và hết lượt đặt đơn | Số giây đến lượt kế tiếp, làm tròn lên, tối thiểu 1 |
| `503 ORDER_CAPACITY_EXCEEDED` | Bật `ORDER_BULKHEAD_ENABLED` và hết suất ghi | 1 giây |

Hai giới hạn mặc định đều tắt. Nếu POST bị timeout, hãy kiểm tra lịch sử đơn trước khi gửi lại để tránh tạo đơn trùng.

## 7. Cài đặt và chạy

PowerShell tại thư mục có `pom.xml` và `compose.yaml`.
Cần Git; JDK 21 nếu chạy Maven; Docker Desktop Linux Engine nếu chạy MySQL.
Python khi cần chạy các kiểm thử ngoài.

```powershell
git clone https://github.com/Huy-hoc-it/store_ktpm_21.git
Set-Location store_ktpm_21
```

### Cách 1 H2 local

```powershell
.\mvnw.cmd -version
.\mvnw.cmd clean verify
.\mvnw.cmd spring-boot:run
```

Chờ log `Started`; mở [Swagger H2](http://localhost:18080/swagger-ui.html).
ADMIN local: `admin@example.com` / `Admin@123`. IntelliJ: chọn SDK/Maven Runner
JDK 21, Run `SalesServiceApplication`, không bật profile `mysql`.
H2 RAM mất dữ liệu khi JVM dừng. Linux dùng `bash mvnw`.

### Cách 2 Docker MySQL

Mở Docker Desktop, chờ Engine running. Tạo `.env` nếu chưa có:

```powershell
docker info --format '{{.ServerVersion}} {{.OSType}}'
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
notepad .env
```

Giữ `MYSQL_USER=single_store_team_user`; tự điền `MYSQL_PASSWORD`,
`MYSQL_ROOT_PASSWORD`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`.
ADMIN cần mật khẩu ít nhất 12 ký tự, đủ hoa/thường/số/ký tự đặc biệt, tối đa 72 byte UTF-8.
Tạo `JWT_SECRET` rồi copy kết quả Base64 vào `.env`:

```powershell
$jwtBytes = New-Object byte[] 48
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($jwtBytes)
[Convert]::ToBase64String($jwtBytes)
$rng.Dispose()
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 240
docker compose ps
```

Mặc định API `18081`, MySQL host `3309`; đổi `API_HOST_PORT`/`MYSQL_HOST_PORT`
nếu cổng bận rồi thay URL tương ứng. Mở [Swagger Docker](http://localhost:18081/swagger-ui.html).
ADMIN dùng tài khoản bootstrap, không dùng ADMIN seed H2. Bootstrap chỉ tạo ADMIN
khi `users` còn trống, nên đặt trước khi đăng ký CUSTOMER. Đổi `.env` không đổi mật khẩu
đã lưu trong database.

Workbench: Standard TCP/IP, host `127.0.0.1`, port `3309`, username/password theo
`MYSQL_USER`/`MYSQL_PASSWORD`, schema `single_store_team`. Không phải MySQL Windows
cổng `3306`; mật khẩu database cũng không phải mật khẩu đăng nhập API.

## 8. Dùng thử tính năng và xem đặc tả API

- File chuẩn OpenAPI: [docs/openapi.json](docs/openapi.json), có request/response,
  tham số, validation, JWT, quyền và lỗi cho đủ 30 thao tác API.
- Preview không gửi request: [docs/api-preview.html](docs/api-preview.html).
  Mở file HTML rồi chọn `openapi.json`.
  Hoặc mở [Swagger Editor](https://editor.swagger.io/) và import/dán JSON.
- Swagger của ứng dụng dùng để gọi API thật. JSON sinh từ app đang chạy:
  [H2](http://localhost:18080/v3/api-docs) / [Docker](http://localhost:18081/v3/api-docs).
  Đối chiếu lại khi thay API.
- Trong Swagger: `Try it out → Execute`. Login qua `POST /api/auth/login`, copy
  riêng `accessToken` vào `Authorize` (không thêm chữ Bearer); thay token khi đổi role.

Luồng demo trên database thử, dùng SKU/email mới và ID thực trả về:

1. ADMIN tạo sản phẩm bằng `POST /api/products` với
   `{"sku":"DEMO-001","name":"Demo","price":120000,"stockQuantity":10}`.
2. Public đăng ký `POST /api/auth/register` với
   `{"fullName":"Khách demo","email":"demo-001@example.test","password":"DemoCustomer@123"}`.
   Thay token trong Authorize bằng token CUSTOMER; `GET /api/users/me` để xác nhận.
3. CUSTOMER `POST /api/orders` với body sau; thay `productId=1` bằng ID thực:
   `{"recipientName":"Khách demo","recipientPhone":"0901234567","shippingAddress":"123 Demo","items":[{"productId":1,"quantity":2}]}`.
4. Mong đợi `201/PENDING`, tiền `240000`; `GET /api/products/{id}` thấy kho `10 → 8`.
   `PATCH /api/orders/{id}/cancel` không body trả `200/CANCELLED`, kho về `10`.
5. Thử giỏ: `PUT /api/cart/items/{productId}` với `{"quantity":2}`, rồi
   `POST /api/cart/checkout` với ba trường người nhận/điện thoại/địa chỉ như trên,
   không truyền `items`; mong đợi kho giảm và `GET /api/cart` trả giỏ rỗng.
   Thêm giỏ chưa giữ chỗ tồn kho; checkout không có bước thanh toán online.

Các thao tác sửa/xóa sản phẩm, điều chỉnh kho, đổi mật khẩu, tìm đơn và quản lý
trạng thái: xem nhóm tương ứng trong OpenAPI/Swagger. ADMIN không dùng API đặt đơn CUSTOMER.
Có thể chạy [demo đặt đơn](docs/order-demo.http) hoặc [demo giỏ](docs/checkout-demo.http)
bằng IntelliJ HTTP Client; dùng môi trường `h2` hoặc khai báo môi trường Docker riêng.

## 9. Kiểm thử và xử lý lỗi

```powershell
.\mvnw.cmd clean verify
python -m unittest discover -s scripts -p "test_*.py"
python -m unittest performance.test_report
python -m unittest discover -s performance/phase2/reliability
python -m unittest discover -s performance/phase2/integration
python scripts/verify_mysql.py --base-url http://localhost:18081
```

JUnit mặc định dùng H2; báo cáo ở `target/surefire-reports` và `target/failsafe-reports`.
Script Python cuối kiểm tra Docker MySQL đang chạy; không thay JUnit.
Có thể thêm `--exercise-orders`, `--exercise-cart` hoặc `--exercise-cart-concurrently`
để thử luồng thật: **tạo dữ liệu, trừ kho và giữ đơn/audit**, chỉ dùng DB demo.
### Tái lập thực nghiệm

Dùng cơ sở dữ liệu thử riêng cho các phép đo tạo đơn, thay đổi tồn và dừng MySQL. Xem [quy trình chung](docs/phase2/05-evaluation.md) trước khi chạy. Mỗi nhóm so sánh A với một phiên bản có thay đổi trong cùng điều kiện.

| Kịch bản | Cách chạy và kiểm tra |
|---|---|
| Tải hỗn hợp Pha 1 | [Notebook và hướng dẫn](performance/README.md) |
| B1 · Truy vấn đơn | [Cấu hình, dữ liệu và cách tái lập](performance/phase2/order-query/HANDOFF.md) |
| B2 · Khả năng phục hồi | [Thử trên MySQL riêng](performance/phase2/reliability/README.md) |
| B3 · Điều tiết đặt hàng | [Bộ phát tải và biến môi trường](performance/phase2/README.md). Đợt Kaggle dùng 47 quyền/giây, tích lũy 10 và 6 suất khi bật. Mặc định ứng dụng tắt cả hai giới hạn (L0) |
| B4 · Kho | [Test MySQL và notebook kho](performance/phase2/inventory/README.md) |
| C · Tích hợp | [Các ca chức năng](performance/phase2/results/local-c-bef5759/README.md) và [hướng dẫn đo mở rộng](performance/phase2/integration/README.md) |
