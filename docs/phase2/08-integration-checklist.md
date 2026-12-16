# Kiểm tra điều kiện nghiệm thu Pha 2 · 16/12/2026

[Đặc tả chung](../../PHA2_SPEC.md) · [Quy trình đo](05-evaluation.md) · [Bảng kết quả](07-results.md) · [Cách chạy và tổng hợp A/C](../../performance/phase2/integration/README.md)

**Kết luận hiện tại.** Mã ứng dụng tích hợp tại `bef5759` đã qua kiểm tra chức năng cục bộ với cấu hình thử. B3 chưa có số liệu chính thức trên Kaggle trong repo. Chưa thể kết luận hiệu năng của C.

## Đối chiếu mục 6 của đặc tả

| Điều kiện | Bằng chứng | Còn phải làm |
|---|---|---|
| Mỗi nhánh có vấn đề, thay đổi, cách chạy, số liệu và đánh đổi | [B1](../../performance/phase2/order-query/HANDOFF.md), [B2](02-reliability-report.md), [B3 cục bộ](../../performance/phase2/results/local-20261215/REPORT.md), [B4](../../performance/phase2/inventory/RESULTS.md) | Mạnh bổ sung đối chứng B3 trên Kaggle, biểu đồ, giải thích lựa chọn và giới hạn |
| Truy được bản ứng dụng và bộ đo | [SHA và cây Git của các nhánh](07-results.md), [manifest A/C thử](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08/manifest.json) | Xác nhận SHA C cuối, SHA-256 bộ đo, môi trường và cấu hình trước đợt chính |
| Kiểm thử tự động và nghiệp vụ | [235 ca qua, 0 bỏ qua](../../performance/phase2/results/local-c-bef5759/README.md), [kết quả X-01 đến X-05](../../performance/phase2/results/local-c-bef5759/cross.json) và [Maven](../../performance/phase2/results/local-c-bef5759/maven.txt) | Chạy hồi quy X trên cấu hình cuối, lưu riêng A ở những ca có đối chứng và xác minh lại nếu SHA thay đổi |
| Đối chứng cùng môi trường và báo cáo cả lượt xấu | [Pilot 12 lượt](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/README.md), [dữ liệu từng lượt](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08/runs.csv) | Đo chính thức và báo trung vị, khoảng dao động, lỗi, timeout, từ chối. Không thay lượt chậm bằng lượt bổ sung |
| Trình bày lợi ích, chi phí và giới hạn | [Bảng theo từng quyết định](07-results.md), [kịch bản trình bày](06-defense.md) | Đối chiếu lại bốn kết luận và kiểm tra khả năng mở dữ liệu, biểu đồ ngoại tuyến sau đợt chính |

## Standards

