# Pha 2 · Cải tiến kiến trúc hệ thống bán hàng

[Đặc tả và phân công](PHA2_SPEC.md) · [Quy trình thực nghiệm](docs/phase2/05-evaluation.md) · [Bảng kết quả đầy đủ](docs/phase2/07-results.md) · [Kiểm thử tích hợp](docs/phase2/08-integration-checklist.md)

## 1. Tổng quan bài toán

Hệ thống phục vụ một cửa hàng có một nguồn tồn kho cho mỗi sản phẩm. Khách hàng xem sản phẩm, thêm vào giỏ, đặt mua và tra cứu đơn. Nhân viên xử lý đơn, nhập thêm hàng và kiểm tra lịch sử kho.

Giả sử cửa hàng còn 10 chiếc điện thoại. Một khách mua 2 chiếc đúng lúc nhân viên nhập thêm 5 chiếc. Nếu cả hai thao tác thành công, kho phải còn **13 chiếc**. Khách phải thấy đúng đơn của mình, còn nhân viên phải tra được một phiếu xuất 2 chiếc và một phiếu nhập 5 chiếc.

Pha 2 giữ kiến trúc ba tầng của [Pha 1](README.md). API nhận yêu cầu và kiểm tra quyền. Tầng nghiệp vụ quyết định đơn có hợp lệ hay không và số lượng tồn cần cập nhật. Tầng truy cập dữ liệu đọc, ghi vào MySQL. Việc tạo đơn, trừ tồn và ghi phiếu bán vẫn nằm trong một giao dịch để có thể hoàn tác cùng nhau khi gặp lỗi.

## 2. Các vấn đề cần cải tiến

[Bài đo Pha 1](performance/REPORT.md) cho mỗi khách ảo mua một sản phẩm riêng và nghỉ 1–3 giây giữa các thao tác. Nhóm xây dựng thêm bốn tình huống để đánh giá điều gì xảy ra khi dữ liệu tích lũy, nhiều người cùng mua một món hoặc cơ sở dữ liệu gặp sự cố.

| Người phụ trách | Tình huống cần giải quyết | Thuộc tính chất lượng | Giải pháp |
|---|---|---|---|
| Thái · B1 | Nhân viên phải chờ lâu khi mở một trang 100 đơn | Hiệu năng đọc | Tách luồng đọc đơn theo CQRS |
| Tú · B2 | Ứng dụng còn chạy nhưng khách không xem được sản phẩm khi MySQL mất kết nối | Độ tin cậy và khả năng phục hồi | Kiểm tra khả năng phục vụ và ngắt mạch |
| Mạnh · B3 | Nhiều giao dịch tranh mua cùng sản phẩm làm chậm cả người chỉ xem hàng | Khả năng chịu tải | Giới hạn tốc độ và số yêu cầu ghi đồng thời |
| Huy · B4 | Thời gian nhập kho tăng theo số phiếu cũ | Hiệu năng khi dữ liệu tăng | Tra cứu đúng phiếu vừa ghi và phân trang lịch sử |

**Cách đọc kết quả.** A là bản Pha 1 tại `c500925` được chạy lại cho từng bài. B1–B4 là các bản áp dụng riêng từng cải tiến. Các phép đo hiệu năng dùng Kaggle CPU với Intel Xeon 2,20 GHz, 4 luồng và giới hạn RAM 30 GiB. Nhóm so sánh trong từng kịch bản và lấy trung vị của ba lượt cho mỗi điều kiện. **p95** là mốc thời gian mà khoảng 95% yêu cầu trong nhóm đo đã hoàn tất.

### 2.1. Thái · Đọc danh sách đơn hàng

#### Vấn đề là gì?

Khi nhân viên mở một trang đơn, bản A đếm số đơn, lấy danh sách mã rồi truy vấn chi tiết từng đơn. Với 100 đơn, ứng dụng gửi 102 truy vấn dữ liệu đơn tới MySQL và phải chờ kết quả nhiều lần liên tiếp.

#### Nhóm đã làm gì?

Nhóm áp dụng **CQRS**, tách trách nhiệm đọc danh sách khỏi luồng tạo và cập nhật đơn. Hai luồng dùng chung MySQL. [Bộ đọc trang đơn](src/main/java/vn/edu/sales/infrastructure/persistence/order/JdbcOrderPageReader.java) thực hiện hai truy vấn cho trang có dữ liệu.

1. Đếm số đơn thỏa điều kiện, bao gồm quyền sở hữu khi khách xem lịch sử cá nhân.
2. Chọn đúng mã đơn thuộc trang rồi ghép tất cả mặt hàng của các đơn đó.

