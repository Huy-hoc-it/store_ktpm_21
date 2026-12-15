package vn.edu.sales.application.port.out;

import vn.edu.sales.domain.model.OrderStatus;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;

public record OrderPage(List<Entry> items, int page, int size, long totalElements) {
    public OrderPage {
        items = List.copyOf(items);
    }

    public int totalPages() {
        return Math.toIntExact(Math.ceilDiv(totalElements, size));
    }

    public record Entry(Long id, String orderCode, Long userId, String recipientName,
                        String recipientPhone, String shippingAddress, OrderStatus status,
                        BigDecimal totalAmount, LocalDateTime createdAt, LocalDateTime updatedAt,
                        List<Line> items) {
        public Entry {
            items = List.copyOf(items);
        }
    }

    public record Line(Long id, Long productId, String productName, BigDecimal unitPrice, int quantity) {
        public BigDecimal lineTotal() {
            return unitPrice.multiply(BigDecimal.valueOf(quantity));
        }
    }
}
