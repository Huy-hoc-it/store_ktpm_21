# Trình bày với giảng viên · Mẫu báo cáo, biểu đồ và demo

[Đặc tả](../../PHA2_SPEC.md) · [Quy trình đo](05-evaluation.md) · [Báo cáo Kaggle Pha 1](../../performance/REPORT.md)

[Kết quả A, B1–B4 và trạng thái C](07-results.md) · [Biểu đồ B1](../../performance/phase2/order-query/HANDOFF.md) · [Lời trình bày và demo dự phòng](../../performance/phase2/order-query/DEFENSE.md)

Bản này là khung trình bày. Khi chuẩn bị báo cáo chính thức, thay ô **Chưa đo** bằng kết quả có đường dẫn tới lượt chạy. Nếu bản tích hợp chưa chạy, giữ trạng thái đó. Phân biệt ví dụ minh họa, kết quả kiểm tra cục bộ và số liệu thực nghiệm trên Kaggle.

## 1. Dàn ý 10 phút cho 4 thành viên

| Thời lượng | Người | Nội dung trên màn hình | Điều cần giải thích |
| --- | --- | --- | --- |
| 0:00–0:50 | 1 | Sơ đồ Pha 1 và CSV mức 60 user | Tải cũ có 0 lỗi nhưng từng khách mua SKU riêng. Bốn câu hỏi Pha 2 xuất phát từ giới hạn nào? |
| 0:50–1:30 | 1 | A, B1–B4, C cùng cấu hình và cách lặp | Vì sao phải chạy lại A và giữ nguyên dữ liệu khi so sánh? |
| 1:30–3:00 | 1 | CQRS, SQL/trang, p95 theo số đơn | Tại sao phân trang ID trước khi JOIN, giữ thứ tự và phạm vi người dùng ra sao? |
| 3:00–4:40 | 2 | Trục thời gian MySQL, ready, mạch và GET | Khi nào trả lỗi nhanh, lúc nào thử lại và khi nào khách thật sự xem được hàng? |
| 4:40–6:20 | 3 | Hai biểu đồ GET và POST, cấu hình L0/T/B/TB | Khi từ chối một phần đơn, phần còn lại có hoàn tất nhiều hơn không? |
| 6:20–8:00 | 4 | SQL tìm phiếu, số dòng và p95 khi tăng lịch sử | Vì sao SQL trả một dòng tốt hơn tải toàn bộ, có còn phải quét nhiều dòng ở bước đếm không? |
| 8:00–9:15 | 4 | Dữ liệu đối soát ở C, ca mua và nhập đồng thời | Khách mua 2 và admin nhập 5 từ kho 10, DB có đúng 13 và hai phiếu hợp lệ không? |
| 9:15–10:00 | 3 | Bảng quyết định giữ, điều chỉnh hoặc bỏ | Nêu một mục tiêu đạt, một chi phí, một giới hạn. Chỉ phát biểu điều số đo chứng minh |

Mỗi thành viên chuẩn bị một sơ đồ thay đổi, một biểu đồ có trục và đơn vị, một demo ngắn, một câu về đánh đổi. Đặt SHA và liên kết dữ liệu dưới từng hình. Chuẩn bị video hoặc ảnh từ lượt chạy có thật khi không thể phát tải trực tiếp trên lớp.

## 2. Demo có thể chạy độc lập

### Người 1 · Trang đơn hàng

1. Chọn khách có trên 100 đơn, trong đó có đơn nhiều dòng. Gọi cùng GET với `size=10` và `size=100` ở A và B1. Hiển thị số dòng đơn, số câu SQL từ JDBC và JPA, số truy vấn user và thời gian từng lượt.
2. Mở một đơn cũ sau khi đổi giá sản phẩm. Kiểm tra tổng tiền, snapshot và thứ tự các dòng. Đối chiếu một trang rỗng và cùng bộ lọc với khách khác.
3. Nêu số SQL thay đổi bao nhiêu lần và p95 có thay đổi tương ứng không. Kết thúc bằng chi phí duy trì hai cách ánh xạ đọc và ghi.

### Người 2 · MySQL mất kết nối

