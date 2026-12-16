# B3 · Điều tiết đặt hàng trên Kaggle CPU

**Quyết định** · Giữ hai giới hạn tắt mặc định (L0). Khi 15 khách cùng tranh một sản phẩm, bật cả hai giới hạn (TB) giảm p95 xem hàng 78,72% so với L0, nhưng số đơn ghi được mỗi giây giảm 21,48%. Với mục tiêu ưu tiên đơn hoàn tất sau khi đạt ngưỡng dịch vụ, L0 có trung vị cao nhất ở cả hai phân bố. Chênh lệch với A nhỏ và các khoảng đo chồng lấn.

[Quy tắc chọn](../../../../docs/phase2/03-load-management.md) · [Cách chạy](../../README.md) · [Môi trường và SHA](machine.json) · [Cấu hình cố định](frozen.json)

## Đo gì và so với bản nào?

A là Pha 1 tại `c500925`. B3 và bộ phát tải dùng `6ddb7fc`. L0 tắt cả hai giới hạn, T bật hạn tốc, B giới hạn đồng thời, TB bật cả hai. Hai API tạo đơn và thanh toán giỏ dùng chung bộ lọc. Thí nghiệm tạo đơn trực tiếp, đồng thời thăm dò sản phẩm mỗi 200 ms. Mỗi khách gửi yêu cầu mới khi nhận phản hồi trước, kể cả khi bị từ chối.

- CPU Xeon 2,20 GHz, 4 luồng, giới hạn RAM 30 GiB. Java 21, MySQL 8.0.46, 10 kết nối và timeout 6 giây.
- [Dò tải](pilot-choice.json) chọn 10 và 15 khách. Khi tranh một mã, mức 20 và 50 khách lỡ lần lượt 21 và 64 kỳ xem hàng. [Dò tham số](tune-choice.json) chọn 47 quyền/giây, tích lũy 10, tối đa 6 thao tác ghi đồng thời khi bật giới hạn tương ứng.
- 5 cấu hình × 2 mức tải × 2 phân bố × 3 vòng = 60 lượt chính. Mỗi lượt làm nóng riêng 30 giây và đo 60 giây. Mỗi ô dưới đây là trung vị ba lượt. So A với các bản B3 để đánh giá thay đổi so với Pha 1. So L0 với T, B và TB để tách tác động của từng giới hạn.

### 1 mã hàng

| Khách | Bản | Đơn/giây | p95 xem hàng (ms) | p95 đặt thành công (ms) | Từ chối | Phục hồi GET (s) |
|---:|---|---:|---:|---:|---:|---:|
| 10 | A | 48,24 | 25,086 | 277,55 | 0,00% | 0,598 |
| 10 | L0 | 50,47 | 23,963 | 236,57 | 0,00% | 0,417 |
| 10 | T | 46,43 | 27,850 | 254,06 | 89,68% | 0,586 |
| 10 | B | 41,29 | 19,887 | 229,71 | 95,42% | 0,482 |
| 10 | TB | 42,76 | 19,214 | 181,60 | 95,31% | 0,517 |
| 15 | A | 51,14 | 141,816 | 352,08 | 0,00% | 0,530 |
| 15 | L0 | 52,39 | 135,946 | 334,85 | 0,00% | 0,539 |
| 15 | T | 46,50 | 147,313 | 370,32 | 88,67% | 0,555 |
| 15 | B | 40,37 | 31,929 | 219,77 | 95,11% | 0,481 |
| 15 | TB | 41,14 | 28,935 | 205,29 | 95,32% | 0,541 |

![Thông lượng theo cấu hình với 1 mã hàng](throughput-1.png)

### 100 mã hàng

| Khách | Bản | Đơn/giây | p95 xem hàng (ms) | p95 đặt thành công (ms) | Từ chối | Phục hồi GET (s) |
|---:|---|---:|---:|---:|---:|---:|
| 10 | A | 196,05 | 32,469 | 84,66 | 0,00% | 0,574 |
| 10 | L0 | 194,38 | 36,099 | 87,39 | 0,00% | 0,571 |
| 10 | T | 47,14 | 27,245 | 78,50 | 94,46% | 0,577 |
| 10 | B | 117,69 | 37,402 | 92,45 | 81,00% | 0,560 |
| 10 | TB | 46,91 | 28,869 | 75,85 | 94,54% | 0,566 |
| 15 | A | 167,10 | 91,264 | 149,74 | 0,00% | 0,537 |
| 15 | L0 | 174,69 | 86,415 | 145,30 | 0,00% | 0,561 |
| 15 | T | 47,14 | 42,115 | 101,47 | 94,16% | 0,570 |
| 15 | B | 115,50 | 52,376 | 108,66 | 82,91% | 0,570 |
| 15 | TB | 46,84 | 38,378 | 89,37 | 94,51% | 0,566 |

