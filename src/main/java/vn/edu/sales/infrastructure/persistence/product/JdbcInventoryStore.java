package vn.edu.sales.infrastructure.persistence.product;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;
import vn.edu.sales.application.port.out.InventoryStore;

import java.util.List;
import java.util.Optional;

@Repository
public class JdbcInventoryStore implements InventoryStore {
    private static final String SELECT_MOVEMENTS =
            "SELECT id,product_id,order_id,movement_type,quantity_change,stock_before,stock_after," +
            "reference_code,note,created_by_user_id,created_at FROM inventory_movements";
    private static final RowMapper<Movement> MOVEMENT_MAPPER = (rs, row) -> new Movement(
            rs.getLong("id"), rs.getLong("product_id"), rs.getObject("order_id", Long.class),
            rs.getString("movement_type"), rs.getInt("quantity_change"), rs.getInt("stock_before"),
            rs.getInt("stock_after"), rs.getString("reference_code"), rs.getString("note"),
            rs.getObject("created_by_user_id", Long.class), rs.getTimestamp("created_at").toLocalDateTime());

    private final JdbcTemplate jdbc;

    public JdbcInventoryStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    public void record(Long productId, Long orderId, String type, int quantityChange, int stockBefore,
                       int stockAfter, String referenceCode, String note, Long actorUserId) {
        jdbc.update("INSERT INTO inventory_movements(product_id,order_id,movement_type,quantity_change," +
                        "stock_before,stock_after,reference_code,note,created_by_user_id) VALUES(?,?,?,?,?,?,?,?,?)",
                productId, orderId, type, quantityChange, stockBefore, stockAfter, referenceCode, note, actorUserId);
    }

    @Override
    public List<Movement> byProduct(Long productId) {
        return jdbc.query(SELECT_MOVEMENTS + " WHERE product_id=? ORDER BY created_at,id",
                MOVEMENT_MAPPER, productId);
    }

    @Override
    public Optional<Movement> findByReference(Long productId, String referenceCode) {
        return jdbc.query(SELECT_MOVEMENTS + " WHERE reference_code=? AND product_id=?",
                MOVEMENT_MAPPER, referenceCode, productId).stream().findFirst();
    }

    @Override
    public MovementSlice pageByProduct(Long productId, long offset, int size) {
        long total = jdbc.queryForObject(
                "SELECT COUNT(*) FROM inventory_movements WHERE product_id=?", Long.class, productId);
        if (offset >= total) return new MovementSlice(List.of(), total);
        var items = jdbc.query(SELECT_MOVEMENTS + " WHERE product_id=? ORDER BY created_at,id LIMIT ? OFFSET ?",
                MOVEMENT_MAPPER, productId, size, offset);
        return new MovementSlice(items, total);
    }
}
