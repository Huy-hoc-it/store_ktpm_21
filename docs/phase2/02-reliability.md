# Người 2 · R · Phát hiện lỗi MySQL và giới hạn các lần gọi thất bại

[Đặc tả chung](../../PHA2_SPEC.md) · [Cách đo](05-evaluation.md) · [Mẫu báo cáo](06-defense.md)

**Câu hỏi nghiên cứu.** Khi MySQL ngừng nhận kết nối, hệ thống mất bao lâu để báo chưa sẵn sàng, còn gửi bao nhiêu truy vấn vô ích và cần bao lâu để phục vụ lại? Áp dụng Circuit Breaker và Health Endpoint Monitoring trong bài độ tin cậy, trang 6–8, 11–17. Giữ nguyên các thao tác ghi.

## R1. Phạm vi và hợp đồng HTTP

[HealthController](../../src/main/java/vn/edu/sales/api/system/HealthController.java) hiện chỉ báo tiến trình đang sống. [Compose](../../compose.yaml) dùng endpoint đó. Đo cả health và thao tác nghiệp vụ thật khi có sự cố. Chỉ dừng MySQL của môi trường thử riêng.

| Endpoint | Khi hoạt động | Khi có sự cố |
| --- | --- | --- |
| `GET /api/health` | Giữ JSON cũ và 200, không gọi DB | Vẫn 200 nếu tiến trình phục vụ được |
| `GET /api/health/ready` | 200 và `{"status":"UP"}` khi phép thử DB thành công | 503 và `{"status":"DOWN"}` khi không lấy được kết nối, lỗi DB hoặc hết hạn |
| `GET /api/products`, `/api/products/search`, `/api/products/{id}` | Giữ JSON và mã HTTP cũ | Lỗi kết nối thuộc phạm vi bảo vệ trả `503 CATALOG_UNAVAILABLE`. Lời gọi bị mạch từ chối trả `503 CATALOG_CIRCUIT_OPEN` |

Readiness được gọi công khai, chỉ tiết lộ trạng thái. Cập nhật đúng đường dẫn GET trong [SecurityConfig](../../src/main/java/vn/edu/sales/config/SecurityConfig.java). Không trả SQL, URL DB, địa chỉ máy, lỗi driver hay stack trace. Lỗi danh mục dùng ApiError và `Retry-After` nguyên dương tính bằng giây. Khi mạch mở, làm tròn lên thời gian chờ còn lại, tối thiểu 1. Duy trì 400 với đầu vào sai và 404 cho sản phẩm không tồn tại khi đã xử lý được truy vấn.

## R2. Thiết kế

```mermaid
stateDiagram-v2
    [*] --> Closed
    Closed --> Open: Đủ mẫu và đạt ngưỡng lỗi
    Open --> HalfOpen: Hết thời gian chờ và có yêu cầu thử
    HalfOpen --> Closed: Ba lượt thử thành công
    HalfOpen --> Open: Thử gặp lỗi hạ tầng
```

1. Thêm cổng kiểm tra phụ thuộc trong application. Adapter MySQL chạy `SELECT 1` với hạn chờ lấy kết nối và truy vấn hữu hạn. Mục tiêu mỗi probe hoàn tất trong 2 giây ở ca dừng MySQL cục bộ. Chốt giới hạn từng bước và đo tổng thời gian thực, kể cả lúc pool bận. Trả kết nối cả khi lỗi. Không dùng kết quả probe để ghi đè trạng thái mạch.
2. Bọc riêng phần đọc công khai của [ProductService](../../src/main/java/vn/edu/sales/application/services/ProductService.java) bằng thành phần trung gian hoặc decorator được cấu hình từ ngoài. Đặt mạch quanh thao tác đọc, sau validation nếu có thể. Không bọc toàn bộ ProductRepository dùng cho đặt hàng. Không đưa thư viện Spring hay Resilience4j vào domain/application.
3. Dùng một mạch `catalog-read` cho ba GET cùng phụ thuộc. Có thể dùng Resilience4j theo ví dụ bài giảng. Một trạng thái dùng chung cho các request trong một tiến trình. Không tạo mạch mới mỗi request. Khi Open, lỗi trả ngay và không mượn kết nối. Các lượt đã vào trước lúc mở mạch có thể còn chạy, cần đếm riêng.
4. Đếm lỗi kết nối MySQL, lỗi tạm thời khi lấy kết nối, hết thời gian chờ truy vấn hạ tầng. Đưa danh sách lớp lỗi thực tế quan sát được vào báo cáo. Loại lỗi validation, phân quyền, 404, 409, từ chối do hạn mức và lỗi nghiệp vụ khỏi cả tử lẫn mẫu số lỗi mạch. Lỗi SQL do lập trình vẫn cần báo lỗi để sửa. Không trả dữ liệu giả hay danh sách rỗng để che lỗi.
5. Ghi log chuyển trạng thái gồm thời gian, tên mạch, trạng thái trước và sau, số mẫu và loại nguyên nhân. Đếm số request đến, lượt bị ngắt, lần thực sự vào adapter, lần thử Half-Open và số lần probe. Tách timeout của client khỏi timeout DB. Không retry tự động.
6. Để Docker kiểm tra tiến trình bằng đường dẫn cũ. Bộ giám sát thử nghiệm thăm dò readiness riêng. Nếu muốn đổi healthcheck Compose sang ready, xác nhận ảnh hưởng lúc khởi động và ghi thành thay đổi riêng. Readiness chỉ cho biết kết quả thăm dò, công cụ bên ngoài mới quyết định ngừng gửi lưu lượng.