1. Chuẩn bị riêng DB thử và ứng dụng B2. Hiển thị live, ready, GET chi tiết và trạng thái mạch. Giữ nguyên JVM suốt demo.
2. Dừng riêng MySQL thử nghiệm. Ghi thời điểm ready chuyển 503, số lần gọi DB, khi nào mạch mở. Dùng log đã lược thông tin nhạy cảm để chứng minh 503 do mạch mở đi kèm số lần gọi adapter không tăng.
3. Khởi động DB, hiển thị lần kiểm tra DB thành công, ba lần thử và lần xem hàng thành công. Giải thích vì sao ready có thể xanh trước khi mạch danh mục đóng. Kết thúc bằng một lượt mua đúng nếu demo trên môi trường đầy đủ.

### Người 3 · Nhiều khách mua cùng sản phẩm

1. Chuẩn bị một SKU đủ hàng và một SKU xem song song. Mở hai luồng POST đặt hàng và GET SKU khác. Trình bày A rồi cấu hình đã chọn. Dùng cùng tải đã phát, cùng thời gian và pool.
2. Minh họa 429 bằng burst vượt hạn mức. Minh họa 503 bằng cách giữ một nghiệp vụ ghi đang chạy khi số suất thử bằng 1. Hiển thị Retry-After và đối chiếu giỏ bị từ chối không bị dọn.
3. Dừng phát tải, ghi thời gian GET hoạt động ổn định và chứng minh đơn hoàn tất qua MySQL. Chỉ ra trường hợp độ trễ thấp đi do trả lỗi nhanh nếu quan sát thấy.

### Người 4 · Phiếu điều chỉnh và tính đúng

1. Dùng cùng dữ liệu 10.000 phiếu, nhập thêm 5 trên A và B4. Hiển thị dòng DB trả về, mã phiếu và tồn trước/sau. Làm lại với nhiều lịch sử hơn bằng kết quả đã lưu.
2. Xem ba trang liên tiếp và so ID với thứ tự API cũ. Minh họa thay đổi từ hai thao tác đồng thời hoặc lỗi ghi phiếu được rollback.
3. Đối chiếu `tồn cuối − tồn đầu` với tổng biến động của chính lượt thử. Nêu chi phí của truy vấn đếm và tương thích API cũ.

## 3. Mẫu bảng kết quả

Ghi SHA, cấu hình, n và ba lượt gốc cho từng dòng trong phụ lục. Trung vị chỉ dùng để tóm tắt. Một dấu bỏ trống phải có lý do như chưa đo, không áp dụng, thiếu mẫu hoặc đối soát chưa xác nhận.

| Chỉ số, đơn vị và điều kiện | A chạy lại | B tương ứng | C tích hợp | Chênh lệch và kết luận |
| --- | --- | --- | --- | --- |
| Q · SELECT dữ liệu trên trang 100 đơn | Chưa đo | Chưa đo | Chưa đo | Mục tiêu ≤ 3 |
| Q · p95 GET admin trên 100k đơn, ms | Chưa đo | Chưa đo | Chưa đo | Giảm ≥ 30% |
| R · DB mất đến ready 503, giây | A chưa có ready | Chưa đo | Chưa đo | ≤ 3 giây |
| R · Số lần gọi adapter khi DB mất | Chưa đo | Chưa đo | Chưa đo | Giảm ≥ 70% |
| R · DB sẵn sàng đến GET ổn định, giây | Chưa đo | Chưa đo | Chưa đo | ≤ 15 giây |
| L · GET đúng trong tải, % và số mẫu | Chưa đo | Chưa đo | Chưa đo | ≥ 99% |
| L · Timeout đặt hàng, % | Chưa đo | Chưa đo | Chưa đo | ≤ 1% |
| L · 429, 503 do suất, 503 do DB, số lượt | Chưa đo | Chưa đo | Chưa đo | Phân loại riêng |
| L · Đơn commit/giây và phục hồi GET | Chưa đo | Chưa đo | Chưa đo | Tối đa hóa số đơn khi đạt ngưỡng, phục hồi ≤ 5 giây |
| I · Số dòng đọc lại để tìm phiếu mới | Chưa đo | Chưa đo | Chưa đo | 1 dòng |
| I · p95 POST với 100k biến động, ms | Chưa đo | Chưa đo | Chưa đo | Giảm ≥ 30% |
| X · Sai lệch kho, phiếu thiếu hoặc trùng | Chưa đo | Theo phạm vi | Chưa đo | Tất cả bằng 0 |

