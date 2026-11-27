package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.OrderStatus;

import java.util.Locale;

public interface OrderPageReader {
    OrderPage read(Query query);

    /** A null customerUserId requests the admin view. */
    record Query(Long customerUserId, OrderStatus status, String code, int page, int size) {
        public Query {
            if (page < 0 || size < 1 || size > 100) {
                throw new IllegalArgumentException("page phải >= 0 và size trong khoảng 1-100");
            }
            code = code == null ? "" : code.trim().toUpperCase(Locale.ROOT);
            if (code.length() > 32) {
                throw new IllegalArgumentException("Mã đơn hàng quá dài");
            }
        }

        public long offset() {
            return (long) page * size;
        }
    }
}
