# A/C trên Kaggle CPU · PILOT · chỉ chạy thử

Đợt `pilot-20261215T163658Z-43ce08` gồm 12 lượt thuộc I, Q, L, MIX, R. A tại `c500925`, C tại `bef5759`.

Bộ đo SHA-256 `9e5299924741ba3f28f65ecbd0a6179754f6059ab893b6222cbefc45f1331332`.

[Từng lượt](runs.csv) · [Đối chiếu](comparison.csv) · [Phân vị từng API](endpoints.csv)

Với ba vòng, bảng ghi trung vị và khoảng nhỏ nhất–lớn nhất. Dấu — chỉ dữ liệu thiếu hoặc không áp dụng. Cột cuối là C trừ A theo cùng đơn vị. Với tỷ lệ, chênh lệch tính bằng điểm phần trăm. Các lượt qua kiểm tra dữ liệu vẫn có thể có lỗi HTTP hoặc không đạt mục tiêu.

**Một lượt mỗi bản. Không dùng để nghiệm thu hiệu năng.**

Trong MIX, mỗi API có nhóm toàn bộ mẫu và nhóm `success` gồm các phản hồi 2xx hợp lệ. `throughput_rps` đếm mọi yêu cầu. `success_rps` chỉ đếm nhóm thành công.

## I

| Chỉ số | A | C | C − A |
|---|---:|---:|---:|
| 1.000 phiếu · p95 ghi (ms) | 27,809 | 24,873 | -2,936 |
| 1000/rows_per_post | 1002,5 | 1 | -1001,5 |
| 1000/get_valid | 1 | 1 | 0 |
| 1000/legacy_ms | 49,698 | 42,815 | -6,883 |
| 1000/first_ms | — | 23,655 | — |
| 1000/deep_ms | — | 11,524 | — |
| 1000/page_traversal_ms | — | 162,197 | — |

![So sánh I](I.svg)

## Q-admin

| Chỉ số | A | C | C − A |
|---|---:|---:|---:|
| n | 80 | 713 | 633 |
| Đọc đơn thành công · p95 (ms) | 391,84 | 51,537 | -340,303 |
| Yêu cầu thành công mỗi giây | 16 | 142,6 | 126,6 |
| error_count | 0 | 0 | 0 |
| timeouts | 0 | 0 | 0 |
| SELECT cho trang 100 đơn | 102 | 2 | -100 |

![So sánh Q-admin](Q-admin.svg)

## Q-alice

| Chỉ số | A | C | C − A |
|---|---:|---:|---:|
| n | 83 | 655 | 572 |
| Đọc đơn thành công · p95 (ms) | 384,887 | 56,412 | -328,475 |
| Yêu cầu thành công mỗi giây | 16,6 | 131 | 114,4 |
| error_count | 0 | 0 | 0 |
| timeouts | 0 | 0 | 0 |
| SELECT cho trang 100 đơn | 102 | 2 | -100 |

![So sánh Q-alice](Q-alice.svg)

## L-4x1

| Chỉ số | A | C | C − A |
|---|---:|---:|---:|
| Đơn đã ghi mỗi giây | 42,533 | 42,856 | 0,324 |
| GET hợp lệ (%) | 100 | 100 | 0 |
| POST hết thời gian (%) | 0 | 0 | 0 |
| POST bị từ chối do giới hạn (%) | 0 | 0 | 0 |
| recovery_s | 0,527 | 0,52 | -0,007 |
| missed | 0 | 0 | 0 |
| rate_429 | 0 | 0 | 0 |
| capacity_503 | 0 | 0 | 0 |
| peak_hikari_wait | 0 | 0 | 0 |
| peak_lock_wait | 6 | 6 | 0 |
| probe_p95_ms | 13,172 | 18,789 | 5,617 |
| write_p95_ms | 118,549 | 120,969 | 2,42 |
| peak_slots | — | 4 | — |

![So sánh L-4x1](L-4x1.svg)

## MIX

