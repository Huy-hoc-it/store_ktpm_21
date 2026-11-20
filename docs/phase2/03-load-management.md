# Người 3 · L · Bảo vệ khả năng xem hàng khi nhiều khách cùng đặt

[Đặc tả chung](../../PHA2_SPEC.md) · [Đánh giá](05-evaluation.md) · [Mẫu bảo vệ](06-defense.md)

**Câu hỏi nghiên cứu.** Khi một sản phẩm bị nhiều khách cùng mua, giới hạn tốc độ tiếp nhận và cô lập tài nguyên xử lý ghi có giữ được khả năng xem hàng với chi phí chấp nhận được về số đơn hoàn tất không? Tham khảo Throttling ở bài hiệu năng và chịu tải tr. 6–7, 11, 19, Bulkhead ở bài độ tin cậy tr. 9–10, 15, 17.

## L1. Tách hai tác động để đo

[OrderService](../../src/main/java/vn/edu/sales/application/services/OrderService.java#L40) lấy khóa sản phẩm trong giao dịch. [CartService.checkout](../../src/main/java/vn/edu/sales/application/services/CartService.java#L52) lấy khóa giỏ, tạo đơn và dọn giỏ. Cả hai dùng MySQL với các truy vấn xem hàng. Chờ khóa trên một SKU có thể chiếm kết nối. Trước khi thay đổi, thu số kết nối bận, thời gian chờ khóa và p95 GET khi tăng số bên ghi. Nếu A chưa nghẽn, báo đúng số liệu và dùng thêm ca giữ khóa có kiểm soát.

```mermaid
flowchart LR
    S[Đã xác thực và phân quyền] --> M{Đặt hoặc checkout?}
    M -->|Có| T{Trong hạn mức tốc độ?}
    T -->|Không| E[429 và Retry-After]
    T -->|Có| B{Còn suất ghi?}
    B -->|Không| F[503 và Retry-After]
    B -->|Có| W[Đặt đơn hoặc checkout]
    W --> P[(Pool MySQL hiện có)]
    M -->|GET| R[Đọc theo luồng riêng] --> P
```

| Mẫu | Đơn vị được giới hạn | Điều kiện từ chối | Ý nghĩa |
| --- | --- | --- | --- |
| Throttling ở phía server | Lượt tiếp nhận trong một giây, có dung lượng đột biến | 429 khi hết hạn mức tốc độ | Hạn chế đợt dồn vào từ bên ngoài |
| Bulkhead cho nhóm ghi | Số nghiệp vụ đang xử lý tại một thời điểm | 503 khi không còn suất | Cô lập mức chiếm dụng tài nguyên của hai thao tác ghi |
| Health và Circuit Breaker của người 2 | Phụ thuộc DB của danh mục | 503 với mã CATALOG riêng | Tách riêng số liệu, không tính vào từ chối của người 3 |

## L2. Hợp đồng triển khai

- Chỉ khớp đúng `POST /api/orders` và `POST /api/cart/checkout`, kể cả khi URL có query string. Dùng chung một hạn mức và một nhóm suất trong một JVM. GET, login, hủy đơn, chỉnh kho, health và ready đi theo đường cũ. Không chặn preflight hoặc tính lại khi dispatch lỗi. Xác thực và phân quyền trước bộ giới hạn để giữ 401/403.
- Gắn filter sau bước phân quyền Spring Security hoặc interceptor sau khi đã khớp handler, trước controller và trước bước nghiệp vụ truy cập DB. Tránh đăng ký hai lần. Một request qua cả hai bộ giới hạn tối đa một lần, dù checkout gọi service tạo đơn bên trong.
- **Throttling** dùng ngân sách chung cấp lại đều theo thời gian. Dung lượng tối đa `burst`. Lúc bắt đầu đầy. Mỗi lượt hợp lệ tiêu 1 đơn vị. Dùng đồng hồ đơn điệu, cập nhật an toàn khi cạnh tranh. Thiếu ngân sách trả ngay 429. Khi đã qua bước tốc độ nhưng bị từ chối ở bước suất, vẫn tính một lượt tốc độ. Không chờ trong hàng đợi.
- **Bulkhead** dùng số suất hữu hạn cho ghi. Thử lấy ngay, hết suất thì trả 503. Khi đã lấy, giữ cho đến khi code đồng bộ hoàn tất giao dịch hoặc đã rollback. Luôn giải phóng trong `finally` kể cả 400/409/5xx, ngắt kết nối hoặc ngoại lệ. Không trả suất nếu chưa lấy. Không trả kết nối MySQL thay cho cơ chế quản lý giao dịch sẵn có.
- Dùng Resilience4j hoặc công cụ đồng bộ Java cho giới hạn đồng thời. Giữ một pool MySQL như A. Nếu pool có P kết nối, thử W suất với `0 < W < P`. Các luồng khác chia sẻ phần còn lại. Đây là giới hạn cho nhóm ghi, chưa bảo đảm số kết nối tối thiểu dành riêng cho từng GET. Đo cả khi có giao dịch chờ khóa.
- Phản hồi từ chối dùng ApiError và header `Retry-After`. Với 429, làm tròn lên thời gian còn lại đến lúc có một đơn vị, tối thiểu 1 giây. Với 503 hết suất dùng 1 giây. Dữ liệu đã qua xác thực nhưng chưa vào nghiệp vụ bị chặn phải giữ nguyên. Client thử nghiệm gửi đúng một lần. Không tự động gửi lại POST đã timeout vì chưa biết đơn có được commit hay chưa.
- Nếu dùng filter ghi trực tiếp response, đặt `Content-Type: application/json`, status và header trước khi ghi. Trả đúng mã phân biệt với `BUSINESS_CONFLICT` của hết hàng. Không gửi tiếp request đã từ chối.

### Ví dụ phản hồi khi không còn suất

```json
{
  "timestamp": "2026-11-20T12:00:00Z",
  "status": 503,
  "code": "ORDER_CAPACITY_EXCEEDED",
  "message": "Hệ thống đang xử lý nhiều đơn. Vui lòng thử lại sau.",
  "path": "/api/cart/checkout",
  "fields": null
}
```

Với 429 dùng `ORDER_RATE_EXCEEDED`. Tên biến sau là hợp đồng đề xuất để người chạy benchmark chuyển cấu hình, chưa phải biến có sẵn ở A.

| Biến môi trường | Giá trị khởi đầu để thử | Quy tắc |
| --- | --- | --- |
| `ORDER_THROTTLE_ENABLED` | false | Bật riêng được trong T và TB |
| `ORDER_RATE_PER_SECOND` | 50 | Số dương, đơn vị request/giây cho cả nhóm |
| `ORDER_BURST` | 10 | Số nguyên dương, số lượt tối đa khi ngân sách đầy |
| `ORDER_BULKHEAD_ENABLED` | false | Bật riêng được trong B và TB |
| `ORDER_WRITE_SLOTS` | 6 nếu P = 10 | Số nguyên dương nhỏ hơn P. Đọc pool thực tế trước khi chốt |

Khi bật một tính năng, kiểm tra cấu hình tương ứng ngay lúc khởi động. Biến chưa dùng ở A không được ghi như thông số có hiệu lực. Đưa biến vào Compose khi triển khai và truyền trực tiếp cho JAR khi chạy Kaggle. Lưu giá trị cuối cùng của C trong README và metadata.

## L3. Tái hiện và kiểm thử

| Ca | Cách chạy | Kết quả bắt buộc |
| --- | --- | --- |
| L-01 | Tắt cả hai giới hạn, kiểm tra hai POST thành công, thiếu token, sai vai trò, hết kho | Mã và dữ liệu tương đương A, giữ 401/403/409 |
| L-02 | Dùng đồng hồ giả, tốc độ 2/giây, burst 2. Gọi 3 lần tại cùng mốc, tiến 500 ms và gọi lại | Hai lượt đầu qua, lượt ba 429, lượt kế qua. Header và mã lỗi đúng |
| L-03 | Đặt W = 1. Giữ khóa dòng sản phẩm từ phiên thử, gửi POST đầu. Chờ xác nhận đã chiếm suất rồi checkout từ giỏ khác | Checkout 503 nhanh, giỏ thứ hai nguyên vẹn. GET sản phẩm khác vẫn trả đúng dữ liệu. Thả khóa, giao dịch đầu hoàn tất |
| L-04 | Đảo vai trò giữa checkout và đặt trực tiếp, cùng W = 1 | Cùng ngân sách. Checkout không tự chiếm hai suất |
| L-05 | Gây lỗi validation, hết hàng, lỗi ghi được kiểm soát, sau mỗi lỗi gửi một yêu cầu hợp lệ | Có thể dùng lại toàn bộ W suất. Kiểm tra số suất đang dùng trở về 0, kho và giỏ đúng |
| L-06 | Gửi đồng thời nhiều yêu cầu hơn W, có hàng rào đồng bộ và giữ công việc đã nhận | Giá trị cực đại đang chạy không vượt W. Không có số đếm âm và không tăng suất sau khi kết thúc |
| L-07 | 200 khách mua mỗi người 1 món từ kho 50. Tắt giới hạn, sau đó chạy lại khi bật | Ở A sạch, đủ thời gian, kỳ vọng 50 đơn và 150 hết hàng. Khi bật, số đơn không quá 50. Đối soát riêng 409, 429, 503, timeout và tồn còn lại |
| L-08 | Thả tải sau đợt cao điểm | Thăm dò GET và POST hợp lệ không cần khởi động lại. Ghi thời gian phục hồi và kiểm tra DB sau khi mọi giao dịch xong |

## L4. Ma trận đo

| Nhãn | Mã chạy | Throttling | Bulkhead | Câu hỏi |
| --- | --- | --- | --- | --- |
| A | Pha 1 | Không | Không | Điểm xuất phát |
| L0 | B3 | Tắt | Tắt | Chi phí của đường xử lý bổ sung |
| T | B3 | Bật | Tắt | Chỉ hạn tốc có đủ không? |
| B | B3 | Tắt | Bật | Giới hạn thao tác đang chạy tác động thế nào? |
| TB | B3 | Bật | Bật | Hai cơ chế có bổ trợ hay cản trở nhau? |

1. Thử nhanh A ở 10, 50, 100, 200 và 400 client với kho đủ. Dùng một SKU chung rồi phân tán trên 100 SKU. Bắt đầu thấp và ghi điều kiện dừng an toàn trong [05](05-evaluation.md). Gọi GET một sản phẩm khác theo lịch độc lập. Đếm số mẫu, không để việc gửi GET phải chờ batch POST kết thúc.
2. Thử W gần 40%, 60%, 80% của P, làm tròn để còn ít nhất một kết nối ngoài nhóm ghi. Thử hạn tốc quanh số đơn/giây ổn định của A. Dùng lượt dò riêng, ghi rõ các cấu hình đã thử. Không chọn lại tham số sau khi xem lượt đánh giá chính.
3. Đo chính cả năm cấu hình ở một mức tải bình thường và một mức cao đã cố định, trên hai phân bố SKU. Đối chiếu thêm A và cấu hình được chọn ở toàn dải trên nếu thời gian cho phép. Giữ nguyên CPU, số JVM, kích thước pool và timeout. Ghi khả năng tạo tải thực tế.
4. Ghi số từ chối theo loại, suất sử dụng cao nhất, người chờ pool, số giao dịch chờ khóa, p95 GET, p95 POST 201, số đơn commit/giây. Báo riêng thời gian từ lúc ngừng gửi đến lúc GET phục vụ ổn định.
5. Cổng nghiệm thu là đúng dữ liệu, không thất thoát suất và không áp hạn mức sai API. Mục tiêu tại tải cao gồm timeout POST ≤ 1%, GET thành công ≥ 99%, phục hồi GET trong 5 giây. Trong nhóm cấu hình đạt các mục tiêu này ưu tiên số đơn commit/giây lớn nhất, sau đó tỷ lệ từ chối thấp nhất. Nếu A tốt hơn, nêu rõ và cân nhắc giữ tính năng tắt mặc định. Không chọn cấu hình chỉ vì phần lớn request nhận lỗi nhanh.

Bàn giao một biểu đồ phân bố kết quả, một biểu đồ số đơn/giây đi cùng p95 GET và bản cấu hình tái lập. Người 2 kiểm tra mã lỗi và việc thăm dò không bị chặn khi quá tải.
