# Người 1 · Q · CQRS cho danh sách đơn hàng

[Đặc tả chung](../../PHA2_SPEC.md) · [Cách đo](05-evaluation.md) · [Mẫu báo cáo](06-defense.md) · [Kiểm thử và số SQL trên MySQL](../../performance/phase2/order-query/README.md)

**Câu hỏi nghiên cứu.** Với cùng trang kết quả, tách truy vấn đọc khỏi cách nạp từng đơn có thể giữ số câu SQL cố định khi tăng số đơn trên trang hay không? Thuộc tính chính là hiệu năng. Căn cứ là CQRS trong bài DB, trang 3–7.

## Q1. Tái hiện trên A

Đọc [OrderService.search](https://github.com/Huy-hoc-it/store_ktpm_21/blob/c5009257fb3488cf63ded9209795cb85cb839354/src/main/java/vn/edu/sales/application/services/OrderService.java#L98), [JdbcOrderSearchStore](https://github.com/Huy-hoc-it/store_ktpm_21/blob/c5009257fb3488cf63ded9209795cb85cb839354/src/main/java/vn/edu/sales/infrastructure/persistence/order/JdbcOrderSearchStore.java) và [OrderRepositoryAdapter](https://github.com/Huy-hoc-it/store_ktpm_21/blob/c5009257fb3488cf63ded9209795cb85cb839354/src/main/java/vn/edu/sales/infrastructure/persistence/order/OrderRepositoryAdapter.java). Bước đếm và lấy ID đã nằm trong JDBC. Service vẫn duyệt từng ID và gọi `findById`, mỗi lần yêu cầu chi tiết sản phẩm. Với k đơn thực có, dự đoán 2 + k truy vấn dữ liệu. Đếm thật ở MySQL trước khi kết luận. Tách phần tra cứu user, xác thực và lệnh điều khiển giao dịch.

```mermaid
flowchart LR
    A[Luồng cũ] --> Count[Đếm và lấy ID] --> One[Tải từng đơn k lần] --> JSON[Trang JSON]
    B[Luồng mới] --> Scope[Phạm vi người dùng và bộ lọc] --> Page[Đếm và lấy ID theo trang] --> Batch[Đọc các đơn và dòng hàng một lần] --> JSON
```

Mọi lệnh ghi tiếp tục dùng OrderService, OrderRepository và TransactionRunner. Tách trách nhiệm và mô hình đọc trong cùng ứng dụng, cùng MySQL. Kết quả đã commit có thể được truy vấn ở lượt đọc tiếp theo. Chấp nhận thêm mã ánh xạ để tránh phải đồng bộ một DB đọc thứ hai.

## Q2. Hợp đồng giữ nguyên

| GET | Chủ thể và điều kiện | Quy tắc |
| --- | --- | --- |
| `/api/orders/me` | CUSTOMER đang hoạt động | Chỉ đơn của tài khoản trong JWT |
| `/api/orders/me/search` | Như trên, thêm `status` và `code` | Không cho client tự truyền userId để đổi phạm vi |
| `/api/admin/orders` | ADMIN, tùy chọn `status` | Tất cả khách hàng trong phạm vi quyền admin |
| `/api/admin/orders/search` | ADMIN, tùy chọn `status` và `code` | Cùng quy tắc lọc và thứ tự với Pha 1 |

- Trang bắt đầu từ 0, `size` mặc định 20, từ 1 đến 100. `page < 0`, size sai, trạng thái không hợp lệ hoặc mã đã chuẩn hóa dài trên 32 ký tự trả 400. Giữ hành vi 401, 403, 404 theo ca thử hiện hành. Chuẩn hóa mã bằng trim và viết hoa như A. So sánh hành vi lọc chứa chuỗi trên cùng MySQL.
- Giữ `items, page, size, totalElements, totalPages`. Trang vượt phạm vi trả `items=[]` cùng tổng chính xác. Sắp xếp đơn theo `created_at DESC, id DESC` và dòng hàng theo `order_items.id ASC`.
- Giữ [OrderResponse và OrderItemResponse](../../src/main/java/vn/edu/sales/api/system/order/OrderController.java). Dùng tên và đơn giá chụp tại lúc mua từ `order_items`, tính tiền bằng số thập phân chính xác. Đổi tên hoặc giá sản phẩm sau đó không làm đổi đơn cũ.
- GET chi tiết theo ID, tạo đơn, checkout, đổi trạng thái, hủy và ghi kho tiếp tục theo hợp đồng A. Hạn chế thay đổi trong controller ở phần đọc danh sách.

## Q3. Các bước triển khai

1. Viết test chụp hành vi A cho bốn GET bằng cùng bộ dữ liệu cố định. Tạo ít nhất hai khách, một admin, đơn nhiều dòng, đơn cùng thời điểm và các trạng thái khác nhau.
2. Đưa kiểm tra quyền sở hữu, chuẩn hóa và phân trang của luồng đọc vào `OrderQueryService`. Bổ sung kiểu kết quả chỉ đọc và cổng truy vấn trong application. Chọn một cổng để cung cấp toàn bộ trang. Loại đường gọi lặp cũ khi đã chuyển đủ caller. Giữ phụ thuộc vào framework trong adapter.
3. Trong adapter JDBC dùng cùng bộ điều kiện đã bind cho câu đếm và câu lấy ID. Dùng tham số cho giá trị người dùng. Với lọc khách, áp dụng điều kiện user ở cả phạm vi chọn đơn và lúc lấy dữ liệu. Tính offset bằng số nguyên đủ lớn.
4. Khi danh sách ID rỗng, trả trang ngay. Khi có ID, lấy toàn bộ đơn của trang và các dòng bằng một lần JOIN có ràng buộc ID. Có thể dùng truy vấn con đã phân trang. Tránh phân trang trực tiếp trên tích JOIN vì đơn nhiều dòng có thể bị cắt mất dòng hoặc lặp đơn.
5. Gom dữ liệu theo ID đơn và phục hồi đúng thứ tự của trang. Danh sách `IN` tự nó không đảm bảo thứ tự. Đọc đếm, ID và chi tiết trong cùng giao dịch đọc ngắn với cùng ảnh chụp MySQL để tránh tổng và nội dung lệch nhau khi có thay đổi đồng thời.
6. Đo SQL qua bộ đếm dùng riêng khi kiểm thử hoặc log truy vấn MySQL của DB cách ly. Đếm cả JDBC lẫn JPA. Tắt ghi SQL chi tiết trước khi đo độ trễ. Chỉ đề xuất index bổ sung nếu kế hoạch truy vấn và số đo chứng minh cần thiết.

## Q4. Nghiệm thu chức năng

| Ca | Kích thích | Kết quả bắt buộc |
| --- | --- | --- |
| Q-01 | Khách A/B có đơn cùng trạng thái và mã gần giống nhau | Danh sách của mỗi khách chỉ chứa ID của chính họ. Tổng cũng bị giới hạn theo tài khoản |
| Q-02 | ADMIN xem, lọc theo trạng thái và một phần mã có khoảng trắng ngoài | JSON tương đương A, đúng tổng và bộ lọc |
| Q-03 | 25 đơn cùng thời điểm, 1–5 dòng mỗi đơn, size 10 | Ba trang 10/10/5, không lặp hoặc mất đơn, không mất dòng. Trang tiếp theo rỗng |
| Q-04 | Không khớp bộ lọc, trang âm, size 0/101, mã dài 33, token sai, customer gọi admin | Lần lượt trang rỗng, lỗi 400 cho tham số, 401 và 403 |
| Q-05 | Đổi tên và giá sau khi mua, hủy một đơn | Snapshot giá và tên giữ nguyên, trạng thái phản ánh giao dịch đã commit |
| Q-06 | Ghi thêm đơn khi đang đọc hoặc thay trạng thái | Một phản hồi nhất quán trong phạm vi giao dịch. Không yêu cầu hai trang đọc ở hai thời điểm khác nhau dùng chung ảnh chụp |
| Q-07 | Đo trang đầy 10/20/50/100 và trang rỗng | Tối đa 3 SELECT dữ liệu đơn cho trang đầy, tối đa 2 cho trang rỗng. Báo cáo thêm tổng query toàn request |

## Q5. Đánh giá và bàn giao

- Dữ liệu đề xuất 1.000, 10.000 và 100.000 đơn, 1–5 dòng/đơn, cùng seed, phân bố trạng thái và khách. Đảm bảo người dùng đo có đủ đơn cho trang lớn. Dùng trang đầu, trang sâu hợp lệ, bộ lọc chọn ít kết quả và lọc rỗng.
- Ca chính đo `GET /api/admin/orders?page=0&size=100` với 100.000 đơn và 20 client. Ca đối chứng đo `/api/orders/me` với size 20 và 100. Dùng quy trình lặp trong [05](05-evaluation.md). Kiểm tra hoàn toàn riêng chi phí xác thực.
- Cổng nghiệm thu là không sai dữ liệu hay phân quyền, đạt giới hạn SQL ở Q-07. Mục tiêu p95 ca chính giảm ít nhất 30% so với A. Báo cả số mẫu, p99, RPS thành công và CPU. Nếu p95 giảm ít dù SQL giảm nhiều, kiểm tra chi phí JOIN, ánh xạ và kích thước JSON.
- Bàn giao bài test so khớp A/B1, số truy vấn đã đếm, sơ đồ trên, biểu đồ số SQL theo kích thước trang và p95 theo số đơn. Đường dẫn gợi ý `performance/phase2/order-query/`. Người 4 rà dữ liệu nhiều dòng, số lượng và tổng tiền.
