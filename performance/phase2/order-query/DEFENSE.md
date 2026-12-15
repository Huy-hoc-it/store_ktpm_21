# Ba phút mở đầu · Người 1

Mở trước [hình luồng đọc](results/read-path.svg), [CSV Pha 1](../../results/20261021T023505Z/high_stats.csv), [số SELECT](results/selects.svg), [p95](results/p95.svg) và [ảnh demo](results/demo.svg). Có thể mở trực tiếp các SVG trong trình duyệt khi mất mạng. Chuyển hình ở các mốc dưới đây.

## 0:00–0:50 · Giới hạn của Pha 1

**Chiếu dòng Aggregated cuối CSV và nửa trên sơ đồ.**

> Ở Pha 1, nhóm chạy 60 người dùng trong 5 phút. Dòng tổng ghi nhận 8.765 yêu cầu, không có lỗi. Nhưng chỉ khoảng 5% tác vụ là đặt hàng và mỗi khách mua một mã riêng. Kết quả ấy chưa cho biết chuyện gì xảy ra khi nhiều người cùng giành những món cuối, khi MySQL tạm mất kết nối, hoặc khi lịch sử kho và đơn hàng tăng lên.
>
> Nhìn vào trang đơn hàng, mỗi lần lấy thêm một đơn, hệ thống lại truy vấn MySQL thêm một lần. Nếu quản trị viên mở 100 đơn, riêng phần đọc dữ liệu đơn đã cần 102 câu SELECT. Nhóm chọn bốn thay đổi để kiểm tra từng giới hạn này.

## 0:50–1:30 · Đo thế nào để so sánh được?

**Chiếu bảng [A, B1–B4 và C](../../../docs/phase2/07-results.md).**

> A là mã Pha 1 được chạy lại trong từng thí nghiệm. B1 đến B4 thay đổi từng phần riêng. C dành cho bản nhóm ghép chính thức. Dòng nào mới thử trên máy cá nhân thì nhóm ghi rõ môi trường.
>
> Với trang đơn, chúng em dùng cùng máy Kaggle, cùng bộ phát tải, nạp lại cùng dữ liệu và đảo thứ tự hai bản. Mỗi lượt làm nóng 30 giây rồi đo một phút với 20 khách đồng thời. Nhóm kiểm tra JSON, đếm cả lỗi và lấy trung vị của ba p95 thành công. Các lượt dao động vẫn được giữ lại.

## 1:30–3:00 · Đọc đơn theo CQRS

**1:30–2:00 · Chiếu cả [sơ đồ](results/read-path.svg).**

> B1 tách việc đọc danh sách sang OrderQueryService và giữ luồng ghi trong OrderService. Cả hai dùng chung MySQL. Câu đầu đếm số đơn đúng phạm vi người dùng. Câu thứ hai chọn ID theo thời gian và ID giảm dần, rồi mới ghép dòng hàng. Nếu giới hạn 100 dòng sau khi ghép, một đơn có năm món có thể bị cắt giữa chừng. Hai câu lệnh dùng chung một ảnh chụp dữ liệu.

**2:00–2:30 · Mở [ảnh demo](results/demo.svg) và [biểu đồ SELECT](results/selects.svg).**

> Khách Alice có 125 đơn. Trang 10 đơn và trang 100 đơn đều chỉ cần hai SELECT dữ liệu đơn. Trang 100 trả đủ 300 dòng. Trang vượt phạm vi chỉ cần đếm. Dùng cùng bộ lọc, Alice có bảy đơn, Bob có sáu và không trùng ID. Ở đơn 125, dù danh mục đã đổi giá thành 199, năm món Q5 vẫn tính theo đơn giá lúc mua là 105,25.

**2:30–3:00 · Chuyển sang [biểu đồ p95](results/p95.svg).**

> Trên 100.000 đơn, p95 trang admin giảm từ 2.135 xuống 972 mili giây, tức khoảng 54%. Trang khách 100 đơn lại có hai lượt chậm. Thống kê MySQL cũ có thể khiến truy vấn quét cả bảng, nên nhóm giữ riêng kết quả kiểm chứng. Đổi lại, nhóm phải duy trì cả cách ánh xạ đọc và ghi mỗi khi đổi dữ liệu đơn. Tiếp theo, bạn phụ trách danh mục sẽ minh họa khi MySQL ngừng phản hồi.

## Demo dự phòng

![Bằng chứng đọc trang, tách người dùng và giữ giá mua](results/demo.svg)

Ảnh dựng từ [lượt A](results/demo-A.json) và [lượt B1](results/demo-B1.json) trên Docker MySQL 8.4.13. SHA lần lượt là `c5009257` và `e406dd90`. Thời gian trong hình là từng lần gọi HTTP có bật log SQL, không dùng làm p95.

- Khi có máy thử, chạy trước [quy trình cục bộ](README.md#chạy-lại-kiểm-thử-cục-bộ). Chỉ trình chiếu `demo.json` và `sql.csv`. Mỗi lần chạy tạo schema mới và tự dừng container riêng.
- Nếu bị hỏi vì sao 2 SELECT lại có 9 lệnh, chỉ vào hàng B1 cỡ 100. Cộng thêm 1 SELECT tra tài khoản và 6 lệnh điều khiển phiên, giao dịch. JWT được xác thực trong ứng dụng.
- Nếu bị hỏi vì sao không dùng hai DB, hai mô hình cùng dùng một MySQL để lệnh đọc mới thấy dữ liệu đã commit mà không cần một cơ chế đồng bộ riêng. Hạn chế là đọc và ghi vẫn cạnh tranh tài nguyên.
- Không lấy số liệu 60 người dùng cũ làm mẫu A của thí nghiệm Q. [Pha 1](../../REPORT.md) đo tải hỗn hợp tại `941ec24a`, còn A chạy lại là `c5009257`.
