# Kiểm tra nghiệp vụ sau tích hợp · 15/12/2026

[Mã ứng dụng](https://github.com/Huy-hoc-it/store_ktpm_21/tree/bef5759a3585f6f2721135ed5d81fff29ef882f6) · [Đối soát và cấu hình từng ca](cross.json) · [Kết quả Maven](maven.txt) · [Bộ kiểm thử hiện hành](../../../../docs/phase2/08-integration-checklist.md)

Mỗi ca dùng dữ liệu thử riêng. X-01 và X-02 bật giới hạn đặt hàng để kiểm tra tác động đến truy vấn đơn và danh mục. Các số liệu dưới đây dùng để xác nhận nghiệp vụ.

## Kiểm tra giao thoa

| Ca | Kết quả |
|---|---|
| X-01 | 200 khách, 6 đơn thành công, 177 lần 429, 17 lần 503 do hết suất. Có 301 lần đọc lịch sử và 16 lần đọc danh mục chồng thời gian với POST. Cả 200 lịch sử cuối đều khớp. 6 đơn, 6 dòng hàng, 6 phiếu SALE, tồn 50 → 44 |
| X-02 | Kiểm tra được 503 hết suất và 429 hết hạn mức kèm Retry-After. GET danh mục và readiness vẫn 200, không mở mạch |
| X-03 | Mất MySQL khiến readiness trả 503, liveness 200, kho 500 DATABASE_ERROR. Sau khi phục hồi, các phiếu còn đủ và đơn mới đưa tồn từ 17 xuống 16 |
| X-04 | Một đơn và bốn điều chỉnh hợp lệ, tồn 10 → 13. Thử mua 14 trả 409, không phát sinh thêm đơn |
| X-05 | Flyway V1/V2 và sáu bảng, smoke giỏ hàng, hai checkout cạnh tranh 201/409, mua sau phục hồi đều qua. Khớp 30 cặp phương thức và đường dẫn. Hai POST tạo đơn và checkout đều có 429, 503 và Retry-After trong file tĩnh và API đang chạy |
