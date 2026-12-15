# Kiểm thử và đo cải tiến tồn kho B4

**Đo bản tích hợp C**. Đọc [quy trình A/C](../integration/README.md). Dùng `--version C` để chạy cùng ca điều chỉnh và phân trang như B4. Mỗi lần gọi CLI trong notebook tương ứng một lượt. `--timeout` áp dụng cho cả GET và POST, mặc định 6 giây. GET cũ và từng trang dừng đồng hồ sau giải mã JSON. Tổng thời gian đọc hết các trang là tổng các GET, loại thời gian nối danh sách và so sánh. Các thao tác `first` và `deep` được đo riêng, không cộng vào `traverse`.

Khi đọc lại kết quả Kaggle cũ, giữ nguyên quy tắc của bộ đo tại SHA cũ. Các GET lịch sử cũ dùng timeout 45 giây và ranh giới đo khác nhau. Không ghép những mẫu đó vào bảng A/C mới.

Xem đặc tả I-01 đến I-08 và tiêu chí đánh giá. [Đặc tả B4](../../../docs/phase2/04-inventory.md) · [Quy trình Kaggle](../../../docs/phase2/05-evaluation.md) · [Kết quả kiểm thử và biểu đồ](RESULTS.md)

## Chạy kiểm thử trên MySQL

Dùng hai lần khởi động riêng với cùng phiên bản Java và MySQL. Bản A dùng commit `c5009257fb3488cf63ded9209795cb85cb839354`. Bản B4 dùng commit `f8cb70de552541b07046f146c610cb67650e4187` trên nhánh `phase2/inventory`. Chạy cùng thư mục script B4 cho hai bản, kể cả khi JAR đang chạy được build từ A. Chọn MySQL riêng cho bài thử, vì script tạo tài khoản, sản phẩm, phiếu thử và thêm tạm một ràng buộc để thử rollback.

Các lệnh từ thư mục gốc repo. Thiết lập thông tin Compose của môi trường thử theo README dự án trước khi chạy. Cấp tài khoản đo quyền đọc Performance Schema và bật bộ đếm ở phần dưới.

```powershell
docker compose up --build -d --wait
python -m pip install -r performance/phase2/inventory/requirements.txt
$env:INVENTORY_BASE_URL = "http://127.0.0.1:$env:API_HOST_PORT"
$env:INVENTORY_DB_PORT = $env:MYSQL_HOST_PORT
$env:INVENTORY_DB_USER = $env:MYSQL_USER
$env:INVENTORY_DB_PASSWORD = $env:MYSQL_PASSWORD
$env:INVENTORY_MONITOR_USER = 'root'
$env:INVENTORY_MONITOR_PASSWORD = $env:MYSQL_ROOT_PASSWORD

# A có 1.000 phiếu trước POST và đọc lại 1.001 dòng.
$env:INVENTORY_EXPECTED_ROWS = '1001'
python -B performance/phase2/inventory/test_adjustment.py

# Sau khi trỏ các biến vào môi trường B4, chạy bộ kiểm thử đầy đủ.
$env:INVENTORY_EXPECTED_ROWS = '1'
python -B -m unittest discover -s performance/phase2/inventory -p "test_*.py" -v
```

`INVENTORY_DB_HOST` mặc định là `127.0.0.1`. `INVENTORY_DB_NAME` mặc định là `single_store_team`. `BOOTSTRAP_ADMIN_EMAIL` và `BOOTSTRAP_ADMIN_PASSWORD` phải có trong môi trường của tiến trình Python. Dùng quyền đăng ký để tạo khách hàng dùng trong kiểm thử. Hai ca I-03 thêm rồi gỡ CHECK hoặc trigger trong khối dọn dẹp. Tài khoản giám sát của bộ test cần có quyền TRIGGER trên schema thử. Workflow CI chạy bộ test trên một MySQL riêng sau khi kiểm tra Flyway và checkout.

## Chạy trên Kaggle CPU

