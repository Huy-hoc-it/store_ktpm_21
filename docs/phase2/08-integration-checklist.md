# Kiểm tra điều kiện nghiệm thu Pha 2 · 16/12/2026

[Đặc tả chung](../../PHA2_SPEC.md) · [Quy trình đo](05-evaluation.md) · [Bảng kết quả](07-results.md) · [Cách chạy và tổng hợp A/C](../../performance/phase2/integration/README.md)

**Phạm vi chốt** · Nhóm đánh giá từng thay đổi qua A/B1–B4. Bản ghép C dùng để kiểm tra chức năng và khả năng phối hợp. [12 lượt thử](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/README.md) không thay thế 54 lượt A/C trong thiết kế ban đầu.

## Hồi quy trên cấu hình L0 ngày 16/12/2026

Mã ứng dụng trên `phase2/integration` tại `f8232fe` trùng `bef5759` ở `src`, `pom.xml` và cấu hình chạy. Nhóm dùng JDK 21 và Docker Compose với MySQL 8.4 trong một dự án thử riêng. Hai cờ `ORDER_THROTTLE_ENABLED` và `ORDER_BULKHEAD_ENABLED` đều tắt. Các giá trị 47 quyền/giây, tích lũy 10 và 6 suất không có tác dụng trong L0.

| Nhóm | Đạt | Lỗi hoặc thất bại | Bỏ qua |
|---|---:|---:|---:|
| Maven Surefire, gồm kiểm tra kiến trúc | 169 | 0 | 0 |
| Maven Failsafe | 6 | 0 | 0 |
| Python · công cụ kiểm thử và OpenAPI | 29 | 0 | 0 |
| Python · báo cáo Pha 1 | 2 | 0 | 0 |
| Python · chỉ số phục hồi | 3 | 0 | 0 |
| Python · bộ đo tích hợp và xuất báo cáo | 10 | 0 | 0 |
| Python · kho với Docker MySQL | 21 | 0 | 0 |
| **Tổng trong đợt này** | **240** | **0** | **0** |

