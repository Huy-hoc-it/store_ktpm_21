# Kiểm thử chức năng và hồi quy Pha 2

[Đặc tả](../../PHA2_SPEC.md) · [Quy trình kiểm thử](05-evaluation.md) · [Kết quả thực nghiệm](07-results.md) · [Đối soát X-01 đến X-05](../../performance/phase2/results/local-c-bef5759/README.md)

Các kiểm thử xác nhận quyền truy cập, trạng thái đơn, tồn kho và khả năng hoàn tác. Các phép đo độ trễ và thông lượng nằm trong báo cáo riêng của từng cải tiến.

## Bộ kiểm thử hiện hành

Ứng dụng dùng JDK 21. Nhóm chạy kiểm thử kho trên Docker Compose với MySQL 8.4 và cơ sở dữ liệu riêng. Cả hai giới hạn đặt hàng đều tắt (L0). Các ca kiểm tra lỗi 429 và 503 do giới hạn dùng cấu hình riêng.

| Nhóm | Đạt | Lỗi hoặc thất bại | Bỏ qua |
|---|---:|---:|---:|
| Maven Surefire, gồm kiểm tra kiến trúc | 169 | 0 | 0 |
| Maven Failsafe | 6 | 0 | 0 |
| Python · công cụ kiểm thử và OpenAPI | 29 | 0 | 0 |
| Python · báo cáo Pha 1 | 2 | 0 | 0 |
| Python · chỉ số phục hồi | 3 | 0 | 0 |
| Python · kho với Docker MySQL | 21 | 0 | 0 |
| **Tổng** | **230** | **0** | **0** |

Các kết quả Java được ghi nhận ngày 16/12/2026 trên mã ứng dụng `bef5759`. Ngày 17/12/2026, nhóm chạy lại 55 ca Python, gồm 21 ca kho trên MySQL. Các nhóm trong bảng được tính một lần.

## Kiểm tra API và MySQL trên cơ sở dữ liệu mới

Các thao tác dưới đây kiểm tra luồng thực tế và được ghi riêng với bảng kiểm thử tự động.

| Phép thử | Quan sát |
|---|---|
| Sẵn sàng | Đủ sáu bảng nghiệp vụ, Flyway V1/V2, API health và OpenAPI |
| Đặt đơn | Tồn 20 → 19 |
| Thanh toán giỏ | Tồn 19 → 17, giỏ trống |
| Hai yêu cầu thanh toán cùng giỏ | HTTP 201 và 409, đúng một đơn, một phiếu SALE, tồn 17 → 15, giỏ trống |
| Điều chỉnh kho | Trả về đúng phiếu đã ghi, câu truy vấn tìm lại phiếu trả một dòng |

## Tái lập

Xem [cách tạo DB thử](05-evaluation.md) và [cấu hình kiểm thử kho](../../performance/phase2/inventory/README.md). Đặt `INVENTORY_EXPECTED_ROWS=1` khi thử bản đã tích hợp B4. Sau khi thiết lập các biến môi trường, chạy từ thư mục gốc trên PowerShell.

```powershell
.\mvnw.cmd -B --no-transfer-progress clean verify
python -B -m unittest discover -s scripts
python -B -m unittest performance.test_report
python -B -m unittest discover -s performance/phase2/reliability
python -B -m unittest discover -s performance/phase2/inventory
```
