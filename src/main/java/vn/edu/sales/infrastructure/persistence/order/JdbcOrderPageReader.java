package vn.edu.sales.infrastructure.persistence.order;

import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import vn.edu.sales.application.port.out.OrderPage;
import vn.edu.sales.application.port.out.OrderPageReader;
import vn.edu.sales.domain.model.OrderStatus;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;

@Repository
public class JdbcOrderPageReader implements OrderPageReader {
    // LIMIT applies to order IDs. The outer join can then return every line of each selected order.
    private static final String PAGE = """
            SELECT o.id, o.order_code, o.user_id, o.recipient_name, o.recipient_phone,
                   o.shipping_address, o.status, o.total_amount, o.created_at, o.updated_at,
                   i.id AS item_id, i.product_id, i.product_name, i.unit_price, i.quantity
            FROM orders o
            JOIN (
                SELECT id FROM orders %s
                ORDER BY created_at DESC, id DESC LIMIT :size OFFSET :offset
            ) selected ON selected.id = o.id
            LEFT JOIN order_items i ON i.order_id = o.id
            %s
            ORDER BY o.created_at DESC, o.id DESC, i.id ASC
            """;

    private final NamedParameterJdbcTemplate jdbc;

    public JdbcOrderPageReader(NamedParameterJdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public OrderPage read(Query query) {
        var filters = new ArrayList<String>();
        var parameters = new MapSqlParameterSource();
        if (query.customerUserId() != null) {
            filters.add("user_id = :owner");
            parameters.addValue("owner", query.customerUserId());
        }
        if (query.status() != null) {
            filters.add("status = :status");
            parameters.addValue("status", query.status().name());
        }
        if (!query.code().isEmpty()) {
            filters.add("order_code LIKE :code");
            parameters.addValue("code", "%" + query.code() + "%");
        }
        String where = filters.isEmpty() ? "" : " WHERE " + String.join(" AND ", filters);
        long total = jdbc.queryForObject("SELECT COUNT(*) FROM orders" + where, parameters, Long.class);
        if (query.offset() >= total) {
            return new OrderPage(List.of(), query.page(), query.size(), total);
        }

        parameters.addValue("size", query.size()).addValue("offset", query.offset());
        String scope = query.customerUserId() == null ? "" : "WHERE o.user_id = :owner";
        var entries = jdbc.query(PAGE.formatted(where, scope), parameters, JdbcOrderPageReader::readEntries);
        return new OrderPage(entries, query.page(), query.size(), total);
    }

    private static List<OrderPage.Entry> readEntries(ResultSet rs) throws SQLException {
        List<OrderPage.Entry> orders = new ArrayList<>();
        boolean hasRow = rs.next();
        while (hasRow) {
            long id = rs.getLong("id");
            String code = rs.getString("order_code");
            long userId = rs.getLong("user_id");
            String recipient = rs.getString("recipient_name");
            String phone = rs.getString("recipient_phone");
            String address = rs.getString("shipping_address");
            var status = OrderStatus.valueOf(rs.getString("status"));
            var total = rs.getBigDecimal("total_amount");
            // Match Hibernate's TIMESTAMP conversion when the JDBC and JVM time zones differ.
            var created = rs.getTimestamp("created_at").toLocalDateTime();
            var updated = rs.getTimestamp("updated_at").toLocalDateTime();

            List<OrderPage.Line> lines = new ArrayList<>();
            do {
                Long itemId = rs.getObject("item_id", Long.class);
                if (itemId != null) {
                    lines.add(new OrderPage.Line(itemId, rs.getLong("product_id"), rs.getString("product_name"),
                            rs.getBigDecimal("unit_price"), rs.getInt("quantity")));
                }
                hasRow = rs.next();
            } while (hasRow && rs.getLong("id") == id);
            orders.add(new OrderPage.Entry(id, code, userId, recipient, phone, address, status, total,
                    created, updated, lines));
        }
        return orders;
    }
}
