# Pha 2 · Kết quả thực nghiệm

[Phân công](../../PHA2_SPEC.md) · [Quy trình đo](05-evaluation.md) · [Phạm vi nghiệm thu](08-integration-checklist.md) · [B1](../../performance/phase2/order-query/HANDOFF.md) · [B2](02-reliability-report.md) · [B3][l] · [B4][i]

**Phạm vi báo cáo** · Đối chứng [A](https://github.com/Huy-hoc-it/store_ktpm_21/tree/c5009257fb3488cf63ded9209795cb85cb839354) với từng cải tiến B1–B4. Nhóm giữ bản ghép C `bef5759` ở mức kiểm tra chức năng và chạy thử. Do giới hạn thời gian, nhóm chưa thực hiện 54 lượt A/C chính thức. Không dùng kết quả thử để suy ra hiệu năng khi các cải tiến cùng hoạt động.

## Kết quả trước và sau từng thay đổi

Các phiên Kaggle CPU cùng ghi nhận Intel Xeon 2,20 GHz, 4 luồng và giới hạn RAM 30 GiB. Đối chiếu môi trường [Q](../../performance/phase2/results/Q-20261214T190558Z-ee587e/environment.json), [R](../../performance/phase2/results/kaggle-r-20261214T185919Z/environment.json), [L](../../performance/phase2/results/kaggle-l-20261216T034033Z/machine.json) và [I](../../performance/phase2/results/kaggle-i-20261215T050220Z/session.json). Mỗi bài dùng cùng cấu hình cho hai phía. Giới hạn bộ nhớ JVM của R là 512 MiB, các bài khác là 1.024 MiB.

Các chỉ số hiệu năng dùng trung vị ba lượt của từng điều kiện. p95 là thời gian mà khoảng 95% yêu cầu hoàn tất trong mức đó hoặc nhanh hơn. Với độ trễ, tỷ lệ giảm là `(A − B) / A × 100%`. Các phép đo Docker được ghi riêng. Xem cả số đơn đã ghi và phản hồi lỗi trước khi nhận xét một bản chạy nhanh hơn.

| Ca và chỉ số | A chạy lại | B tương ứng | Đánh giá |
| --- | ---: | ---: | --- |
| [Q · SELECT dữ liệu đơn, trang 100](../../performance/phase2/order-query/results/B1.csv) · Docker | 102 | B1 · 2 | Đạt ≤ 3. Trang rỗng 2 → 1, đạt ≤ 2 |
| [Q · p95 admin 100/100.000, ms](../../performance/phase2/results/Q-20261214T190558Z-ee587e/comparison.csv) · Kaggle | 2.135,036 | B1 · 971,949 | Giảm 54,48%, mục tiêu ≥ 30% |
| Q · p95 khách 100/100.000, ms · Kaggle gốc | 1.463,115 | B1 · 4.071,094 | Tăng 178,25%. Giữ cả timeout và lượt chậm |
| [R · phát hiện mất DB qua ready, giây][r] · Kaggle | Chưa có ready | B2 · 1,607 | Đạt ≤ 3 giây |
| [R · số lượt vào adapter cùng cửa sổ mất DB][rp] | 315 | B2 · 15 | Giảm 95,24%, mục tiêu ≥ 70% |
| [R · MySQL sẵn sàng đến GET ổn định, giây][r] | 3,686 | B2 · 12,375 | Đạt ≤ 15 giây nhưng chậm hơn A 8,689 giây |
| [L · p95 xem hàng, 15 khách tranh 1 mã, ms][l] | 141,816 | B3 L0 · 135,946 / TB · 28,935 | TB giảm 79,60% so với A, nhưng từ chối 95,32% yêu cầu đặt hàng |
| [L · đơn ghi/giây, 15 khách tranh 1 mã][l] | 51,14 | B3 L0 · 52,39 / TB · 41,14 | Cả hai cấu hình đạt ngưỡng dịch vụ, L0 ghi được nhiều đơn hơn |
| [L · đơn ghi/giây, 15 khách mua trên 100 mã][l] | 167,10 | B3 L0 · 174,69 / TB · 46,84 | Khi ít tranh kho, hạn tốc làm giảm thông lượng rõ rệt |
| [I · dòng tìm phiếu mới/POST][ip] · Kaggle, 100.000 phiếu đầu | 100.050,5 | B4 · 1 | Đạt một dòng mỗi lần tra cứu |
| [I · p95 POST điều chỉnh, ms][ip] · Kaggle, 100.000 phiếu đầu | 634,32 | B4 · 36,87 | Giảm 94,19%, mục tiêu ≥ 30% |
| I · p95 POST điều chỉnh, ms · Kaggle, 1.000 phiếu đầu | 41,14 | B4 · 43,31 | Tăng 5,29%, khoảng dao động ba lượt chồng lấn |

## Dữ liệu và quyết định

### Q · Thái, đọc danh sách đơn

Giữ cách phân trang ID trước JOIN. [A](../../performance/phase2/order-query/results/A.csv) và [B1](../../performance/phase2/order-query/results/B1.csv) được kiểm tra trên 10 trang mỗi bản. [34 lượt Kaggle](../../performance/phase2/order-query/results/runs.csv) có 2 nhóm `all` và `success` trên từng lượt. Không cộng hai nhóm với nhau. Xem [p95 từng lượt của ca chính](../../performance/phase2/order-query/HANDOFF.md#độ-trễ-trên-kaggle-cpu).

Ba cặp ban đầu dùng B1 `35c8191e`. Hai [cặp bổ sung](../../performance/phase2/results/Q-20261214T203454Z-81f9d7/comparison.csv) giữ cùng JAR nhưng thêm JMX, cho p95 khách 1.529,21 → 476,44 ms. Không thay hai lượt xấu bằng hai lượt mới. [Ô đối chứng](../../performance/phase2/order-query/phase-2-order-query-performance-benchmark-cqrs.ipynb) xác nhận thống kê cũ có thể gây quét toàn bảng. Chưa có bằng chứng xác định kế hoạch truy vấn của hai lượt chậm.

### R · Tú, mất và phục hồi MySQL

[Ba cặp Kaggle][r] dùng 10 GET/giây trong 120 giây, 1.200 GET mỗi lượt, 0 timeout. So sánh số cuộc gọi adapter trong cửa sổ DB lỗi chung của từng cặp, khoảng 31,4 giây. [Chi tiết cặp][rp] và [dòng thời gian lượt 1][rt] tách thời điểm ready, thử mạch và GET ổn định.

| Lượt | A / B2 vào adapter | B2 phát hiện (s) | GET ổn định A / B2 (s) | GET đúng A / B2 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 315 / 23 | 0,804 | 3,686 / 13,160 | 856 / 755 |
| 2 | 315 / 15 | 1,607 | 3,692 / 12,365 | 856 / 763 |
| 3 | 315 / 15 | 1,608 | 3,480 / 12,375 | 856 / 763 |

Giữ việc tách readiness khỏi liveness. Mạch mở giảm số lần gọi DB nhưng tiếp tục từ chối đến khi được thử lại. Cân nhắc thời gian mở mạch dựa trên số GET thành công. GET ổn định của A có trung vị 3,686 giây.

### L · Mạnh, điều tiết đặt hàng

[60 lượt chính trên Kaggle][l] gồm A và bốn cấu hình B3, tải 10 và 15 khách, 1 và 100 mã hàng. Mỗi lượt đo 60 giây sau 30 giây làm nóng. Tổng cộng 288.253 đơn khớp phiếu bán và tồn trên 1.774.195 yêu cầu đặt hàng. Không có POST hết thời gian, 18.070/18.070 GET đã gửi hợp lệ, phục hồi lâu nhất 0,605 giây. Một kỳ GET bị lỡ trên A được giữ trong [bảng từng lượt](../../performance/phase2/results/kaggle-l-20261216T034033Z/runs.csv).

Tắt cả hai giới hạn (L0) là cấu hình mặc định được chọn. Khi tranh 1 mã ở 15 khách, bật cả hai (TB) so với L0 giảm p95 xem hàng 78,72% nhưng giảm đơn/giây 21,48%. Mốc 79,60% trong bảng dùng A làm đối chứng. A và L0 có khoảng đo chồng lấn. Chưa thể quy lợi ích cho bộ lọc khi tắt.

[Xem đồ thị](../../performance/phase2/results/kaggle-l-20261216T034033Z/throughput-1.png) · [Đối soát L-07 và L-08](../../performance/phase2/results/kaggle-l-20261216T034033Z/audit.csv) · [Lượt cục bộ trước đó](../../performance/phase2/results/local-20261215/REPORT.md)

### I · Huy, lịch sử kho

[Notebook B4](../../performance/phase2/inventory/Kaggle-B4.ipynb) chạy ba cặp A/B4 trên cùng phiên Kaggle CPU ngày 15/12/2026. Bản B4 và bộ đo cùng dùng [`f8cb70d`][b4]. Ở 100.000 phiếu, mỗi lượt 100 POST. P95 của A là 647,53 / 613,26 / 634,32 ms. B4 đạt 36,54 / 36,87 / 38,82 ms. [Bảng từng lượt](../../performance/phase2/results/kaggle-i-20261215T050220Z/per-round.csv) và [biểu đồ](../../performance/phase2/results/kaggle-i-20261215T050220Z/p95.png) cho thấy lợi ích rõ nhất khi lịch sử lớn.

Giữ cách tìm theo mã phiếu duy nhất ngay trong giao dịch. A tải toàn bộ lịch sử rồi lọc trong Java. B4 trả đúng một dòng và giữ nguyên hợp đồng HTTP. Toàn bộ 2.400 POST tuần tự và [96 POST từ tám client](../../performance/phase2/results/kaggle-i-20261215T050220Z/stock-audit.csv) trả 201 và khớp số liệu MySQL. [Báo cáo B4][i] tách kết quả Kaggle khỏi các lượt Docker ban đầu ([A][ia], [B4][ib], mỗi lượt 30 POST).

## Kiểm tra chéo B4

Mốc rà mã [`f8cb70d`][b4] so với `0979671`. Phạm vi [I3, I-06 và I5](04-inventory.md). [Bài thử MySQL](../../performance/phase2/order-query/check_inventory_page.py) chạy trên bản B1 + B4 cục bộ, tạo 24 phiếu bên cạnh một phiếu mở kho.

**Quy ước đo**

- [InventoryService][is] bao kiểm tra sản phẩm và lấy trang trong một giao dịch. [JdbcInventoryStore][ij] dùng `product_id` cho cả đếm và lấy trang, sắp theo `created_at, id`. Nhật ký xác nhận thứ tự bắt đầu giao dịch → COUNT → lấy trang → COMMIT trên cùng kết nối. Nên dùng chung phần sắp xếp giữa hai API để tránh lệch về sau.
- [Bộ đo GET của B4][bench] ở đợt gốc dùng timeout 45 giây, trong khi cấu hình chung ghi 6 giây. Báo cáo B4 đã tách hai mức timeout. Từng GET cũ chưa có dòng tương ứng trong `requests.csv` và `summary.csv`. [Bộ đo A/C](../../performance/phase2/inventory/README.md) dùng chung timeout 6 giây, ghi từng GET và tổng hợp theo loại, kể cả khi lỗi.

**Đối chiếu đặc tả**

- Khi 25 phiếu trùng giờ, bốn trang trả 10/10/5/0, có đủ 25 ID duy nhất. Khi đưa các ID chẵn về thời điểm sớm hơn, thứ tự vẫn đúng theo thời gian rồi ID. Cả hai lần ghép trang đều bằng toàn bộ mảng API cũ. Ca mới bổ sung cho [test trùng giờ của B4][it].
- Đồng hồ của [GET cũ][bench] dừng trước giải mã JSON. Thời gian ghép trang lại gồm giải mã, nối mảng và so khớp. Cần đo đến cùng điểm ở hai bên trước khi dùng con số 46,98 và 170,67 ms để kết luận. Ba cặp Kaggle đã xác nhận mục tiêu POST. Chi phí tải đủ qua nhiều trang vẫn cần đo với cùng cách tính thời gian.

Tóm tắt rà soát gồm hai vấn đề ghi số liệu và một gợi ý bảo trì theo quy ước, hai hạn chế phương pháp và bằng chứng theo đặc tả. Không phát hiện lỗi phân trang trong các ca đã thử.

## C · Kiểm tra chức năng và chạy thử, ngoài bảng đo chính

[Hồi quy với L0 ngày 16/12](08-integration-checklist.md) xác nhận 240 ca tự động đạt và checkout cạnh tranh chỉ ghi một đơn. Đợt ngày 15/12 dưới đây dùng cấu hình thử khác. Không cộng số ca của hai đợt.

[Điều kiện nghiệm thu và phần còn thiếu](08-integration-checklist.md) · [Dữ liệu Kaggle gốc](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08/manifest.json) · [Biểu đồ và bảng pilot](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/README.md)

Ngày 15/12/2026, [đợt cục bộ](../../performance/phase2/results/local-c-bef5759/README.md) ghi nhận **235 ca qua, 0 bỏ qua**. X-01 đến X-05 được kiểm tra riêng với cấu hình thử. Trên Kaggle CPU, **12/12 lượt pilot** có dấu hoàn tất và kiểm kê hợp lệ theo bộ đo lúc chạy. Mỗi cặp chỉ có một lượt mỗi bản. Cấu hình C bật cả hai giới hạn, 50 token/giây, burst 10, 6 suất ghi. Kết quả dưới đây chỉ xác nhận quy trình.

| Kịch bản thử | A | C | Cần lưu ý |
|---|---:|---:|---|
| Q admin, p95 (ms) | 391,840 | 51,537 | 1.000 đơn, 5 khách, 5 giây |
| Q khách, p95 (ms) | 384,887 | 56,412 | Hai vai trò đều qua đối chiếu JSON, 102 → 2 SELECT trên trang 100 đơn |
| R, số lượt gọi adapter khi DB ngừng | 83 | 9 | So trong cùng khoảng mất kết nối |
| R, thời gian ổn định sau khi DB lên (giây) | 1,862 | 2,891 | C phục hồi chậm hơn trong lượt thử |
| L, số đơn khớp phiếu bán | 216 | 218 | Cả hai 26/26 GET hợp lệ. Chưa phát sinh 429 hoặc 503 do giới hạn |
| I, p95 điều chỉnh (ms) | 27,809 | 24,873 | 4 POST mỗi bản trên lịch sử 1.000 phiếu |
| MIX, số lỗi / yêu cầu | 0/30 | 0/32 | Mỗi bản chỉ có một POST đơn hàng. Bộ đo lúc chạy kiểm kê theo tổng |

[Phiên bản bộ đo đã chạy](https://github.com/Huy-hoc-it/store_ktpm_21/tree/9be372a610cb3513db07bf973142e17a79d51720/performance/phase2/integration) có mã băm trong manifest. [Báo cáo tính lại](../../performance/phase2/results/AC-pilot-20261215T163658Z-43ce08-report/comparison.csv) giữ các giá trị gốc và bổ sung chỉ số từ mẫu thô. Các số trong lượt thử chỉ xác nhận khả năng chạy bộ đo.

## Hồi quy ghép thử tại máy

[Nhật ký tóm tắt, SHA cây nguồn và SHA-256 JAR][reg] ghi các phiên bản thật. Từ `0979671`, dùng lần lượt B1 `e406dd90`, B4 `f8cb70d`, B2 `eaafec0`, B3 `6ddb7fc` trong thư mục tạm. Không sửa mã ứng dụng của các nhánh. B2 và B4 cùng bổ sung endpoint nên có xung đột ở `README.md` và `scripts/test_openapi.py`. Bản thử dùng đúng 30 thao tác, giữ phép so khớp toàn bộ đường dẫn, phương thức và trạng thái với controller.

| Cây thử | Surefire | Failsafe | Python | Lỗi / thất bại / bỏ qua |
| --- | ---: | ---: | ---: | ---: |
| B1 | 139 | 2 | 27 + 2 | 0 / 0 / 0 |
| B1 + B4 | 139 | 2 | 27 + 2 | 0 / 0 / 0 |
| B1 + B4 + B2 | 164 | 2 | 28 + 2 | 0 / 0 / 0 |
| B1 + B4 + B2 + B3 | 168 | 6 | 28 + 2 | 0 / 0 / 0 |

Mỗi bước chạy Maven `clean verify`, `unittest discover -s scripts` và `unittest performance.test_report`. Bản ghép thử cuối còn khớp 8 phản hồi HTTP của A, khớp số SQL B1 trên 10 trang và qua Q-06 khi chuyển trạng thái 37 đơn.

### X-01 trên Docker MySQL 8.4.13

[Script chạy lại](../../performance/phase2/order-query/check_shared_sku.py) tạo 200 khách, mỗi người đặt một đơn một dòng, mỗi dòng một món từ kho 50. Tám luồng đọc lịch sử đồng thời. Chỉ đếm GET có khoảng thực thi giao với ít nhất một POST. Kiểm tra riêng 200 lịch sử sau tải, so ID người mua, đơn, sản phẩm, giá, số lượng, tổng, SALE và tồn với MySQL. Không retry. Timeout của bài kiểm tra chức năng này là 20 giây.

| Bản thử | 201 | 409 | 429 | 503 hết suất | GET đồng thời | Đơn / dòng / SALE | Tồn cuối |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 50 | 150 | 0 | 0 | 16 | 50 / 50 / 50 | 0 |
| Ghép thử, tắt giới hạn | 50 | 150 | 0 | 0 | 16 | 50 / 50 / 50 | 0 |
| Ghép thử, TB 50/giây, burst 10, 6 suất | 6 | 0 | 184 | 10 | 171 | 6 / 6 / 6 | 44 |

Cả ba trường hợp đúng lịch sử, khớp toàn bộ ID và không lệch tồn. [Bằng chứng][reg] giữ cả lần thăm dò một luồng. Mức từ chối thay đổi theo lịch chạy. Đây là kiểm thử chức năng, không dùng để xếp hạng thông lượng. Với C chính thức, cần chốt SHA, chạy lại Q, X-01 và các [ca giao thoa](05-evaluation.md) trên bản nhóm chọn.

## Cách tìm lại phiên bản đã đo

Đợt Kaggle B3 dùng ứng dụng và bộ đo tại `6ddb7fc`. Hai dòng B3 và L bên dưới chỉ áp dụng cho lượt cục bộ trước đó. Một số SHA trong metadata khác lịch sử nhánh hiện tại. Đối chiếu SHA cây Git cho thấy các cặp sau có cùng nội dung.

| Thành phần | SHA ghi trong dữ liệu | SHA trong lịch sử hiện tại | Cây Git chung |
| --- | --- | --- | --- |
| B2 và bộ đo R | `3aee595` | [`b2507ac`](https://github.com/Huy-hoc-it/store_ktpm_21/tree/b2507ac938546103258f985c227e7ffa86302ff5) | `f5bfde10afdc8e6bfafd6730d5f99134afa69585` |
| B3 cục bộ | `ac3c52e` | [`940fd32`](https://github.com/Huy-hoc-it/store_ktpm_21/tree/940fd327bcdf341bb15ab7ebdc8bf7c981196c27) | `d683b532a5429b428164299f07bebcbb3989ad4f` |
| Bộ đo L cục bộ | `a3ca444` | [`de04210`](https://github.com/Huy-hoc-it/store_ktpm_21/tree/de0421095562fdf28a19aaad263d5fa7eb7340f8) | `ca1436e0482954d18729bb6679690812fd1b3381` |

[reg]: ../../performance/phase2/order-query/results/regression.json
[r]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/eaafec0b0f85cd9d2bcdfe2e661559ddab03d1d7/performance/phase2/results/kaggle-r-20261214T185919Z/comparison.csv
[rp]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/eaafec0b0f85cd9d2bcdfe2e661559ddab03d1d7/performance/phase2/results/kaggle-r-20261214T185919Z/paired.csv
[rt]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/eaafec0b0f85cd9d2bcdfe2e661559ddab03d1d7/performance/phase2/results/kaggle-r-20261214T185919Z/timeline-1.svg
[l]: ../../performance/phase2/results/kaggle-l-20261216T034033Z/README.md
[i]: ../../performance/phase2/inventory/RESULTS.md
[ip]: ../../performance/phase2/results/kaggle-i-20261215T050220Z/paired.csv
[ia]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/f8cb70de552541b07046f146c610cb67650e4187/performance/phase2/inventory/results/local-2026-12-14/A/adjustments.json
[ib]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/f8cb70de552541b07046f146c610cb67650e4187/performance/phase2/inventory/results/local-2026-12-14/B4/adjustments.json
[b4]: https://github.com/Huy-hoc-it/store_ktpm_21/tree/f8cb70de552541b07046f146c610cb67650e4187
[is]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/f8cb70de552541b07046f146c610cb67650e4187/src/main/java/vn/edu/sales/application/services/InventoryService.java#L35-L44
[ij]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/f8cb70de552541b07046f146c610cb67650e4187/src/main/java/vn/edu/sales/infrastructure/persistence/product/JdbcInventoryStore.java#L37-L55
[bench]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/f8cb70de552541b07046f146c610cb67650e4187/performance/phase2/inventory/benchmark.py#L194-L227
[it]: https://github.com/Huy-hoc-it/store_ktpm_21/blob/f8cb70de552541b07046f146c610cb67650e4187/performance/phase2/inventory/test_history_page.py#L15-L30