### Cấu hình thí nghiệm ban đầu

| Tham số | Giá trị đề xuất | Cách kiểm tra |
| --- | --- | --- |
| Cửa sổ | 20 lượt gọi gần nhất, tối thiểu 10 mẫu | Không mở khi chỉ có 1 lỗi và chưa đủ mẫu |
| Ngưỡng | Tỷ lệ lỗi hạ tầng từ 50% | Dùng chuỗi mẫu có thứ tự, ghi rõ thời điểm đủ điều kiện |
| Thời gian Open | 10 giây | Trong khoảng này các GET được bảo vệ không vào adapter |
| Half-Open | Tối đa 3 lượt thử | Đóng khi cả 3 thành công. Mở lại nếu có lỗi hạ tầng, chậm nhất khi đánh giá xong nhóm thử |
| Thăm dò | 1 lượt/giây, tối đa 1 probe đang chờ | Tách thời gian phát hiện và chi phí probe khỏi request danh mục |

Nếu dùng thư viện có cách đánh giá theo nhóm, ghi đúng số lượt đã hoàn tất trước khi chuyển trạng thái. Cho phép cấu hình các giá trị từ môi trường để đo và thử. Đổi cấu hình timeout chung sẽ tác động cả B3, vì vậy giữ giống nhau giữa các cấu hình đối chứng và ghi lại mọi khác biệt với A.

## R3. Kịch bản kiểm thử

| Ca | Thao tác | Kết quả bắt buộc |
| --- | --- | --- |
| R-01 | MySQL hoạt động, xem danh sách và một sản phẩm hợp lệ | Live và ready 200. Dữ liệu khớp A. Mạch Closed |
| R-02 | Gọi liên tiếp ID thiếu, size sai, tên sản phẩm rỗng hợp lệ | Giữ mã nghiệp vụ tương ứng, không tăng bộ đếm lỗi mạch |
| R-03 | Mô phỏng 5 lỗi và 5 lần thành công từ cửa sổ mới, đồng hồ giả | Mở sau khi đủ 10 mẫu. Lời gọi kế tiếp bị chặn, số lần vào adapter không tăng |
| R-04 | Tiến thời gian qua 10 giây và tiếp tục tạo lỗi | Số lượt thăm dò giới hạn, mạch trở lại Open. Không để tất cả request tràn vào đồng thời |
| R-05 | Dừng MySQL khi ứng dụng hoạt động | Live vẫn 200, ready 503, lỗi tạm thời trả thông báo tối giản. Mạch cuối cùng mở nếu đủ lỗi |
| R-06 | Khởi động lại MySQL, giữ nguyên JVM | Ready quay lại 200. Mạch cho thử và trở lại Closed. Lấy được đúng sản phẩm, đặt thử một đơn và đối soát DB |
| R-07 | Mở mạch giả lập với DB khỏe | Probe độc lập vẫn 200. Các luồng đơn và kho còn truy cập được DB |
| R-08 | 50 lượt GET đến khi mạch đang Open | Không tăng số truy vấn danh mục thực. Không lộ chi tiết nội bộ trong JSON |

## R4. Đo và trình bày

- Với A và B2, giữ tải 10 GET sản phẩm hợp lệ/giây theo lịch cố định, có giới hạn số cuộc gọi đang chờ. Ghi số request không phát được theo lịch. Từ giây 0–30 DB khỏe, giây 30 yêu cầu dừng DB, giây 60 yêu cầu khởi động lại, tiếp tục ít nhất đến giây 120. Đo cả thời điểm yêu cầu dừng và thời điểm MySQL thực sự không còn nhận truy vấn.
- Đo trực tiếp khả năng MySQL nhận `SELECT 1` bằng kết nối giám sát tách khỏi ứng dụng. Giữ thời điểm DB mất và phục hồi theo phép đo này làm mốc. Trên A thăm dò health cũ và GET thật, để trống chỉ số ready chưa có.
- Báo thời gian từ DB mất đến ready 503 đầu tiên, đến mạch Open, từ DB hoạt động lại đến ready 200, GET sản phẩm 200 đầu tiên và ba GET đúng liên tiếp. Báo riêng thời gian MySQL khởi động. Nếu hết cửa sổ mà chưa phục hồi, ghi thời gian quan sát tối thiểu và đánh dấu chưa phục hồi.
- Cổng nghiệm thu gồm đúng trạng thái và không gọi DB từ mạch Open. Mục tiêu phát hiện trong 3 giây, GET hoạt động ổn định trong 15 giây sau khi DB sẵn sàng lại và giảm ít nhất 70% số lần vào adapter trong cùng cửa sổ DB thực sự mất. Với ít mẫu hoặc DB tắt quá ngắn, báo số tuyệt đối và lặp lại.
- Nộp chuỗi thời gian có đánh dấu dừng, mở mạch, thử lại và phục hồi, cùng bảng số request, 503, timeout và lượt tới DB. Tách các lượt từ readiness. Chi phí phải nêu gồm truy vấn thăm dò, nguy cơ mở nhầm và khoảng chờ trước lần thử kế tiếp. Người 3 kiểm tra chéo, nhất là phân biệt lỗi DB với lỗi vượt giới hạn.
