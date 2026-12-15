# Kết quả kiểm thử và đo B4

## Kết quả chính trên Kaggle CPU ngày 15/12/2026

**B4 đạt mục tiêu ở 100.000 phiếu.** Trung vị p95 của POST điều chỉnh tồn kho giảm từ **634,32 ms xuống 36,87 ms** (giảm **94,19%**, mục tiêu ≥ 30%). Truy vấn tìm phiếu vừa ghi trả **1 dòng mỗi POST**. Cả 2.496 POST trong sáu lượt trả HTTP 201 và khớp với dữ liệu MySQL. Kết luận này áp dụng cho A và B4 chạy độc lập. Nhóm sẽ đo lại trên bản tích hợp C.

[Đặc tả I5](../../../docs/phase2/04-inventory.md) · [Notebook](Kaggle-B4.ipynb) · [Cách chạy](README.md#chạy-trên-kaggle-cpu) · [Từng lượt](../results/kaggle-i-20261215T050220Z/per-round.csv) · [Bảng tổng hợp](../results/kaggle-i-20261215T050220Z/paired.csv) · [Đối soát](../results/kaggle-i-20261215T050220Z/stock-audit.csv)

### Thiết kế phép đo

- [A `c500925`](https://github.com/Huy-hoc-it/store_ktpm_21/tree/c5009257fb3488cf63ded9209795cb85cb839354) là mã Pha 1. [B4 `f8cb70d`](https://github.com/Huy-hoc-it/store_ktpm_21/tree/f8cb70de552541b07046f146c610cb67650e4187) cung cấp cả bản cải tiến và [bộ đo chung](kaggle_compare.py). Thứ tự chạy là A–B4, B4–A, A–B4. Mỗi lượt có schema và JVM riêng, cùng server MySQL, làm nóng 30 giây trước khi đo.
- Một phiên CPU Intel Xeon 2,20 GHz, 4 luồng, giới hạn RAM 30 GiB, JDK 21, heap 256–1.024 MiB, MySQL 8.0.46, HikariCP tối đa 10 kết nối. [Cấu hình máy và phiên bản](../results/kaggle-i-20261215T050220Z/session.json) · [SHA và lịch chạy](../results/kaggle-i-20261215T050220Z/environment.json)
- Mỗi mức lịch sử dùng một SKU riêng. Một client gửi 100 POST luân phiên +1 và −1, timeout 6 giây, không gửi lại. Sắp độ trễ tăng dần và lấy mẫu thứ 95 của 100 lần thành công. Bảng dùng trung vị của ba p95 mỗi bản. Khoảng trong ngoặc là nhỏ nhất–lớn nhất. Tỷ lệ tính từ số gốc trước khi làm tròn.

| Phiếu ban đầu | A · p95 (ms) | B4 · p95 (ms) | Thay đổi p95 | Dòng trả về/POST A → B4 |
| ---: | ---: | ---: | ---: | ---: |
| 1.000 | 41,14 (36,10–45,78) | 43,31 (37,02–43,51) | Tăng 5,29% | 1.050,5 → 1 |
| 10.000 | 92,24 (90,17–99,33) | 35,76 (34,01–37,81) | Giảm 61,23% | 10.050,5 → 1 |
| 50.000 | 305,02 (299,86–341,97) | 36,89 (34,27–46,61) | Giảm 87,91% | 50.050,5 → 1 |
| 100.000 | 634,32 (613,26–647,53) | 36,87 (36,54–38,82) | **Giảm 94,19%** | 100.050,5 → 1 |

![Trung vị p95 theo số phiếu ban đầu, trục thời gian dùng thang logarit](../results/kaggle-i-20261215T050220Z/p95.png)

### Vì sao lịch sử lớn hưởng lợi nhiều hơn?

Trong giao dịch điều chỉnh, cả hai bản khóa sản phẩm, cập nhật tồn và ghi một phiếu. Điểm khác biệt nằm ở bước đọc lại để trả kết quả cho admin.

```mermaid
flowchart LR
    S[InventoryService ghi phiếu] --> A[A · byProduct]
    A --> H[MySQL trả toàn bộ lịch sử]
    H --> J[Java ánh xạ rồi lọc theo mã]
    S --> B[B4 · findByReference]
    B --> K[MySQL tìm theo mã và kiểm tra sản phẩm]
    K --> R[Java ánh xạ một dòng]
```

Ở A, lần ghi đầu tại mức 100.000 phiếu đọc lại 100.001 dòng, lần cuối đọc 100.100 dòng. Tổng cộng MySQL chuyển **10.005.050 dòng** trong 100 POST. Ở B4, [InventoryService](../../../src/main/java/vn/edu/sales/application/services/InventoryService.java) gọi qua cổng `InventoryStore`. [Adapter JDBC](../../../src/main/java/vn/edu/sales/infrastructure/persistence/product/JdbcInventoryStore.java) dùng khóa duy nhất `reference_code` có sẵn và kiểm tra `product_id`. [EXPLAIN](../results/kaggle-i-20261215T050220Z/B4/I/3/explain.json) cho thấy kiểu truy cập `const`. Bộ đếm thực tế ghi nhận **100 dòng** được xem xét và trả về trong 100 POST. Nếu thiếu phiếu, giao dịch phải rollback.

Giảm lượng dữ liệu truyền và số đối tượng cần ánh xạ giúp giải thích chênh lệch khi lịch sử lớn. Ở mức 100.000, trung vị thời gian giao dịch trung bình trên MySQL giảm từ 548,45 xuống 21,90 ms. RSS của JVM ở cuối mức này có trung vị 679,37 → 561,68 MiB. RSS chỉ được chụp trước và sau mỗi mức tải, nên chưa xác định được bộ nhớ đỉnh hay chi phí cấp phát riêng của truy vấn.

**Giới hạn ở 1.000 phiếu.** B4 vẫn giảm số dòng đọc và p50 giảm từ 32,12 xuống 28,08 ms, nhưng p95 tăng 2,18 ms. B4 có p95 cao hơn ở hai lượt đầu và thấp hơn ở lượt ba. Hai khoảng min–max chồng lấn. Khi lịch sử ngắn, phần tiết kiệm do tránh tải dữ liệu nhỏ hơn và biến động ở vài yêu cầu chậm có thể ảnh hưởng p95. Ba lượt chưa đủ để quy mức tăng cho một nguyên nhân cụ thể. Có thể chạy thêm hai cặp và ghi thời điểm GC để kiểm tra giả thuyết này.

### Kiểm tra tính đúng và chi phí còn lại

- **Ghi tuần tự.** 6 lượt × 4 mức × 100 POST = 2.400 phiếu điều chỉnh. Cả 24 nhóm đều hợp lệ. Tồn từng SKU bắt đầu và kết thúc ở 11. Xem [đối soát A](../results/kaggle-i-20261215T050220Z/A/I/1/audit.json) và [đối soát B4](../results/kaggle-i-20261215T050220Z/B4/I/1/audit.json).
- **Ghi đồng thời.** Mỗi lượt dùng 4 admin và 4 khách, mỗi người gửi 2 yêu cầu trên cùng SKU. Tổng cộng thêm 48 phiếu điều chỉnh và 48 đơn, mỗi đơn có đúng một SALE. Cả sáu lượt đều giữ tồn 11. Trung vị tổng thời gian chờ khóa InnoDB mỗi lượt giảm từ 32.749 xuống 2.815 ms, với 15 lần chờ mỗi lượt. Đây là tổng chờ trên server thử. Bộ đo không đo trực tiếp thời gian giữ từng khóa.
- **Đọc lịch sử.** Sau 100 lần ghi ở mức lớn nhất, GET cũ trên B4 trả 100.100 phiếu (trung vị 22.196.468 byte, 804,54 ms). Trang đầu 100 phiếu mất 34,45 ms, trang sâu cùng kích thước mất 205,84 ms. Cả hai lần COUNT đều xem xét 100.100 dòng. SELECT trang đầu chỉ xem xét 100 dòng, trang sâu phải đi qua 100.100 dòng do OFFSET. [Chi tiết SQL và HTTP](../results/kaggle-i-20261215T050220Z/B4/I/3/history_reads.json).
- **Phạm vi của số đo GET.** GET dùng timeout 45 giây, ghi riêng trong `history_reads.json`. Chỉ mức 1.100 phiếu sau ghi được kiểm tra tải đủ qua 11 trang. Đồng hồ GET cũ dừng trước bước giải mã JSON, còn lượt duyệt nhiều trang tính cả giải mã và ghép dữ liệu. Chưa thể kết luận tải toàn bộ lịch sử qua phân trang nhanh hơn.

## Bằng chứng cục bộ trên Docker Desktop

Nhóm chạy các ca dưới đây ngày 14–15/12/2026 với MySQL 8.4.13 và Java 21. Các số đo Docker phục vụ kiểm tra chức năng và bộ đo. Bảng Kaggle ở trên dùng riêng sáu lượt cùng phiên CPU.

Các ngày 07, 09 và 11/12 trong lịch sử Git của B4 là mốc kế hoạch. Sau khi chỉnh ngày Git, commit `d3c8008` trong báo cáo và `metadata.json` tương ứng với `f0ccb29`, còn commit nền `e09d599` của lượt xác minh ngày 15/12 tương ứng với `450f7d1`. Nội dung tệp trong mỗi cặp commit giống nhau. Các tệp đo giữ nguyên SHA và thời điểm chạy thực tế.

### Xác minh hai lỗi bộ đo ngày 15/12/2026

Chạy ba lượt B4 trên Docker Desktop, mỗi lượt dùng JVM và schema mới. Kiểm tra Performance Schema chưa có thống kê SQL phân trang trước khi chạy. Mỗi lượt thực hiện 100 POST tuần tự trên từng mức lịch sử 1.000, 10.000, 50.000 và 100.000 phiếu, rồi chạy tải tám client với hai yêu cầu mỗi client.

| Lượt | POST tuần tự | POST đồng thời | Kết quả đối soát |
| ---: | ---: | ---: | --- |
| 1 | 400 | 16 | Khớp toàn bộ |
| 2 | 400 | 16 | Khớp toàn bộ |
| 3 | 400 | 16 | Khớp toàn bộ |

Cả 1.248 phản hồi đều trả HTTP 201. Mỗi lần điều chỉnh tuần tự chỉ đọc một dòng để tìm phiếu. Cả ba lượt có đủ chín tệp kết quả, lưu riêng thời gian SQL của `COUNT(*)` và lệnh lấy trang. Số lượt của tải đồng thời khớp giữa `requests.csv`, `contention.json` và `metadata.json`. Dữ liệu thô lưu cục bộ cùng SHA của commit nền và hàm băm các tệp bộ đo đã sửa. Đây là lượt xác minh bản sửa B4 trên Docker.

### Kiểm tra sau khi sửa lỗi

Commit `d3c8008` bổ sung lỗi đọc lại phiếu B4 vào hợp đồng `ApiError`. Ca thử MySQL thay mã phiếu lúc INSERT. API trả `500 DATABASE_ERROR`, tồn kho và số phiếu giữ nguyên, sau khi gỡ trigger có thể điều chỉnh lại. Hai ca hồi quy xác nhận bộ đo phát hiện hai phiếu SALE gắn cùng một đơn và đối soát được giao dịch đã commit khi client mất phản hồi. Bộ 12 test MySQL chạy qua hai lần trên cùng môi trường thử.

Chạy thử bộ đo mới với 100 POST cho mỗi kích cỡ 1k, 10k, 50k và 100k. MySQL chỉ trả một dòng cho từng lượt điều chỉnh. Ca hỗn hợp ghi tám đơn và tám điều chỉnh, mọi phiếu khớp và tồn cuối giữ ở 11. Tổng cộng 416 POST trả 201 và được đối chiếu theo mã từng yêu cầu.

| Truy vấn trên 100.100 phiếu | Dòng trả về | Dòng xem xét | Thời gian phía MySQL (ms) |
| --- | ---: | ---: | ---: |
| COUNT ở trang đầu | 1 | 100.100 | 10,18 |
| SELECT ở trang đầu | 100 | 100 | 0,86 |
| COUNT ở trang sâu | 1 | 100.100 | 7,78 |
| SELECT ở trang sâu | 100 | 100.100 | 98,49 |

Lượt kiểm tra này chỉ chạy B4 trên Docker để xác nhận bộ đo, cách đối soát và định dạng tệp. Môi trường còn chạy test Java. Dùng lượt A–B4 đã ghim phiên bản trên Kaggle để kết luận về ngưỡng p95. [Dữ liệu lượt xác minh](results/runner-check-2026-12-14/)

### Kiểm thử chức năng

| Ca | Kết quả quan sát trên MySQL |
| --- | --- |
| I-01 | Nhập 5, xuất 3 từ kho 10, tồn cuối 12. Mã phiếu, số lượng, người thao tác và phiếu trả về khớp dữ liệu. |
| I-02 | Sai dữ liệu trả 400, xuất quá tồn và cộng tràn trả 409. Tồn và số phiếu giữ nguyên cho các yêu cầu bị từ chối. Xuất đến 0 thành công. |
| I-03 | Ràng buộc thử làm lệnh ghi phiếu trả 500. Kho vẫn là 10 và chỉ có phiếu mở kho. Gỡ ràng buộc, thử lại và tồn lên 17. |
| I-04 | Admin nhập 5 trong khi khách mua 2, tồn cuối 13. Hai phiếu nối tiếp theo thứ tự ghi thực tế. |
| I-05 | Hai tài khoản admin nhập song song mỗi người 1. Kho cuối 12, hai mã phiếu khác nhau, mỗi phản hồi có đúng người thực hiện. |
| I-06 | 25 phiếu trùng thời điểm chia thành 10/10/5. Trang kế rỗng và giữ tổng 25. Ghép ba trang thu được cùng dữ liệu và thứ tự của API cũ. |
| I-07 | Kiểm tra mã 400/401/403/404, lịch sử rỗng, trang rất sâu và sản phẩm ngừng bán. API giữ đúng hợp đồng. |
| I-08 | Đặt đơn nhiều dòng, hủy và checkout cạnh tranh. Mỗi sản phẩm có đúng SALE và SALE_REVERSAL theo giao dịch. Hai checkout nhận 201/409. |

Trong lần đo cục bộ ban đầu, ca kiểm tra số dòng trên HTTP quan sát 1.001 dòng ở A với 1.000 phiếu ban đầu và 1 dòng ở B4. Tổng cộng 9 ca kiểm thử MySQL tại thời điểm đó. Maven verify chạy 135 Surefire và 2 Failsafe, tất cả qua. 29 kiểm thử Python hồi quy và kiểm thử OpenAPI chạy thành công. OpenAPI đang phục vụ từ Spring Boot có endpoint phân trang mới.

### Phép đo đối chứng

Bản A là `c5009257fb3488cf63ded9209795cb85cb839354`. JAR B4 dùng code tại `cd6ad268f64ddaee2711b6bec4eac404545d3390`. Bộ phát tải và fixture theo `bfffabcf3e3f60f05d9a1502096c1ac916bec791`. Docker có 12 luồng CPU và 3,82 GiB RAM khả dụng, hai lượt A và B4 dùng các schema thử riêng trên cùng máy. Client dùng Python 3.14.5, Requests 2.34.2 và PyMySQL 1.1.2, gọi qua localhost. JVM được làm nóng 30 giây trước khi đo. Mỗi ô lấy trung vị ba lượt, mỗi lượt 30 POST liên tiếp trên sản phẩm mới của cùng kích cỡ lịch sử. Không phát lại request.

| Phiếu ban đầu | Dòng MySQL gửi mỗi POST A → B4 | HTTP p50 A → B4 (ms) | HTTP p95 A → B4 (ms) | HTTP p99 A → B4 (ms) | Giao dịch MySQL trung bình A → B4 (ms) | Điều chỉnh commit/giây A → B4 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.000 | 1.015,5 → 1 | 18,96 → 27,76 | 31,69 → 83,50 | 165,35 → 325,43 | 17,23 → 30,06 | 44,76 → 27,02 |
| 10.000 | 10.015,5 → 1 | 41,79 → 32,64 | 50,94 → 50,49 | 50,97 → 98,36 | 36,27 → 25,46 | 24,11 → 27,70 |
| 50.000 | 50.015,5 → 1 | 157,52 → 19,16 | 313,24 → 50,63 | 369,03 → 55,36 | 163,62 → 13,06 | 5,90 → 45,94 |
| 100.000 | 100.015,5 → 1 | 321,00 → 15,61 | 604,51 → 19,35 | 620,40 → 22,61 | 362,32 → 8,05 | 2,69 → 63,67 |

Trong mỗi lượt, A đọc cả 30 phiên bản lịch sử đang tăng dần. Ví dụ ở 100.000 phiếu ban đầu, số dòng trong từng response SQL tăng từ 100.001 đến 100.030, trung bình là 100.015,5. B4 trả đúng một dòng trong mọi lần đo. Kế hoạch MySQL của truy vấn theo mã dùng khóa `reference_code`, kiểu truy cập `const`, ước lượng một dòng. Truy vấn cũ dùng `idx_inventory_product_time` để lấy cả lịch sử. Tổng cộng 720 POST điều chỉnh được ghi nhận và đủ 24 lượt đối soát.

Ở 100.000 phiếu, p95 giảm **96,8%** trong phép đo cục bộ. Ở 1.000 phiếu p95 tăng và các lượt dao động đáng kể. RSS sau lượt 100.000 phiếu có trung vị khoảng 598 MiB ở A và 608 MiB ở B4. Hai tiến trình có trạng thái cấp phát JVM và lịch sử làm nóng khác nhau. Dữ liệu hiện có chưa cho phép kết luận B4 giảm bộ nhớ tiến trình hay tăng tốc trên bộ dữ liệu nhỏ.

![So sánh số dòng SQL, độ trễ, thời gian giao dịch và RSS](results/local-2026-12-14/comparison.png)

### Phân trang và thao tác đồng thời

- Trên B4 với 100.030 phiếu, API cũ tải khoảng 22,30 MB trong 1.119,79 ms. Trang đầu 100 phiếu tải 22,11 KB và mất 24,21 ms. Trang sâu 100 phiếu tải 22,37 KB và mất 111,39 ms. Chi phí đếm và bỏ qua dòng tăng về cuối lịch sử. Với 1.030 phiếu, tải đủ qua 11 trang mất 170,67 ms và truyền 228.064 byte. Một GET lấy toàn bộ cùng dữ liệu mất 46,98 ms và truyền 227.316 byte.
- Ca tám client gồm bốn admin và bốn khách, mỗi người gửi hai thao tác trên một sản phẩm có 100.000 phiếu. Cả A và B4 commit đủ tám lượt mua và tám lượt chỉnh, tồn cuối bằng tồn ban đầu là 11. p95 mua giảm từ 1.980,19 xuống 184,77 ms. Tổng thời gian chờ khóa InnoDB trong cửa sổ đo là 18.832 ms ở A và 1.217 ms ở B4, cùng 15 lần chờ. Lượt lặp thêm của A có 48.121 ms tổng chờ, cho thấy mức dao động của phép đo cục bộ.
- Thời gian phía MySQL là thời gian của cả giao dịch do Performance Schema đo. Chỉ số chờ khóa là tổng của các giao dịch ở server thử trong cửa sổ cạnh tranh. Thời gian giữ một khóa cụ thể cần phép đo riêng.

[Dữ liệu thô, kế hoạch truy vấn và đối soát A](results/local-2026-12-14/A/) · [Dữ liệu thô, kế hoạch truy vấn và đối soát B4](results/local-2026-12-14/B4/)