Chọn mã đơn trước khi ghép giúp một đơn có nhiều mặt hàng vẫn được tính là một đơn trên trang. Ứng dụng lấy đủ chi tiết trong một lần mà không phải truy vấn riêng từng đơn.

#### Kết quả thực nghiệm

Nhóm kiểm tra số truy vấn trên Docker. Trên Kaggle, 20 khách ảo đọc liên tục trong 60 giây từ bộ dữ liệu 100.000 đơn. p95 tính trên phản hồi thành công.

| Chỉ số | A | B1 | Thay đổi |
|---|---:|---:|---:|
| Truy vấn dữ liệu đơn cho trang 100 đơn | 102 | 2 | Bớt 100 truy vấn |
| p95 trang quản trị, 100 đơn | 2.135,036 ms | 971,949 ms | **Giảm 54,48%** |
| Yêu cầu quản trị thành công mỗi giây | 11,883 | 24,200 | Gấp 2,04 lần |
| p95 trang khách, 20 đơn | 901,815 ms | 375,229 ms | Giảm 58,39% |
| p95 trang khách, 100 đơn | 1.463,115 ms | 4.071,094 ms | Tăng 178,25% |

Trang quản trị đạt mục tiêu giảm ít nhất 30% p95. Trang khách 100 đơn có hai lượt chậm và một yêu cầu hết thời gian trên B1. Hai cặp đo bổ sung có giám sát JVM lại cho p95 giảm từ 1.529,21 xuống 476,44 ms. Nhóm giữ riêng hai đợt vì chưa xác định được nguyên nhân dao động.

[Đếm truy vấn trên A](performance/phase2/order-query/results/A.csv) · [Đếm truy vấn trên B1](performance/phase2/order-query/results/B1.csv) · [Ba cặp đo chính](performance/phase2/results/Q-20261214T190558Z-ee587e/comparison.csv) · [Hai cặp bổ sung](performance/phase2/results/Q-20261214T203454Z-81f9d7/comparison.csv)

### 2.2. Tú · Phát hiện và xử lý gián đoạn MySQL

#### Vấn đề là gì?

Khi MySQL mất kết nối, `/api/health` vẫn có thể báo ứng dụng đang chạy. Trong khi đó khách không xem được sản phẩm, còn mỗi yêu cầu mới vẫn cố truy cập dữ liệu và có thể phải chờ kết nối.

#### Nhóm đã làm gì?

Nhóm kết hợp hai cơ chế bảo vệ danh mục sản phẩm.

- **Health Endpoint Monitoring** bổ sung `/api/health/ready` để thử một truy vấn nhỏ tới MySQL trong thời gian giới hạn. Người vận hành có thể phân biệt tình trạng tiến trình với khả năng truy cập dữ liệu.
- **Circuit Breaker** theo dõi tối đa 20 lượt đọc gần nhất. Khi có ít nhất 10 mẫu và tỷ lệ lỗi kết nối đạt 50%, mạch mở trong 10 giây. Yêu cầu xem hàng nhận HTTP 503 và thời gian nên chờ trước khi thử lại. Sau đó mạch cho phép thử có giới hạn và đóng lại sau ba lần thành công.

#### Kết quả thực nghiệm

Nhóm gửi 10 yêu cầu xem hàng mỗi giây trong 120 giây, dừng MySQL ở giây 30 và khởi động lại ở giây 60. Một kết nối độc lập xác định lúc MySQL thực sự ngừng và sẵn sàng trở lại.

| Chỉ số | A | B2 | Đánh giá |
|---|---:|---:|---|
| Thời gian phát hiện mất MySQL | Chưa có phép kiểm này | 1,607 giây | Đạt ngưỡng 3 giây |
| Lượt gọi tầng dữ liệu danh mục trong cùng khoảng sự cố | 315 | 15 | **Giảm 95,24%** |
| Từ khi MySQL sẵn sàng đến 3 lần xem hàng đúng liên tiếp | 3,686 giây | 12,375 giây | Chậm hơn 8,689 giây |
| Tổng lượt xem đúng trên 3.600 yêu cầu mỗi bản | 2.568 | 2.281 | Ít hơn 287 lượt |

Khi mạch mở, phần lớn yêu cầu dừng trước tầng dữ liệu. Đổi lại, nếu MySQL hoạt động trở lại ngay sau khi mạch mở, khách vẫn phải chờ hết chu kỳ 10 giây. B2 phục hồi trong ngưỡng 15 giây của nhóm nhưng phục vụ được ít lượt xem hơn A trong bài thử này.

