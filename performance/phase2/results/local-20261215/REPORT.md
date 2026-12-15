# B3 · Đo thử trên MySQL cục bộ ngày 15/12/2026

Một lượt thử trên một SKU nóng với 20 khách cho thấy bulkhead cải thiện thời gian phản hồi GET trong khi giảm thông lượng đơn. A đạt 147,0 đơn commit/giây và p95 GET 94,1 ms. B đạt 63,6 đơn/giây và 22,0 ms. TB đạt 50,7 đơn/giây và 20,4 ms. T riêng trả nhiều 429 và có p95 GET 158,8 ms. Các kết quả này chỉ mô tả lượt đo cục bộ, với 26 GET trong tải cho mỗi cấu hình.

![Phân bố kết quả POST, thông lượng đơn và p95 GET](hot-sku.png)

## Môi trường và mã đã đo

- Windows 11, Intel Core i5-12500H, JDK 21.0.13, Python 3.14.6, MySQL 8.0.43 chạy trong tiến trình lab riêng trên loopback. Hikari tối đa 10 kết nối. B và TB dùng 6 suất. T và TB dùng 50 lượt/giây, burst 10.
- A dùng mã ứng dụng và `pom.xml` của `c5009257fb3488cf63ded9209795cb85cb839354`. JAR A được build tại `0979671` trước các thay đổi B3. `git diff c500925 0979671 -- src pom.xml` xác nhận hai phần này trùng nhau.
- Mã ứng dụng B3 được chốt ở `ac3c52e`. Runner chung là `a3ca44467c07121559d0691804871585fa30aeeb`. Từng `metadata.json` lưu SHA đầy đủ.
- Lượt đo thử kéo dài 5 giây với 20 client, kho 1.000.000 mỗi SKU, timeout 6 giây, GET định kỳ 200 ms. Mỗi cấu hình chạy một lượt theo thứ tự A → L0 → T → B → TB. A và TB có thêm lượt phân tán trên 100 SKU. Hai lượt tranh kho dùng 200 khách, mỗi khách gửi một POST, 50 món và timeout 10 giây. Các SKU và tài khoản thử được tạo riêng cho từng lượt.

## Kết quả quan sát

POST p95 trong bảng chỉ tính HTTP 201. Tệp `summary.csv` cũng lưu p95 của toàn bộ POST và từng nhóm từ chối. Thời gian phục hồi kết thúc ở GET thành công thứ ba liên tiếp sau khi các client POST hoàn tất. Cột chờ khóa đếm số quan hệ chờ hàng đang thấy trong `performance_schema.data_lock_waits` tại mẫu cao nhất. Một giao dịch có thể xuất hiện trong nhiều quan hệ.

| Lượt | Đơn | Đơn/giây | 409 hết hàng | 429 | 503 hết suất | Timeout POST | GET đúng/đã gửi | p95 GET (ms) | p95 POST 201 (ms) | Phục hồi GET (s) | Chờ khóa đỉnh |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [A · 1 SKU](A-sku1/) | 749 | 147,0 | 0 | 0 | 0 | 0 | 26/26 | 94,1 | 166,4 | 0,523 | 45 |
| [L0 · 1 SKU](L0-sku1/) | 552 | 107,8 | 0 | 0 | 0 | 0 | 26/26 | 152,7 | 268,0 | 0,501 | 45 |
| [T · 1 SKU](T-sku1/) | 257 | 51,1 | 0 | 5.134 | 0 | 0 | 26/26 | 158,8 | 395,5 | 0,594 | 36 |
| [B · 1 SKU](B-sku1/) | 322 | 63,6 | 0 | 0 | 6.040 | 0 | 26/26 | 22,0 | 123,2 | 0,569 | 15 |
| [TB · 1 SKU](TB-sku1/) | 254 | 50,7 | 0 | 6.356 | 5 | 0 | 26/26 | 20,4 | 63,9 | 0,611 | 6 |
| [A · 100 SKU](A-sku100/) | 3.227 | 642,8 | 0 | 0 | 0 | 0 | 26/26 | 53,4 | 50,1 | 0,599 | 0 |
| [TB · 100 SKU](TB-sku100/) | 254 | 50,7 | 0 | 7.233 | 5 | 0 | 26/26 | 22,5 | 38,3 | 0,610 | 0 |
| [A · 200 khách, 50 món](A-race/) | 50 | 44,4 | 150 | 0 | 0 | 0 | 3/3 | 746,8 | 817,9 | 0,499 | 45 |
| [TB · 200 khách, 50 món](TB-race/) | 6 | 11,4 | 0 | 190 | 4 | 0 | 3/3 | 22,5 | 524,5 | 0,495 | 0 |

Tồn cuối của ca tranh kho là 0 ở A và 44 ở TB. Cả chín lượt đều đối soát đúng ID đơn, phiếu SALE và chuỗi tồn. POST thăm dò sau tải trả 201 ở cả chín lượt. Riêng ca tranh kho A ghi nhận ba khoảng probe bị lỡ, được lưu trong `audit.json`.

## Kiểm thử và phạm vi kết luận

- `mvn -B -ntp clean verify` qua 139 ca Surefire, gồm ArchUnit, và 6 ca Failsafe. Không có ca lỗi hoặc bị bỏ qua. Các test B3 kiểm tra hạn mức dùng chung, 401/403, hai chiều tranh một suất trong lúc có khóa dòng H2, GET khi suất đang bận và hoàn tác sau lỗi ghi audit. Bộ hồi quy mặc định xác nhận hành vi khi hai cơ chế tắt.
- Hai bộ Python qua tổng cộng 29 ca. `docker compose config --quiet` thành công. Docker Engine chưa có sẵn, nên phép đo MySQL chạy bằng tiến trình thử Windows riêng.
- A và L0 có chênh lệch đáng kể trong lượt 5 giây. Cần các lượt làm nóng và lặp lại mới tách được chi phí bộ lọc khỏi dao động môi trường. Client ghi theo vòng kín, vì vậy cấu hình từ chối nhanh có thể phát nhiều POST hơn trong cùng thời gian.
- Chưa có lượt Kaggle CPU theo quy trình chính, số liệu mức dùng semaphore và hàng chờ Hikari, hay kết quả tích hợp C. Chưa chốt cấu hình bật mặc định. [Lệnh tái lập](../../README.md)
