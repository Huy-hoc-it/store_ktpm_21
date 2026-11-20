# Người 4 · I · Trả đúng phiếu điều chỉnh và đọc lịch sử kho theo trang

[Đặc tả chung](../../PHA2_SPEC.md) · [Cách đo](05-evaluation.md) · [Mẫu bảo vệ](06-defense.md)

**Câu hỏi nghiên cứu.** Khi một sản phẩm có 100.000 biến động kho, chi phí nhập thêm một món có phải tăng theo toàn bộ lịch sử hay không? Thuộc tính chính là hiệu năng và khả năng mở rộng theo dữ liệu. Áp dụng Repository và Data Mapper ở bài Persistence Layer tr. 2–7 cùng chiến thuật giảm chi phí đọc ghi trong bài thuộc tính chất lượng tr. 24.

## I1. Vấn đề và quyết định

Trong [InventoryService.adjust](../../src/main/java/vn/edu/sales/application/services/InventoryService.java#L34), service khóa sản phẩm, tính tồn, cập nhật, ghi lịch sử rồi lấy mọi biến động của sản phẩm để tìm mã vừa tạo. [JdbcInventoryStore.byProduct](../../src/main/java/vn/edu/sales/infrastructure/persistence/product/JdbcInventoryStore.java#L26) truy vấn toàn bộ dòng và ánh xạ sang danh sách trước khi Java lọc. Một lệnh điều chỉnh có thể làm thời gian giữ khóa phụ thuộc vào số giao dịch từ trước.

```mermaid
flowchart LR
    C[Admin điều chỉnh] --> T[Khóa và tính tồn mới] --> S[Cập nhật và ghi phiếu]
    S --> A[Ở A lấy mọi phiếu của sản phẩm] --> J[Java tìm theo mã]
    S --> B[Ở B4 tìm đúng mã trong DB]
    J --> End[Trả phiếu sau commit]
    B --> End
```

[Flyway V1](../../src/main/resources/db/migration/V1__initial_schema.sql) đã khai báo `reference_code UNIQUE` và chỉ mục `(product_id, created_at)`. Tận dụng chúng trước khi đề nghị thay schema. Slide DB tr. 15–17 mô tả Index Table có bảng ánh xạ khóa phụ riêng. Trong bài này nhóm dùng chỉ mục có sẵn của MySQL. Việc tạo thêm một bảng tra cứu sẽ tăng công việc ghi và đồng bộ.

## I2. POST điều chỉnh kho

Giữ nguyên `POST /api/admin/products/{productId}/inventory/adjustments`, quyền ADMIN và hợp đồng của [InventoryController](../../src/main/java/vn/edu/sales/api/system/product/InventoryController.java). Ví dụ body:

```json
{"quantityChange": 5, "note": "Nhập bổ sung"}
```

Với tồn 10 và không có giao dịch khác, HTTP 201 trả đúng Movement vừa ghi, dạng ADJUSTMENT_IN, chênh lệch 5, trước 10, sau 15, có ID, mã tham chiếu, người thao tác và thời điểm từ DB.

1. Bổ sung `findByReference` vào [InventoryStore](../../src/main/java/vn/edu/sales/application/port/out/InventoryStore.java). Giữ chữ ký `record` vì luồng mua, hủy và tạo sản phẩm cũng dùng hàm này. Cập nhật mọi lớp giả, lớp bọc và test triển khai cùng interface để từng nhánh tự biên dịch được.
2. Tách một bộ ánh xạ dòng sang Movement, dùng chung cho đọc theo mã và đọc lịch sử. JDBC truy vấn theo `reference_code = ?` và `product_id = ?`, dùng tham số đã bind. Không đọc tất cả lịch sử để lấy phiếu vừa tạo.
3. Giữ một TransactionRunner cho khóa, kiểm tra số lượng, ghi tồn, ghi phiếu và đọc lại theo mã. Nếu không đọc lại được, mã trùng hoặc phiếu thuộc sản phẩm khác, phát lỗi để rollback cả lần điều chỉnh. Không trả phiếu gần nhất theo thời gian vì nhiều tác vụ có thể cùng thời điểm.
4. Giữ kiểm tra `quantityChange` khác 0, ghi chú tối đa 500 ký tự, tồn mới từ 0 đến 2.147.483.647 và dùng số đủ lớn cho phép cộng trung gian. Không thay đổi nghiệp vụ đặt hàng. Kiểm tra cả trường hợp số âm, chạm ngưỡng và lỗi ghi.
5. Tách đo thời gian HTTP, thời gian transaction và khoảng giữ khóa. Nếu chỉ đo được transaction, ghi rõ đó là giá trị thay thế. Không suy ra thời gian khóa trực tiếp từ p95 HTTP.

## I3. GET lịch sử có phân trang

Giữ `GET /api/admin/products/{productId}/inventory` trả về mảng cũ. Thêm `GET /api/admin/products/{productId}/inventory/page?page=0&size=20` cho ADMIN để client có thể chuyển dần. Trả đối tượng trang như danh sách đơn với các trường sau.

| Trường | Ý nghĩa |
| --- | --- |
| `items` | Danh sách Movement nguyên vẹn, giữ mọi trường và kiểu của API cũ |
| `page`, `size` | Trang từ 0 và số phần tử yêu cầu từ 1 tới 100. Mặc định 0 và 20 |
| `totalElements` | Số biến động của đúng sản phẩm, gồm cả OPENING_BALANCE nếu có |
| `totalPages` | Làm tròn lên từ tổng và size. Không có biến động thì bằng 0 |

- Truy vấn đếm và truy vấn trang trong cùng giao dịch đọc ngắn. Dùng điều kiện sản phẩm cho cả hai. Giữ thứ tự `created_at ASC, id ASC` như API cũ để ghép các trang thành đúng mảng cũ trên dữ liệu đứng yên. Thực hiện LIMIT/OFFSET trong DB, tính offset bằng kiểu đủ lớn.
- Sản phẩm tồn tại nhưng trang rỗng trả 200 với mảng rỗng và tổng đúng. Không có sản phẩm trả 404. Sai phân trang trả 400. Thiếu token trả 401, CUSTOMER trả 403. Không lọc mất lịch sử của sản phẩm đã ngừng bán.
- Cửa sổ đọc nhiều trang có thể thay đổi khi có ghi đồng thời. Nghiệm thu hai trang liên tiếp bằng bộ dữ liệu đứng yên. Báo riêng chi phí của trang sâu và truy vấn đếm. Giữ API cũ đồng nghĩa client cũ vẫn có thể yêu cầu toàn bộ lịch sử.

## I4. Kiểm thử nghiệp vụ

| Ca | Thao tác | Kết quả bắt buộc |
| --- | --- | --- |
| I-01 | Sản phẩm tồn 10, nhập 5 rồi xuất 3 | Tồn 12, hai phiếu đúng thứ tự, actor, chênh lệch và mã. So JSON với dòng DB theo ID |
| I-02 | Đổi 0, thiếu số lượng, ghi chú 501 ký tự, xuất quá kho, cộng tràn | 400 cho đầu vào sai, 409 cho tồn không hợp lệ. Không đổi tồn hay tạo thêm phiếu |
| I-03 | Tạo lỗi có kiểm soát ở bước ghi phiếu hoặc đọc lại trong DB thử | Rollback tồn và số phiếu. Gỡ lỗi rồi điều chỉnh lại thành công |
| I-04 | Kho 10, admin nhập 5 và khách mua 2 cùng lúc | Hai yêu cầu thành công, một phiếu nhập và một SALE, tồn cuối 13. Chuỗi trước/sau nối tiếp theo thứ tự khóa thực tế |
| I-05 | Hai admin cùng nhập 1, kho đầu 10 | Mỗi phản hồi trỏ đúng phiếu của mình, hai mã khác nhau, cuối 12. So với dữ liệu DB |
| I-06 | Sản phẩm có 25 biến động, nhiều phiếu cùng thời điểm, size 10 | Ba trang 10/10/5 và trang kế rỗng. Ghép đúng mảng cũ, không lẫn sản phẩm khác |
| I-07 | Sai quyền, sản phẩm thiếu, size 0/101, page âm, sản phẩm ngừng bán | Mã HTTP và phạm vi dữ liệu đúng mục I3 |
| I-08 | Mua nhiều dòng, hủy, checkout lặp | SALE và SALE_REVERSAL đúng từng sản phẩm. Hồi quy các bên dùng chung InventoryStore |

## I5. Đo và giải thích

- Dựng 1.000, 10.000, 50.000 và 100.000 phiếu trên từng sản phẩm thử riêng. Tạo tồn đầu có phiếu mở kho, sinh các lần +1, −1 xen kẽ, đảm bảo số dòng đúng, mã duy nhất, actor hợp lệ và tồn cuối khớp. Nạp trước khi bắt đầu đồng hồ. Dùng cùng snapshot khi đổi phiên bản.
- Thí nghiệm chính là POST điều chỉnh trên một SKU với 100.000 phiếu và một người ghi. Chạy tuần tự cùng số lần nhập/xuất cho A và B4. Đếm số dòng trả về của riêng truy vấn tìm phiếu, đo p50/p95, thời gian giao dịch và bộ nhớ. Mục tiêu đọc đúng 1 dòng và giảm ít nhất 30% p95 ca chính.
- Thí nghiệm phụ là 8 người cùng điều chỉnh, xen kẽ người mua. Đo số giao dịch đã commit, độ trễ mua và thời gian chờ khóa. Lưu riêng lượt có 409 và đối soát mọi lần ghi.
- Đọc trang đầu và trang sâu. So sánh một trang với lượng dữ liệu tương ứng trong mảng cũ. Báo riêng chi phí tải đủ toàn bộ lịch sử ở hai phiên bản, số byte và số lần gọi HTTP. Không dùng một trang 20 dòng để kết luận thao tác lấy toàn bộ 100.000 dòng nhanh hơn.
- Nộp kế hoạch truy vấn của hai SQL, số dòng DB trả về, số dòng DB xem xét nếu đo được, biểu đồ p95 theo độ dài lịch sử và bảng đối soát. Người 1 kiểm tra phân trang, giao dịch đọc và trường hợp trùng thời điểm.