[Báo cáo B2](docs/phase2/02-reliability-report.md) · [Số liệu từng lượt](performance/phase2/results/kaggle-r-20261214T185919Z/comparison.csv) · [Diễn biến sự cố](performance/phase2/results/kaggle-r-20261214T185919Z/timeline-1.svg)

### 2.3. Mạnh · Giữ trang sản phẩm phản hồi được khi nhiều khách đặt hàng

#### Vấn đề là gì?

Khi nhiều khách mua cùng một sản phẩm, các giao dịch phải lần lượt cập nhật tồn kho để tránh bán vượt số lượng còn lại. Nếu nhiều giao dịch cùng giữ kết nối MySQL trong lúc chờ khóa, khách chỉ muốn xem hàng cũng có thể phải đợi.

#### Nhóm đã làm gì?

Nhóm thêm [bộ lọc nhận đơn](src/main/java/vn/edu/sales/api/system/order/OrderAdmissionFilter.java) sau bước phân quyền. Hai API `POST /api/orders` và `POST /api/cart/checkout` dùng chung giới hạn. Các yêu cầu xem hàng được miễn giới hạn này.

- **Throttling (T)** cấp 47 quyền nhận đơn mỗi giây, tích lũy tối đa 10 quyền. Khi hết quyền, hệ thống trả HTTP 429.
- **Bulkhead (B)** cho phép tối đa 6 yêu cầu ghi đang xử lý cùng lúc trên hệ thống có 10 kết nối MySQL. Khi hết suất, hệ thống trả HTTP 503 và giải phóng từng suất khi yêu cầu tương ứng kết thúc.

Cả hai phản hồi từ chối đều có `Retry-After` để hướng dẫn khách thử lại. Nhóm đo từng cơ chế riêng, khi tắt cả hai (L0) và khi bật cả hai (TB).

#### Kết quả thực nghiệm

Nhóm chạy 60 lượt chính với 5 cấu hình, 2 mức tải (10 và 15 khách), 2 cách phân bố (1 và 100 mã hàng) và 3 vòng. Mỗi lượt làm nóng 30 giây rồi đo 60 giây. Bảng dưới đây xét **15 khách liên tục đặt mua cùng một mã hàng**.

| Cấu hình | p95 xem hàng | Đơn ghi thành công/giây | Tỷ lệ yêu cầu đặt hàng bị giới hạn |
|---|---:|---:|---:|
| A · Pha 1 | 141,816 ms | 51,14 | 0,00% |
| L0 · Tắt cả hai | 135,946 ms | 52,39 | 0,00% |
| T · Chỉ hạn tốc | 147,313 ms | 46,50 | 88,67% |
| B · Chỉ giới hạn đồng thời | 31,929 ms | 40,37 | 95,11% |
| TB · Bật cả hai | 28,935 ms | 41,14 | 95,32% |

So với L0 trên cùng bản B3, TB giúp p95 xem hàng **giảm 78,72%**, đồng thời số đơn ghi được mỗi giây **giảm 21,48%**. Yêu cầu bị từ chối nhận phản hồi nhanh nên khách ảo có thể gửi nhiều yêu cầu mới. Tỷ lệ 95,32% tính trên số yêu cầu, không thể dùng để suy ra tỷ lệ khách bỏ mua.

Khi 15 khách mua phân tán trên 100 mã, L0 ghi 174,69 đơn/giây, còn TB ghi 46,84 đơn/giây. Các giao dịch ít tranh khóa hơn nên giới hạn 47 quyền/giây trở thành yếu tố cản trở. Nhóm chọn **L0 làm mặc định** vì cửa hàng ưu tiên số đơn hoàn tất và cả năm cấu hình đều đạt ngưỡng dịch vụ ở mức tải đã thử.

[Báo cáo và biểu đồ B3](performance/phase2/results/kaggle-l-20261216T034033Z/README.md) · [Bảng so sánh](performance/phase2/results/kaggle-l-20261216T034033Z/comparison.csv) · [Đối soát đơn và tồn kho](performance/phase2/results/kaggle-l-20261216T034033Z/audit.csv)

### 2.4. Huy · Điều chỉnh kho khi lịch sử giao dịch tăng

#### Vấn đề là gì?