![Thông lượng theo cấu hình với 100 mã hàng](throughput-100.png)

## Vì sao kết quả khác nhau?

Khi tranh cùng một sản phẩm, nhiều giao dịch phải đợi khóa của cùng dòng tồn kho. Giới hạn đồng thời giữ số thao tác ghi đang xử lý ở mức 6, giúp các lượt xem bớt cạnh tranh kết nối. Với 15 khách, chỉ bật B đã đưa p95 xem hàng từ 135,946 xuống 31,929 ms. Chỉ bật T cho p95 147,313 ms. Khi mua phân tán trên 100 mã, L0 có thể ghi 174,69 đơn/giây, vì vậy hạn mức 47 quyền/giây khiến TB chỉ ghi được 46,84 đơn/giây.

Tỷ lệ từ chối tính trên yêu cầu đặt hàng. Phản hồi từ chối nhanh cho phép một khách ảo gửi nhiều yêu cầu mới. Ở TB, 15 khách và 1 mã, vòng 3 có 51.396 yêu cầu gồm 2.471 đơn, 48.567 lần hạn tốc và 358 lần hết suất. Tỷ lệ của vòng đó là 95,19%, trung vị ba vòng là 95,32%. Không thể suy ra tỷ lệ khách duy nhất bỏ mua.

## Đối soát và giới hạn

| Kiểm tra | Kết quả |
|---|---|
| 60 lượt chính | 1.774.195 POST gồm 288.253 đơn khớp phiếu bán và tồn, 993.042 lần hạn tốc và 492.900 lần hết suất. Không có POST hết thời gian |
| Dịch vụ xem hàng | 18.070/18.070 GET đã gửi hợp lệ. A, 15 khách, 100 mã, vòng 1 lỡ một kỳ thăm dò. Giữ nguyên lượt và mẫu số thực tế |
| L-08 sau tải | Phục hồi GET lâu nhất 0,605 giây. Cả 60 POST kiểm tra sau tải trả 201. Mẫu JVM của B và TB dùng tối đa 6 suất, cuối lượt còn 0 |
| L-07 riêng, 200 khách tranh 50 món | A và L0 đều có 50 đơn và 150 lần hết hàng. TB ghi 14 đơn, 172 lần 429 và 14 lần 503, tồn 36. Ba lượt lỡ 8, 6 và 1 kỳ GET, chỉ dùng kiểm tra nghiệp vụ |

Cả năm cấu hình ở mức tải cao đều đạt GET thành công ≥ 99%, POST hết thời gian ≤ 1% và phục hồi GET trong 5 giây. Dữ liệu chỉ mô tả hai mức tải đã thử. L0 giữ mã bộ lọc nhưng bỏ qua hai giới hạn.

## Đối chiếu số liệu

- [Dữ liệu từng lượt](runs.csv) gồm cả các bước dò và thử. Lọc `stage=main`, nhóm theo `mode, n, sku` rồi lấy min, trung vị, max riêng của từng cột để dựng [bảng so sánh](comparison.csv). Các cột p95 dùng ms, phục hồi dùng giây. Bảng đã gộp ba dòng tiêu đề thành một để dễ đọc.
- [Đối soát 63 lượt](audit.csv) tóm tắt dữ liệu từ `metadata.json` và `audit.json` của 60 lượt chính và 3 lượt L-07. Ghép theo `stage, mode, n, sku, rep`. Kiểm tra `orders = sales = stock_start − stock_end`. Mẫu phục hồi tách khỏi số đơn trong tải. Gói Kaggle gốc `B3-20261216T034033Z-1f25` do nhóm lưu riêng.
- [Phân bố phản hồi khi tranh 1 mã](outcomes-1.png) · [Phân bố phản hồi trên 100 mã](outcomes-100.png)