Rà soát bộ đo thử [9be372a](https://github.com/Huy-hoc-it/store_ktpm_21/tree/9be372a610cb3513db07bf973142e17a79d51720/performance/phase2/integration) theo [quy trình đo, mục 1, 5 và 6](05-evaluation.md). Bản kế tiếp xử lý ba thiếu sót và một điểm trùng mã.

1. MIX chưa lưu seed. Bản mới đặt cùng seed theo vòng cho A và C, tách lượt làm nóng, lưu seed trong tệp kiểm kê.
2. Kiểm tổng SALE có thể bỏ qua hai đơn bù trừ sai lệch. [Kiểm kê MIX](../../performance/phase2/integration/mixed_audit.py) đối chiếu ID đơn trả về, từng dòng hàng, tiền, phiếu và chuỗi tồn trong từng pha.
3. Thông lượng gộp gồm cả lỗi. [Bảng API](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/endpoints.csv) tách toàn bộ mẫu và mẫu 2xx hợp lệ, ghi n và p50/p95/p99. Thông lượng thành công và thông lượng tổng được ghi riêng.
4. [Cấu hình chung](../../performance/phase2/integration/matrix.py) tạo cùng nhãn L0, T, B hoặc TB cho JVM và bộ phát tải.

## Spec

Ba yêu cầu MIX trên và hai mục dưới đây tạo thành năm điểm cần kiểm tra theo đặc tả.

- Lịch chạy phải khớp manifest đã chốt. Bộ chạy từ chối danh sách kịch bản khác manifest. [Bộ xuất báo cáo](../../performance/phase2/integration/publish.py) đối chiếu lượt, cấu hình và kiểm kê trước khi tạo bảng.
- Ma trận chính có Q 100.000 đơn. Đối chiếu thêm mốc 1.000 và 10.000 theo [mục 4](05-evaluation.md) trước khi kết luận đủ phạm vi Q của C. Pilot 1.000 chỉ chạy 5 giây. Ca X nằm ngoài 54 lượt. Hồ sơ X hiện tại trên C chưa thay thế đối chứng chức năng A. Với cơ chế riêng của C, ghi hành vi của A hoặc không áp dụng.

Tổng hợp rà soát gồm 3 thiếu sót quy trình và 1 nhận xét về mã ở Standards, 5 điểm ở Spec có 3 điểm chung. Rủi ro lớn nhất của cả hai phần là kiểm kê theo tổng có thể bỏ sót đơn sai phiếu. Các sửa đổi không thay đổi dữ liệu pilot đã lưu.

## Kiểm tra bổ sung ngày 16/12

- Chạy 48 bài kiểm thử Python, đủ 29 bài trong scripts, 2 bài báo cáo Pha 1, 3 bài phục hồi, 4 bài CLI kho và 10 bài tích hợp. Tất cả đều qua. Các nhóm này có bài đã chạy trong đợt 235 ca nên không cộng hai tổng. [Bài kiểm thử báo cáo](../../performance/phase2/integration/test_publish.py) dùng dữ liệu thật cho 12 lượt pilot và mẫu tổng hợp để kiểm tra cách tính ba vòng.
- Chạy riêng MIX trên C cục bộ với MySQL 8.4, 5 khách, 12 giây, seed 2101. [Kiểm kê](../../performance/phase2/results/local-mix-20261216/mix-audit.json) khớp 1 đơn, 1 SALE, tồn 100.000 → 99.999, [18 yêu cầu](../../performance/phase2/results/local-mix-20261216/mix-requests.csv) không lỗi. Lần khởi động Locust đầu tiên thiếu đường dẫn pywin32 trên Windows, đã bổ sung và chạy lại trong container mới.
- ZIP Kaggle gốc có SHA-256 `5ccd1e715f421e656198f8587cb1a4e428ea68f8c936bb02193c05a76838ab77`. Đã đối chiếu 120 tệp. Bảng tính lại khớp tất cả cột gốc. Bộ đo mới chưa chạy trên Kaggle. Không suy ngược kết quả kiểm kê chi tiết từ pilot cũ.

## Thứ tự chốt kết quả

1. Người 3 hoàn thành 60 lượt đối chứng B3, L-07 và L-08. Chốt hai mức tải, hai cờ, tốc độ, burst, số suất ghi và pool dựa trên dữ liệu.
2. Nhóm xác nhận SHA ứng dụng và bộ đo. Thử lại bản đóng gói mới, kiểm tra X-01 đến X-05 và các mốc Q bổ sung. Người 2 duyệt hợp đồng lỗi, người 4 đối chiếu đơn và kho.
3. Khi đã chốt B3, đặt `confirmed=True` và `PILOT=False` trong phiên mới. Đo 54 lượt gồm Q 12, R 6, L 24, I 6 và MIX 6. Kiểm tra phần cứng, lịch đảo thứ tự, mẫu thiếu, từ chối và số liệu phục hồi.
4. Người 1 tổng hợp bảng A/C từ cùng đợt. Lưu dữ liệu đã làm sạch, cập nhật [kết quả](07-results.md) và ghi chi phí còn lại, đặc biệt độ trễ trang khách, phục hồi DB, thông lượng khi giới hạn và chi phí lịch sử kho nhỏ.
