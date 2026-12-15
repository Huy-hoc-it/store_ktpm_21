# Đối chứng A/C trên Kaggle CPU

Bộ đo chạy hai phiên bản ứng dụng trên cùng phiên CPU. [Đặc tả đánh giá](../../../docs/phase2/05-evaluation.md) quy định điều kiện đo. Chỉ số của B1–B4 đã công bố dùng cho từng nhánh. Đợt A/C mới tách hoàn toàn khỏi các kết quả đó.

## 1. Đóng gói trên máy

Từ thư mục gốc của dự án, dùng Python 3.10 trở lên. Chọn một đường dẫn đích chưa tồn tại.

```powershell
python -B -m unittest discover -s performance/phase2/integration
python -B performance/phase2/integration/bundle.py ..\store_ktpm_21-evidence\Kaggle-C.ipynb
```

`Kaggle-C.ipynb` trong Git là mẫu. Hãy **import file đã đóng gói**. Lệnh trên đưa mã đo của nhóm vào một ô riêng trong bản xuất, không cần push script lên GitHub để chạy. Bundle chỉ lấy các tệp liệt kê trong `bundle.py`, bao gồm bộ đo Q tại đợt gốc, không kèm dữ liệu người dùng, log máy hoặc `.env`. Tên thư mục lịch sử Q được giữ cố định để dùng đúng bộ phát tải đã đo. Mã băm SHA-256 của công cụ nằm trong manifest cùng SHA ứng dụng và mã băm JAR.

## 2. Chạy thử

1. Tạo notebook riêng trên Kaggle, chọn CPU, Accelerator None và Internet On. Import bản đóng gói. Không cần cài Docker hoặc cung cấp tài khoản MySQL. Dùng phiên mới.
2. Giữ `PILOT=True`. Có thể chọn `KINDS=["I"]` trước. Chạy tuần tự các ô, gồm ô nguồn thu gọn. Script clone bản A tại `c500925` và bản C được chỉ định, mặc định `bef5759`. Nếu thay mã ứng dụng, dùng SHA công khai đầy đủ 40 ký tự.
3. Xem `progress.json`, tải ZIP từ Output. Với đủ 5 nhóm, pilot có 12 lượt. Cặp I thử 1.000 phiếu đầu, 4 POST tuần tự, GET cũ, trang đầu, trang sâu, ghép 11 trang và 8 luồng đồng thời. Giai đoạn làm nóng I vẫn kéo dài 30 giây.
4. Nếu một lượt thất bại, lưu ZIP và đánh dấu lý do. Thư mục dở dang không được ghi đè. Trong cùng phiên, nếu chỉ dừng ở ranh giới hai lượt, chạy lại ô thực thi để bỏ qua các lượt đã hoàn tất. Khi thay máy, thay cấu hình hoặc đứt giữa một cặp, tạo đợt mới và đo lại cả cặp. Không gắn nhãn chính thức cho dữ liệu pilot.

## 3. Sau khi có kết quả B3

Đặt `CONFIG` theo quyết định từ các lượt dò của Mạnh. Hai cờ `throttle`, `bulkhead` là giá trị Boolean, `rate` là token/giây, `burst` là dung lượng, `slots` là số suất ghi nhỏ hơn 10. Ghi hai mức `normal`, `high` đã chọn. Chốt `C_SHA` rồi chuyển `confirmed=True` và `PILOT=False` trong một phiên mới. Cấu hình tạm bị chặn nếu chưa xác nhận. Giữ nguyên các giá trị này qua các vòng.

| Nhóm | Kịch bản chính | Lượt A + C |
|---|---|---:|
| Q | 100.000 đơn, trang 100, admin và khách riêng, 20 client trong 60 giây, kiểm tra JSON và số SELECT | 12 |
| R | GET danh mục 10 lần/giây, dừng MySQL riêng ở giây 30, khởi động lại giây 60, theo dõi 120 giây | 6 |
| L | Hai mức tải × 1 và 100 SKU, 60 giây, GET độc lập mỗi 200 ms | 24 |
| I | Mỗi lượt đo 1k, 10k, 50k, 100k phiếu, 100 POST mỗi cỡ và thêm ca tranh kho | 6 |
| MIX | Tỷ lệ tác vụ Pha 1 là 60/15/10/10/5, 60 khách trong 300 giây, tăng 5 khách/giây | 6 |

Tổng 54 lượt, mỗi nhóm ba cặp A/C và đảo thứ tự ở vòng hai. Có thể chạy tách từng nhóm khi không đủ thời gian, nhưng giữ nguyên phần cứng, cấu hình và cùng máy cho mỗi cặp. Kiểm tra `manifest.json` trước khi tổng hợp. Mỗi lượt dùng MySQL và JVM mới, kiểm tra Flyway V1/V2. Cùng thông số bộ nhớ trong từng cặp. Heap tối đa 512 MiB cho R theo bộ đo sự cố, 1.024 MiB cho các ca còn lại.

## 4. Đọc kết quả

- `runs.csv` lưu từng chỉ số theo tình huống, phiên bản và vòng. `comparison.csv` chỉ tính trung vị một cột khi đủ mẫu của phiên bản đó. `C_minus_A` là chênh lệch tuyệt đối. Xem số mẫu và các lần lỗi trước khi kết luận. `complete` chỉ cho biết đã đủ lượt, không bảo đảm đạt ngưỡng hiệu năng.
- **Q** kiểm tra thứ tự, quyền, dữ liệu và mã băm JSON theo cặp. Xem thêm `probes.csv`, `summary.csv` và `audit.json`. Tách p95 trang admin và trang khách. Không bỏ các lượt chậm.
- **R** so sánh số lần vào adapter trong cửa sổ mất DB chung ngắn hơn của mỗi cặp. Phát hiện và phục hồi tính từ khi thăm dò độc lập quan sát DB xuống/lên. A chưa có readiness.
- **L** dùng nhãn C và chế độ thực tế L0, T, B hoặc TB. `jvm.csv` lấy mẫu Hikari và semaphore khoảng 100 ms, bao gồm đoạn phục hồi. Đỉnh quan sát có thể thấp hơn đỉnh thật. `samples.csv` ghi số chờ khóa từ MySQL. Không lấy thư mục `-warm` làm số liệu chính. Xem tỷ lệ timeout POST, GET đúng, đơn commit/giây, số từ chối, khoảng GET bị lỡ và thời gian phục hồi.
- **I** đối chiếu SQL và phiếu bán. `get_valid=0` cho biết đọc lỗi hoặc kiểm tra kết quả không đạt. Giữ kết quả POST hợp lệ, xem lỗi GET trong `requests.csv` và `history_reads.json`. Với lịch sử lớn, chỉ so sánh trang đầu/trang sâu, không suy diễn tổng chi phí tải hết.
- **MIX** tách `warm-*` và `mix-*`. So sánh p95 từng endpoint, lỗi và thông lượng. `mix-audit.json` kiểm tra số đơn, SALE và tồn của sản phẩm thử. Không lưu mật khẩu hay token của bộ khách.

Thời lượng, độ trễ và số mẫu của các nhóm khác nhau. Không cộng chung p95 hoặc tính trung bình phần trăm giữa các kịch bản. Giữ ZIP gốc cho nhóm rà soát trước khi chọn dữ liệu để công bố.