Để lặp lại, xem [lệnh Maven và Python](../../README.md#9-kiểm-thử-và-xử-lý-lỗi), [cách tạo DB thử](05-evaluation.md) và [bộ kiểm thử kho](../../performance/phase2/inventory/README.md). Trên bản tích hợp đặt `INVENTORY_EXPECTED_ROWS=1`.

Kiểm tra API và MySQL sau khi khởi động mới, ghi riêng ngoài 240 ca trên.

| Phép thử | Quan sát |
|---|---|
| Sẵn sàng | Đủ sáu bảng nghiệp vụ, Flyway V1/V2, API health và OpenAPI |
| Đặt đơn | Tồn 20 → 19 |
| Thanh toán giỏ | Tồn 19 → 17, giỏ trống |
| Hai yêu cầu thanh toán cùng giỏ | HTTP 201 và 409, đúng một đơn, một phiếu SALE, tồn 17 → 15, giỏ trống |
| Điều chỉnh kho | Trả về đúng phiếu đã ghi, câu truy vấn tìm lại phiếu trả một dòng |

## Đối chiếu với kế hoạch

| Hạng mục | Bằng chứng và giới hạn |
|---|---|
| Bốn đối chứng trước và sau | [Bảng kết quả](07-results.md) liên kết dữ liệu từng bài, gồm cả lượt chậm và tác động bất lợi. [B3](../../performance/phase2/results/kaggle-l-20261216T034033Z/README.md) có 60 lượt chính, L-07 riêng và kiểm tra phục hồi L-08 |
| Phiên bản và phần cứng | Đối chiếu SHA và thông số CPU, RAM trong từng gói. Không gộp p95 khác kịch bản |
| Kiểm thử chức năng | [X-01 đến X-05](../../performance/phase2/results/local-c-bef5759/cross.json) dùng các cấu hình thử của đợt trước. Hồi quy L0 bên trên kiểm tra lại luồng chính. Chưa lặp toàn bộ X trên A và C. Riêng X-02 phải bật giới hạn để kiểm tra 429 và 503 |
| Hiệu năng tích hợp | Chưa có 54 lượt chính và các mốc Q bổ sung của C. Do giới hạn thời gian, nhóm chưa đánh giá hiệu năng tổng thể hoặc tác động qua lại dưới tải kéo dài |

## Rà soát bộ đo sau lần chạy thử

Rà soát bộ đo thử [9be372a](https://github.com/Huy-hoc-it/store_ktpm_21/tree/9be372a610cb3513db07bf973142e17a79d51720/performance/phase2/integration) theo [quy trình đo, mục 1, 5 và 6](05-evaluation.md). Bản kế tiếp xử lý ba thiếu sót và một điểm trùng mã.

1. MIX chưa lưu seed. Bản mới đặt cùng seed theo vòng cho A và C, tách lượt làm nóng, lưu seed trong tệp kiểm kê.
2. Kiểm tổng SALE có thể bỏ qua hai đơn bù trừ sai lệch. [Kiểm kê MIX](../../performance/phase2/integration/mixed_audit.py) đối chiếu ID đơn trả về, từng dòng hàng, tiền, phiếu và chuỗi tồn trong từng pha.
3. Thông lượng gộp gồm cả lỗi. [Bảng API](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/endpoints.csv) tách toàn bộ mẫu và mẫu 2xx hợp lệ, ghi n và p50/p95/p99. Thông lượng thành công và thông lượng tổng được ghi riêng.
4. [Cấu hình chung](../../performance/phase2/integration/matrix.py) tạo cùng nhãn L0, T, B hoặc TB cho JVM và bộ phát tải.

## Đối chiếu với thiết kế ban đầu

Ba yêu cầu MIX trên và hai mục dưới đây tạo thành năm điểm cần kiểm tra theo đặc tả.

- Lịch chạy phải khớp manifest đã chốt. Bộ chạy từ chối danh sách kịch bản khác manifest. [Bộ xuất báo cáo](../../performance/phase2/integration/publish.py) đối chiếu lượt, cấu hình và kiểm kê trước khi tạo bảng.
- Ma trận chính có Q 100.000 đơn. Đối chiếu thêm mốc 1.000 và 10.000 theo [mục 4](05-evaluation.md) trước khi kết luận đủ phạm vi Q của C. Pilot 1.000 chỉ chạy 5 giây. Ca X nằm ngoài 54 lượt. Hồ sơ X hiện tại trên C chưa thay thế đối chứng chức năng A. Với cơ chế riêng của C, ghi hành vi của A hoặc không áp dụng.

Tổng hợp rà soát gồm 3 thiếu sót quy trình và 1 nhận xét về mã ở Standards, 5 điểm ở Spec có 3 điểm chung. Rủi ro lớn nhất của cả hai phần là kiểm kê theo tổng có thể bỏ sót đơn sai phiếu. Các sửa đổi không thay đổi dữ liệu pilot đã lưu.

## Kiểm tra bộ đo trước đợt hồi quy L0

- Chạy 48 bài kiểm thử Python, đủ 29 bài trong scripts, 2 bài báo cáo Pha 1, 3 bài phục hồi, 4 bài CLI kho và 10 bài tích hợp. Tất cả đều qua. Các nhóm này có bài đã chạy trong đợt 235 ca nên không cộng hai tổng. [Bài kiểm thử báo cáo](../../performance/phase2/integration/test_publish.py) dùng dữ liệu thật cho 12 lượt pilot và mẫu tổng hợp để kiểm tra cách tính ba vòng.
- Chạy riêng MIX trên C cục bộ với MySQL 8.4, 5 khách, 12 giây, seed 2101. [Kiểm kê](../../performance/phase2/results/local-mix-20261216/mix-audit.json) khớp 1 đơn, 1 SALE, tồn 100.000 → 99.999, [18 yêu cầu](../../performance/phase2/results/local-mix-20261216/mix-requests.csv) không lỗi. Lần khởi động Locust đầu tiên thiếu đường dẫn pywin32 trên Windows, đã bổ sung và chạy lại trong container mới.
- ZIP Kaggle gốc có SHA-256 `5ccd1e715f421e656198f8587cb1a4e428ea68f8c936bb02193c05a76838ab77`. Đã đối chiếu 120 tệp. Bảng tính lại khớp tất cả cột gốc. Bộ đo mới chưa chạy trên Kaggle. Không suy ngược kết quả kiểm kê chi tiết từ pilot cũ.