1. Tải [Kaggle-B4.ipynb](Kaggle-B4.ipynb) và nhập vào một notebook Kaggle mới. Chọn **Accelerator → None** và bật **Settings → Turn on internet**. Nếu gặp `Could not resolve host: github.com`, kiểm tra Internet trước khi chạy lại.
2. Chọn **Run All**. Notebook tự cài JDK 21, MySQL 8 và thư viện Python, clone repo, kiểm tra SHA rồi chạy thử năm yêu cầu đồng thời. Máy chủ MySQL chỉ nghe trên localhost. Dùng phiên trống để hai cổng 3306 và 18082 không bị chiếm.
3. Giữ nguyên phiên cho cả sáu lượt. Bản A là `c5009257fb3488cf63ded9209795cb85cb839354`. Bản B4 và bộ đo cùng dùng `f8cb70de552541b07046f146c610cb67650e4187`. Notebook lấy mã nguồn từ nhánh `phase2/inventory` và checkout đúng SHA. Không dùng HEAD của nhánh tích hợp để tái tạo kết quả này.
4. Tải `B4-Kaggle-<UTC>.zip` từ Output. Kiểm tra `verdict.json`, `paired.csv`, `stock-audit.csv` và `p95.png`. Giữ cả các lượt lỗi. Không đưa log máy chủ, mật khẩu hay tệp cấu hình tạm lên Git.

[Bộ kết quả ngày 15/12/2026](../results/kaggle-i-20261215T050220Z/) giữ nguyên nội dung các tệp của ZIP. Theo [quy ước bàn giao](../../../docs/phase2/05-evaluation.md), thư mục `NN-<bản>-repeat-<lượt>` trong ZIP được đặt tại `<bản>/I/<lượt>/` trong Git. Ví dụ `03-B4-repeat-2` tương ứng với [B4/I/2](../results/kaggle-i-20261215T050220Z/B4/I/2/). Xem thứ tự đầy đủ trong `environment.json`. Mỗi thư mục có một lượt của một phiên bản.

Runner ghim SHA của A và B4, build mỗi bản một lần, luân phiên A–B4, B4–A, A–B4. Mỗi lượt có JVM và schema thử mới, 30 giây làm nóng, 100 lần điều chỉnh cho từng kích cỡ và tải 8 client. Runner ghi cấu hình chung vào `environment.json`. Chỉ đưa `valid_for_comparison=true` vào phép tính, đồng thời công bố các lượt lỗi và chạy lại cả cặp khi thiếu lượt hợp lệ.

Runner lấy được thời gian của `COUNT(*)` và truy vấn lấy trang ngay khi SQL xuất hiện lần đầu trong Performance Schema. Các trường đếm và thời gian được lưu riêng trong `history_reads.json`.

### Chạy từng bản khi đã có JAR và schema

1. Khởi động MySQL 8 và JDK 21 theo hướng dẫn của repo. Chọn Accelerator None, lưu thông tin cấu hình, cài thư viện trong `requirements.txt` và clone bản phát tải B4 một lần.
2. Clone repo vào thư mục build khác. Checkout SHA A hoặc B4 vào thư mục đó, rồi chạy `bash mvnw -B --no-transfer-progress -DskipTests package`. Khởi động JAR với profile `mysql`, cổng API thử và bộ biến `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `JWT_SECRET`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` theo README. Giữ một JVM, cùng tùy chọn JVM, pool, timeout và phiên bản MySQL cho hai bản. Chạy trong schema thử còn trống và chờ Flyway V1/V2 cùng API sẵn sàng.
3. Trong chính server MySQL thử, bật đo giao dịch một lần với tài khoản quản trị. Dùng cùng cấu hình cho hai phiên bản.

```sql
UPDATE performance_schema.setup_instruments SET ENABLED='YES', TIMED='YES' WHERE NAME='transaction';
UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_transactions_current';
```

