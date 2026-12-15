# Kiểm tra cục bộ bản tích hợp bef5759 · 15/12/2026

Mã ứng dụng [bef5759](https://github.com/Huy-hoc-it/store_ktpm_21/tree/bef5759a3585f6f2721135ed5d81fff29ef882f6) đã có PR #6. Bộ đo sử dụng các thay đổi cục bộ cho C. Các lượt sau kiểm tra khả năng thu thập dữ liệu. Nhóm vẫn cần chốt B3 và chạy đối chứng A/C trên Kaggle CPU.

## Kiểm thử tự động

| Nhóm | Số ca qua |
|---|---:|
| Maven Surefire / Failsafe, JDK 21 | 169 / 6 |
| Python scripts, báo cáo Pha 1, chỉ số phục hồi | 29 + 2 + 3 |
| Bộ kho trên Docker MySQL 8.4 | 21 |
| Ma trận A/C, đóng gói và tổng hợp | 5 |
| **Tổng** | **235** |

Không có bài bị bỏ qua trong các nhóm đã chạy. Các ca giao thoa và tải thử sau đây được ghi riêng.

## Kiểm tra giao thoa

| Ca | Kết quả |
|---|---|
| X-01 | 200 khách, 6 đơn thành công, 177 lần 429, 17 lần 503 do hết suất. Có 301 lần đọc lịch sử và 16 lần đọc danh mục chồng thời gian với POST. Cả 200 lịch sử cuối đều khớp. 6 đơn, 6 dòng hàng, 6 phiếu SALE, tồn 50 → 44 |
| X-02 | Kiểm tra được 503 hết suất và 429 hết hạn mức kèm Retry-After. GET danh mục và readiness vẫn 200, không mở mạch |
| X-03 | Mất MySQL khiến readiness trả 503, liveness 200, kho 500 DATABASE_ERROR. Sau khi phục hồi, các phiếu còn đủ và đơn mới đưa tồn từ 17 xuống 16 |
| X-04 | Một đơn và bốn điều chỉnh hợp lệ, tồn 10 → 13. Thử mua 14 trả 409, không phát sinh thêm đơn |
| X-05 | Flyway V1/V2 và sáu bảng, smoke giỏ hàng, hai checkout cạnh tranh 201/409, mua sau phục hồi đều qua. Khớp 30 cặp phương thức và đường dẫn. Hai POST tạo đơn và checkout đều có 429, 503 và Retry-After trong file tĩnh và API đang chạy |

[Đối soát và cấu hình từng ca](cross.json). Lượt thử đầu gặp hai vấn đề ở công cụ kiểm tra. Bộ đọc tài liệu cần truy theo `$ref`. Ca X-01 đối chiếu mọi đơn trong schema nên phải chạy ở DB trống. Kết quả trên dùng lần chạy lại X-01 và X-03/X-05 trên các DB mới sau khi điều chỉnh cách kiểm tra. Các dự án Docker thử đã được dọn.

## Chạy thử bộ đo C

| Nhóm | Kết quả quan sát |
|---|---|
| I | 1.000 phiếu ban đầu, 4 POST thành công, mỗi POST truy xuất đúng 1 dòng để tìm phiếu mới. Ghi 14 GET thành 4 nhóm, gồm đọc cũ, trang đầu, trang sâu và ghép 11 trang đủ 1.004 phiếu. Ca 8 luồng ghi 4 đơn, 4 điều chỉnh và tồn đầu/cuối cùng 11 |
| Q | 1.000 đơn, 5 khách, 5 giây. Có 903 lượt đọc trang admin thành công, 0 lỗi. Trang 100 đơn dùng 2 SELECT dữ liệu đơn |
| L | 4 khách, 1 SKU, 5 giây. Có 163 đơn khớp 163 phiếu bán, 25/25 GET đúng. Có 1 khoảng GET lỡ lịch. Không dùng lượt này để chốt giới hạn |
| MIX | Locust 5 khách, 12 giây. 26 yêu cầu, 0 lỗi, 1 đơn được xác nhận. Chỉ dùng để kiểm tra bộ phát tải và đối soát |
| R | Trong lượt 30 giây, DB được phát hiện xuống ở giây 3,849, readiness báo lỗi sau đó 0,176 giây. GET ổn định trở lại sau 11,519 giây tính từ lúc MySQL sẵn sàng. Đơn thử sau phục hồi khớp DB |

I và X dùng môi trường Docker với Java 21. Q, L, MIX và R dùng JAR cùng bản, chạy trên JVM Windows (JDK 24) với MySQL 8.4 trong Docker. Cấu hình thử cho Q/L/MIX bật cả hai giới hạn, 50 lượt/giây, burst 10 và 6 suất ghi. Thông số này là ví dụ để chạy thử. Bộ đo R cục bộ điều khiển container MySQL riêng, còn notebook dùng tiến trình MySQL Linux. Các phép đo cục bộ chưa thay thế đủ các cặp A/C. Phần điều phối Linux trên Kaggle, cả ba vòng đo chính và cấu hình B3 cuối cùng chưa được kiểm chứng trong phiên này.

## Dữ liệu đối chiếu

[Maven](maven.txt) · [Q](Q/done.json) · [R](R/recovery.json) · [Đơn sau phục hồi](R/audit.json) · [L](L/audit.json) · [MIX](MIX/mix-audit.json) · [I từng yêu cầu](I/requests.csv) · [I tổng hợp](I/summary.csv) · [I đọc kho](I/history_reads.json) · [I tranh kho](I/contention.json)

Mã ứng dụng được giữ cố định. Các trường runner_sha trong tệp thử cục bộ có thể chỉ là tên thử hoặc SHA checkout nền. Để so sánh chính thức, dùng SHA-256 của nguồn đóng gói do [notebook](../../integration/README.md) ghi trong manifest.json.