| Chỉ số | A | C | C − A |
|---|---:|---:|---:|
| throughput_rps | 2,5 | 2,667 | 0,167 |
| Yêu cầu thành công mỗi giây | 2,5 | 2,667 | 0,167 |
| Tỷ lệ lỗi (%) | 0 | 0 | 0 |
| GET /api/orders/me/n | 4 | 4 | 0 |
| GET /api/orders/me/p50_ms | 15,798 | 14,658 | -1,14 |
| GET /api/orders/me/p95_ms | 33,852 | 17,894 | -15,958 |
| GET /api/orders/me/p99_ms | 33,852 | 17,894 | -15,958 |
| GET /api/orders/me/success/n | 4 | 4 | 0 |
| GET /api/orders/me/success/p50_ms | 15,798 | 14,658 | -1,14 |
| GET /api/orders/me/success/p95_ms | 33,852 | 17,894 | -15,958 |
| GET /api/orders/me/success/p99_ms | 33,852 | 17,894 | -15,958 |
| GET /api/products/n | 18 | 20 | 2 |
| GET /api/products/p50_ms | 11,211 | 11,128 | -0,083 |
| GET /api/products/p95_ms | 19,951 | 19,242 | -0,708 |
| GET /api/products/p99_ms | 19,951 | 21,557 | 1,606 |
| GET /api/products/success/n | 18 | 20 | 2 |
| GET /api/products/success/p50_ms | 11,211 | 11,128 | -0,083 |
| GET /api/products/success/p95_ms | 19,951 | 19,242 | -0,708 |
| GET /api/products/success/p99_ms | 19,951 | 21,557 | 1,606 |
| GET /api/products/{id}/n | 4 | 3 | -1 |
| GET /api/products/{id}/p50_ms | 9,897 | 11,104 | 1,207 |
| GET /api/products/{id}/p95_ms | 28,023 | 12,815 | -15,208 |
| GET /api/products/{id}/p99_ms | 28,023 | 12,815 | -15,208 |
| GET /api/products/{id}/success/n | 4 | 3 | -1 |
| GET /api/products/{id}/success/p50_ms | 9,897 | 11,104 | 1,207 |
| GET /api/products/{id}/success/p95_ms | 28,023 | 12,815 | -15,208 |
| GET /api/products/{id}/success/p99_ms | 28,023 | 12,815 | -15,208 |
| POST /api/auth/login/n | 3 | 4 | 1 |
| POST /api/auth/login/p50_ms | 104,666 | 101,791 | -2,875 |
| POST /api/auth/login/p95_ms | 117,215 | 115,31 | -1,905 |
| POST /api/auth/login/p99_ms | 117,215 | 115,31 | -1,905 |
| POST /api/auth/login/success/n | 3 | 4 | 1 |
| POST /api/auth/login/success/p50_ms | 104,666 | 101,791 | -2,875 |
| POST /api/auth/login/success/p95_ms | 117,215 | 115,31 | -1,905 |
| POST /api/auth/login/success/p99_ms | 117,215 | 115,31 | -1,905 |
| POST /api/orders/n | 1 | 1 | 0 |
| POST /api/orders/p50_ms | 44,57 | 145,173 | 100,603 |
| POST /api/orders/p95_ms | 44,57 | 145,173 | 100,603 |
| POST /api/orders/p99_ms | 44,57 | 145,173 | 100,603 |
| POST /api/orders/success/n | 1 | 1 | 0 |
| POST /api/orders/success/p50_ms | 44,57 | 145,173 | 100,603 |
| POST /api/orders/success/p95_ms | 44,57 | 145,173 | 100,603 |
| POST /api/orders/success/p99_ms | 44,57 | 145,173 | 100,603 |

![So sánh MIX](MIX.svg)

## R

| Chỉ số | A | C | C − A |
|---|---:|---:|---:|
| Phục hồi ổn định (giây) | 1,862 | 2,891 | 1,029 |
| adapter_total | 300 | 200 | -100 |
| Lượt gọi adapter khi DB mất kết nối | 83 | 9 | -74 |
| detect_s | — | 1,609 | — |

![So sánh R](R.svg)