Nhân viên nhập thêm 5 chiếc điện thoại và cần một phiếu xác nhận. Sau khi ghi phiếu, bản A tải toàn bộ lịch sử của sản phẩm về Java rồi tìm phiếu vừa tạo. Nếu sản phẩm đã có 100.000 phiếu, ứng dụng phải nhận 100.001 dòng để trả về một phiếu.

#### Nhóm đã làm gì?

Nhóm bổ sung `findByReference(productId, reference)` vào giao diện [InventoryStore](src/main/java/vn/edu/sales/application/port/out/InventoryStore.java). Tầng nghiệp vụ chỉ yêu cầu phiếu cần tìm. [Lớp truy cập dữ liệu](src/main/java/vn/edu/sales/infrastructure/persistence/product/JdbcInventoryStore.java) dùng chỉ mục duy nhất có sẵn trên mã tham chiếu, kiểm tra mã sản phẩm và chuyển một dòng kết quả thành phiếu kho.

Cập nhật tồn, ghi phiếu và đọc lại phiếu vẫn nằm trong cùng giao dịch. Nếu không đọc lại được phiếu, hệ thống hoàn tác thay đổi tồn. Khi nhân viên cần tra cứu lịch sử, API mới cho phép lấy từng trang tối đa 100 phiếu.

#### Kết quả thực nghiệm

Ở mỗi mức lịch sử, nhóm gửi 100 lần điều chỉnh luân phiên +1 và −1. Mỗi bản được đo ba lượt.

| Số phiếu có sẵn | p95 điều chỉnh trên A | p95 điều chỉnh trên B4 | Thay đổi |
|---:|---:|---:|---:|
| 1.000 | 41,14 ms | 43,31 ms | Tăng 5,29% |
| 10.000 | 92,24 ms | 35,76 ms | Giảm 61,23% |
| 50.000 | 305,02 ms | 36,89 ms | Giảm 87,91% |
| 100.000 | 634,32 ms | 36,87 ms | **Giảm 94,19%** |

Ở mức 100.000 phiếu, trong 100 lần điều chỉnh, bước tìm lại phiếu trả về tổng cộng **10.005.050 dòng trên A và 100 dòng trên B4**. Lượng dữ liệu cần truyền và số đối tượng Java cần tạo giảm mạnh. Với 1.000 phiếu, khoảng thời gian đo của hai bản chồng lấn nên chưa có đủ bằng chứng để kết luận B4 cải thiện ở lịch sử ngắn.

[Báo cáo B4](performance/phase2/inventory/RESULTS.md) · [Kết quả theo kích thước lịch sử](performance/phase2/results/kaggle-i-20261215T050220Z/paired.csv) · [Biểu đồ p95](performance/phase2/results/kaggle-i-20261215T050220Z/p95.png)

## 3. Kiểm thử bản tích hợp và phạm vi kết luận

Bản tích hợp C tại `bef5759` đã qua [240 ca kiểm thử tự động](docs/phase2/08-integration-checklist.md) trong đợt hồi quy với cấu hình L0. Khi hai yêu cầu cùng thanh toán một giỏ trên MySQL 8.4, hệ thống chỉ tạo một đơn và một phiếu bán, tồn kho giảm đúng một lần.

Các kết quả hiệu năng trên đánh giá riêng từng cải tiến. Nhóm đã [chạy thử 12 lượt A/C](performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/README.md) với cấu hình cũ. Do giới hạn thời gian, nhóm chưa thực hiện 54 lượt chính thức để xác định hiệu năng khi cả bốn cải tiến cùng hoạt động.

## 4. Chạy và kiểm tra Pha 2

Dùng JDK 21 và PowerShell để chạy nhanh với H2. Nếu đã có repo, mở thư mục chứa `pom.xml` và bắt đầu từ lệnh Maven.

```powershell
git clone https://github.com/Huy-hoc-it/store_ktpm_21.git
Set-Location store_ktpm_21
.\mvnw.cmd clean verify
.\mvnw.cmd spring-boot:run
```

Mở [Swagger trên H2](http://localhost:18080/swagger-ui.html) hoặc xem [OpenAPI của Pha 2](docs/openapi.json). Để thử trên MySQL, làm theo [hướng dẫn Docker Compose](README.md#cách-2-docker-mysql) và dùng cơ sở dữ liệu riêng cho các kịch bản tạo đơn, thay đổi tồn hoặc mô phỏng mất kết nối.

[Đo truy vấn đơn](performance/phase2/order-query/README.md) · [Đo phục hồi](performance/phase2/reliability/README.md) · [Đo chịu tải](performance/phase2/README.md) · [Đo điều chỉnh kho](performance/phase2/inventory/README.md)