4. Gán biến môi trường `INVENTORY_*` theo cấu hình API/DB đang chạy. Đặt `INVENTORY_MYSQL_APP_USER` nếu tài khoản JAR dùng khác tài khoản tạo fixture. Chạy từ bản checkout chứa script B4. Truyền PID JVM đã chạy để lấy RSS trên Linux, hoặc dùng `--container` khi đo Docker.

```bash
python -B performance/phase2/inventory/benchmark.py \
  --version A --sha "$APP_SHA" --environment "Kaggle CPU" \
  --pid "$APP_PID" --sizes 1000 10000 50000 100000 --requests 100 --repeats 3 \
  --output "/kaggle/working/inventory-A"
```

5. Lặp với `--version B4`, đúng SHA bản B4 và một thư mục mới. Dùng JAR mới và cùng cách cấp dữ liệu. Để xen kẽ thứ tự chạy, dùng `--repeats 1` và `--repeat-offset 0`, `1`, `2` lần lượt cho ba lượt của mỗi phiên bản. Dùng thư mục riêng cho từng lượt. Nếu chạy nhiều lượt tuần tự trong cùng một lần gọi, kịch bản tám client chạy một lần và mang số lượt đầu tiên, bằng `repeat_offset + 1`. Đo lại cả cặp nếu một lượt có tải nền hoặc môi trường thay đổi.
6. Sau khi thu thập, so sánh số dòng trên mỗi POST, p50/p95/p99, giao dịch MySQL và số đơn/số phiếu đã đối soát. Lưu thông tin CPU, phiên bản Java, tham số HikariCP, SHA bộ phát tải và lịch chạy kèm đầu ra.

## Đọc báo cáo

| File | Nội dung |
| --- | --- |
| `requests.csv` | Từng POST và GET sau làm nóng. Lọc theo `scenario` và `operation`. GET có số trang, timeout, trạng thái HTTP, lỗi và thời lượng bao gồm giải mã JSON |
| `adjustments.json` | Kết quả từng lượt theo kích cỡ, dòng MySQL gửi/xem xét, tồn kho trước/sau, RSS trước/sau và thời gian giao dịch MySQL |
| `history_reads.json` | Thời gian, kích thước và số dòng của GET cũ, trang đầu và trang sâu. Tách số dòng và thời gian SQL của COUNT và SELECT trang. Thử tải đủ qua các trang bằng `--traverse-limit` |
| `contention.json` | Bốn khách mua và bốn admin cùng thao tác. Trường `repeat` trùng với các hàng tải đồng thời trong `requests.csv` và `contention_repeat` trong `metadata.json`. Có số đơn, phiếu, p95 và chờ khóa InnoDB trong cửa sổ đo |
| `explain.json` | Kế hoạch truy vấn cả lịch sử và tra theo mã phiếu tại MySQL |
| `metadata.json` | SHA ứng dụng, thông số phía client và phiên bản môi trường |
| `summary.csv`, `audit.json` | Tách POST điều chỉnh và GET theo loại. Báo p50/p95/p99 cho mọi mẫu và mẫu thành công. Đối soát giao dịch ghi theo ID đã commit |
| `samples.csv` | Hai ảnh chụp RSS của JVM mỗi lượt khi truyền PID hoặc container |

RSS là hai ảnh chụp của tiến trình JVM. Thời gian từ bộ đếm `events_transactions` là thời gian giao dịch phía MySQL. Chờ khóa InnoDB là tổng theo server thử trong cửa sổ cạnh tranh. Ba chỉ số này đo ba việc khác nhau. Chạy benchmark một mình trên DB thử để các bộ đếm MySQL có thể quy về workload. Mẫu local được mô tả riêng trong báo cáo nghiệm thu.

Với 409, bộ đo lưu mã lỗi và kiểm tra yêu cầu không để lại bản ghi. Khi timeout, lỗi truyền tải hoặc 5xx, bộ đo chờ 30 giây và tiếp tục đối soát theo định danh tổng hợp đã gửi kèm. Nếu chưa xác nhận được commit, lượt đối soát được đánh dấu không hợp lệ. Chỉ tính throughput chính thức khi đủ phản hồi 201 và đối soát khớp.
