# B1 · Bàn giao luồng đọc đơn hàng

[Đặc tả Q](../../../docs/phase2/01-order-query.md) · [Số đo và lệnh chạy](README.md) · [Bảng nhóm](../../../docs/phase2/07-results.md) · [Kịch bản 3 phút](DEFENSE.md)

## What changed

Bốn GET danh sách đơn dùng cùng một cổng đọc. Trước đây, một trang có `k` đơn cần `2 + k` SELECT dữ liệu đơn. B1 đếm một lần và lấy cả trang bằng một phép JOIN khi còn đơn.

![Sơ đồ trước và sau khi tách luồng đọc](results/read-path.svg)

Nguồn [OrderService của A](https://github.com/Huy-hoc-it/store_ktpm_21/blob/c5009257fb3488cf63ded9209795cb85cb839354/src/main/java/vn/edu/sales/application/services/OrderService.java), [OrderQueryService](../../../src/main/java/vn/edu/sales/application/services/OrderQueryService.java) và [JdbcOrderPageReader](../../../src/main/java/vn/edu/sales/infrastructure/persistence/order/JdbcOrderPageReader.java). Đối chiếu mã A `c5009257` và B1 `e406dd90`.

| GET | Chủ thể | Phạm vi |
| --- | --- | --- |
| `/api/orders/me` | CUSTOMER đang hoạt động | Chỉ lấy đơn của người xác thực, kể cả khi URL có `userId` khác |
| `/api/orders/me/search` | CUSTOMER đang hoạt động | Cùng phạm vi, thêm `status` và `code` |
| `/api/admin/orders` | ADMIN | Toàn bộ khách, lọc `status` nếu có |
| `/api/admin/orders/search` | ADMIN | Lọc `status` và `code` trên tất cả đơn |

- Giữ `page=0`, `size=20` mặc định, `page ≥ 0`, `1 ≤ size ≤ 100`. Mã tìm kiếm được cắt khoảng trắng hai đầu, đổi thành chữ hoa và giới hạn 32 ký tự. Giữ mã lỗi 400/401/403/404 theo hợp đồng cũ.
- Trả `items, page, size, totalElements, totalPages`. Trang vượt tổng vẫn trả 200, mảng rỗng và tổng thật. Đơn xếp theo `created_at DESC, id DESC`, dòng hàng theo `id ASC`.
- Trong một giao dịch `REPEATABLE_READ`, hai câu SQL cùng nhìn một ảnh chụp. Giới hạn số ID trước khi JOIN tránh cắt mất dòng hàng. Điều kiện chủ đơn áp dụng trong truy vấn con và cả ở truy vấn ngoài. Tên và giá lúc mua lấy từ `order_items`.
- Giữ nguyên GET chi tiết, ghi đơn, giỏ, hủy, kho và Flyway V1/V2. Chi phí duy trì là hai cách ánh xạ đơn và dòng hàng. Khi đổi JSON phải chạy lại đối chiếu đủ bốn GET.

## Checks

| Kiểm tra | Kết quả |
| --- | --- |
| `.\mvnw.cmd -o -B --no-transfer-progress clean verify` trên B1 | 139 Surefire gồm ArchUnit và 2 Failsafe, không lỗi, không bỏ qua |
| `python -m unittest discover -s scripts -p "test_*.py"` và `python -m unittest performance.test_report` | 27 + 2 ca đạt |
| [Kiểm tra A/B1](verify.py) trên Docker MySQL 8.4.13 | 8 phản hồi HTTP trùng mã và JSON, 10 trang mỗi bản. Khi 37 đơn chuyển trạng thái, 36 ảnh chụp trung gian khác nhau vẫn khớp |
| [Demo với giá mới](results/demo-B1.json) | Đơn 125 có đủ 5 dòng. Món Q5 vẫn có đơn giá 105,25 sau khi đổi giá danh mục thành 199. Tổng đơn 1.558,75 |
| [X-01 trên B1](check_shared_sku.py) | 200 khách cùng mua 50 món. Có 50 đơn, 50 SALE, 150 lỗi hết hàng, tồn 0. Đọc lại đúng lịch sử của cả 200 khách |

### Chi phí theo kích thước trang

![Số SELECT theo số đơn trên trang đầu](results/selects.svg)

Nguồn [A.csv](results/A.csv) và [B1.csv](results/B1.csv). Đo cục bộ tại `c5009257` và `70ece1a`, kiểm tra lại các số đếm ở `e406dd90`. Với khách đọc 100 đơn, 2 SELECT dữ liệu đơn cộng 1 SELECT tài khoản và 6 lệnh điều khiển thành 9 lệnh. Trang rỗng giảm từ 2 xuống 1 SELECT dữ liệu đơn, nhưng tổng lệnh tăng từ 3 lên 8.

### Độ trễ trên Kaggle CPU

![Trung vị p95 GET admin theo quy mô dữ liệu](results/p95.svg)

Nguồn [ba cặp gốc](../results/Q-20261214T190558Z-ee587e/comparison.csv) tại A `c5009257`, B1 `35c8191e`, bộ đo `417d06cd`. Mỗi lượt có 20 client, làm nóng 30 giây, lấy mẫu 60 giây, timeout 6 giây và không gửi lại. p95 lấy từ mẫu thành công ở vị trí `ceil(0,95 × n)`.

| Trang admin 100 đơn trên 100.000 đơn | A | B1 |
| --- | ---: | ---: |
| n thành công từng lượt | 713 / 699 / 722 | 1.424 / 1.452 / 1.460 |
| p95 mỗi lượt (ms) | 2.135,036 / 2.296,625 / 2.094,476 | 971,949 / 988,264 / 962,621 |
| Trung vị p99 (ms) | 2.499,568 | 1.286,050 |
| Trung vị yêu cầu thành công mỗi giây | 11,883 | 24,200 |
| Trung vị CPU toàn máy | 99,67% | 99,47% |
| Lỗi / timeout | 0 / 0 | 0 / 0 |

**Giữ cách đọc theo lô.** p95 giảm 54,48%, vượt mục tiêu 30% ở ca chính. CPU toàn máy vẫn gần bão hòa. Không suy rộng sang tất cả truy vấn khách. Ở trang khách 100 đơn, hai lượt B1 chậm và một timeout vẫn nằm trong [phụ lục từng lượt](results/runs.csv). [Hai cặp có JMX](../results/Q-20261214T203454Z-81f9d7/comparison.csv) được báo riêng. Thí nghiệm thống kê MySQL tái hiện được truy vấn chậm, nhưng không có kế hoạch SQL của hai lượt ban đầu.

## Ownership

Người 1 phụ trách [B1](../../../PHA2_SPEC.md). Người 4 là người rà chéo theo phân công. Các điểm cần xem gồm số dòng của đơn cuối trang, thứ tự, `quantity × unitPrice = lineTotal` và tổng các dòng bằng `totalAmount`. [Ghi nhận kiểm tra B4](../../../docs/phase2/07-results.md#kiểm-tra-chéo-b4) nằm trong báo cáo nhóm.

### Merge Danger

Thay đổi có thể hoàn tác ở tầng đọc vì không có migration mới. Khi ghép cần giữ cả bean đọc đơn và cấu hình bảo vệ danh mục. Chạy lại kiểm thử quyền, đơn trùng giờ, giá chụp và X-01 nếu thay ánh xạ, phạm vi giao dịch hoặc cấu hình bảo mật.