### Mẫu nhận xét từng quyết định

> Ở kịch bản … với … mẫu trên cùng CPU, chỉ số … thay đổi từ … sang … qua ba lượt. Dữ liệu đối soát cho thấy … . Chi phí đi kèm là … . Nhóm quyết định … vì … . Kết luận chỉ áp dụng khi … .

### Biểu đồ tối thiểu

- **Q** — Trục ngang là số đơn/trang, trục dọc là số SQL. Đặt cạnh biểu đồ p95 theo số đơn trong DB. Giữ nguyên tỷ lệ trục khi so sánh.
- **R** — Trục ngang là giây. Tô giai đoạn MySQL mất kết nối. Dùng các hàng riêng cho ready, mạch, số lần vào adapter và GET 2xx.
- **L** — Theo số client, biểu diễn đơn đã commit/giây cùng tỷ lệ GET đúng ở hai đồ thị thẳng hàng. Thêm cột chồng 100% cho 201, hết hàng, từ chối, lỗi và timeout. Chú thích tổng số request.
- **I** — Biểu diễn p95 và dòng DB trả về theo kích thước lịch sử. Ghi rõ lúc nào đang so cùng một phiếu và lúc nào so một trang với toàn bộ lịch sử.
- **C** — Bảng đối soát theo SKU, số đơn, SALE, SALE_REVERSAL, điều chỉnh, tồn đầu, tồn cuối, sai lệch và trạng thái xác nhận.

## 4. Các câu hỏi cần trả lời được

| Câu hỏi | Căn cứ trả lời |
| --- | --- |
| Pha 1 không có lỗi, tại sao cải tiến? | 5% tác vụ đặt đơn, SKU riêng, có thời gian nghỉ. Chỉ ra ca mới và số đo A tương ứng |
| CQRS có bắt buộc dùng hai DB trong bài này? | Mô hình đọc riêng giải quyết truy vấn lặp. Dùng chung MySQL giúp nhóm giữ cách commit cũ. Nêu giới hạn khi cần mở rộng độc lập |
| Vì sao phân trang trước khi JOIN? | Một đơn có nhiều dòng. Giới hạn hàng sau JOIN có thể làm mất dòng cuối của một đơn |
| Health và Circuit Breaker khác nhau thế nào? | Công cụ bên ngoài hỏi health, mạch quyết định một lời gọi nghiệp vụ có tiếp tục hay bị chặn |
| Tại sao có cả 429 và 503? | 429 báo vượt tốc độ tiếp nhận. 503 có mã riêng cho hết suất, lỗi phụ thuộc hoặc mạch đang mở |
| Nếu p95 giảm vì từ chối gần hết khách thì sao? | Đọc p95 của nhóm 201, tỷ lệ từ chối, số đơn trong MySQL và khả năng xem hàng bên cạnh nhau |
| Tại sao không thêm Index Table? | Bản ghi cần tìm đã có khóa tra cứu duy nhất. Trình bày kế hoạch truy vấn và chi phí nếu phải đồng bộ thêm bảng |
| Có chắc nhanh hơn trên máy khác? | Chỉ kết luận trên cấu hình Kaggle CPU, dữ liệu, thời lượng, giới hạn và tải đã báo cáo |
| Nếu mục tiêu chưa đạt? | Ghi số đo, điều kiện dừng và giả thuyết. Có thể giữ một tính năng tắt hoặc thu hẹp phạm vi dựa trên kết quả |

## 5. Kiểm tra trước giờ bảo vệ

- [ ] Mỗi thành viên mở được link đến mã nguồn, đúng phiên bản, dữ liệu và test của mình.
- [ ] Bảng đối chứng có cùng định nghĩa chỉ số, không trộn số cục bộ với số Kaggle. Không cộng dồn hai snapshot Locust.
- [ ] Đã rà bí mật, tài khoản, dữ liệu người nhận, URL riêng và log trước khi chia sẻ màn hình.
- [ ] Demo dùng DB cô lập, có bước đưa MySQL về hoạt động và xác nhận hệ thống dùng lại được.
- [ ] Đã ghi điều kiện mà giải pháp chưa phù hợp và phần việc còn chưa kiểm chứng.
