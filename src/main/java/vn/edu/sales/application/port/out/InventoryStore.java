package vn.edu.sales.application.port.out;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

public interface InventoryStore {
    void record(Long productId, Long orderId, String type, int quantityChange, int stockBefore,
                int stockAfter, String referenceCode, String note, Long actorUserId);

    List<Movement> byProduct(Long productId);

    Optional<Movement> findByReference(Long productId, String referenceCode);

    MovementSlice pageByProduct(Long productId, long offset, int size);

    record MovementSlice(List<Movement> items, long totalElements) {}

    record Movement(Long id, Long productId, Long orderId, String type, int quantityChange,
                    int stockBefore, int stockAfter, String referenceCode, String note,
                    Long actorUserId, LocalDateTime createdAt) {
    }
}
