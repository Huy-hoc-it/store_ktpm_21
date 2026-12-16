# Đo tải B3 · Throttling và Bulkhead

[Đặc tả B3](../../docs/phase2/03-load-management.md) · [Quy trình đánh giá](../../docs/phase2/05-evaluation.md)

[Kaggle CPU · 60 lượt chính, biểu đồ và kiểm kê](results/kaggle-l-20261216T034033Z/README.md) · [Kết quả đo thử MySQL ngày 15/12/2026](results/local-20261215/REPORT.md)

B3 đặt bộ lọc sau phân quyền Spring Security. Hai POST `/api/orders` và `/api/cart/checkout` dùng chung token bucket và semaphore trong một JVM. Bộ lọc giữ suất qua toàn bộ luồng đồng bộ, kể cả commit và rollback. Hai tính năng mặc định tắt, có thể bật độc lập.

| Phiên bản | SHA ứng dụng | `ORDER_THROTTLE_ENABLED` | `ORDER_BULKHEAD_ENABLED` |
| --- | --- | --- | --- |
| A | `c5009257fb3488cf63ded9209795cb85cb839354` | — | — |
| L0 | `6ddb7fc` | `false` | `false` |
| T | `6ddb7fc` | `true` | `false` |
| B | `6ddb7fc` | `false` | `true` |
| TB | `6ddb7fc` | `true` | `true` |

Mặc định thử với `ORDER_RATE_PER_SECOND=50`, `ORDER_BURST=10`, `ORDER_WRITE_SLOTS=6` và pool Hikari tối đa 10. Nếu đổi pool hoặc các ngưỡng, truyền đúng giá trị thực vào ứng dụng và runner. `429 ORDER_RATE_EXCEEDED` trả số giây chờ token tiếp theo và `503 ORDER_CAPACITY_EXCEEDED` trả `Retry-After: 1`. Request được qua hạn tốc nhưng hết suất vẫn tiêu một token.

## Tái lập

Để lặp lại phép đo ngày 16/12, dùng [cấu hình đã chốt](results/kaggle-l-20261216T034033Z/frozen.json) cho cả ứng dụng và bộ đo. Đặt tốc độ 47 thay cho mặc định 50 khi bật T hoặc TB. Dùng 10 và 15 khách, mỗi mức trên 1 và 100 mã, với 30 giây làm nóng riêng và 60 giây đo. L0 là cấu hình được chọn cho bản tích hợp.

1. Build JAR từ SHA A và SHA B3 trong hai checkout. Dùng cùng JDK 21 và cùng cấu hình JVM, HTTP và Hikari. Dùng MySQL 8 riêng, schema thử, quyền ghi cho runner và tài khoản tổng hợp. Chạy một JAR mỗi lượt với profile `mysql` hoặc dùng Compose cho B3. Dùng cùng SHA runner cho cả A và B3.
2. Trong terminal chạy runner, đặt `B3_MYSQL_DATABASE`, `B3_MYSQL_USER` và `B3_MYSQL_PASSWORD`. Có thể đặt `B3_MYSQL_HOST`, `B3_MYSQL_PORT` và `MYSQL_CLI`. Tài khoản cần thấy bảng Flyway, có quyền tạo dữ liệu thử và đọc bảng nghiệp vụ. `--sample-row-locks` cần quyền đọc hai bảng khóa trong `performance_schema`. Runner chỉ chèn dữ liệu tổng hợp mới và giữ lại để đối soát.
3. Chạy lệnh sau với URL, SHA ứng dụng và SHA runner tương ứng. Dùng `--skus 1` cho SKU nóng, `--skus 100` cho phân tán. Dùng thư mục `--out` mới cho mỗi lượt.

```bash
python performance/phase2/benchmark_load.py --base-url http://127.0.0.1:18081 \
  --version TB --app-sha "$APP_SHA" --runner-sha "$RUNNER_SHA" \
  --clients 15 --skus 1 --seconds 60 --timeout 6 --sample-mysql --sample-row-locks \
  --pool-size 10 --slots 6 --rate 47 --burst 10 \
  --out performance/phase2/results/run-id/TB/hot/1
```

4. Ca L-07 dùng `--clients 200 --skus 1 --stock 50 --one-per-client`. Chạy A, L0 và TB riêng. A và L0 phải có 50 đơn commit. TB được phép từ chối theo hạn mức và số đơn commit không vượt 50. Ca phục hồi gửi ba GET liên tiếp và một đơn độc lập trên SKU riêng sau tải.
5. Với lượt đánh giá chính, làm nóng 30 giây bằng lượt riêng, chọn mức tải từ các lượt dò, làm mới schema hoặc khôi phục cùng snapshot, rồi lặp ít nhất ba lần mỗi cấu hình trên cùng Kaggle CPU. Luân phiên thứ tự và giữ toàn bộ lượt hợp lệ cùng ghi chú môi trường.

## Đọc kết quả

- `requests.csv` giữ thời gian từng lượt, mã HTTP, mã lỗi và ID đơn trả về. GET được phát theo lịch riêng 200 ms mặc định. CSV phân biệt probe trong tải và probe phục hồi.
- `summary.csv` giữ p50/p95/p99 và số mẫu theo endpoint, loại probe và kết quả. `audit.json` đối chiếu ID đơn với MySQL, biến động SALE, tồn đầu/cuối, tỷ lệ phản hồi và phục hồi. Khi có POST chưa rõ kết quả, ảnh chụp đối soát chỉ phản ánh thời điểm truy vấn và runner bỏ trống số đơn commit/giây.
- `metadata.json` giữ SHA, cấu hình do người chạy khai báo và thời điểm đo UTC. `samples.csv` tùy chọn ghi số kết nối MySQL đang hoạt động hoặc ngủ và số lượt chờ khóa dòng nếu bật. Các số này đo phía MySQL. Để đo số kết nối đang được mượn, luồng chờ pool và mức dùng semaphore cần thu thập thêm ở JVM.
- Tỷ lệ GET thành công lấy `get_valid / get_probes`. Tỷ lệ POST timeout hoặc bị từ chối lấy số lượt của từng nhóm chia cho tổng `post_outcomes`. Chỉ dùng `commit_per_second` khi đối soát hợp lệ và mọi kết quả POST đã biết.
