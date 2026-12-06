package vn.edu.sales.api;

import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.services.OrderService;
import vn.edu.sales.domain.model.Order;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.support.MemberAApiTestSupport;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class OrderQueryApiTest extends MemberAApiTestSupport {
    private static final String MINE = "/api/orders/me";
    private static final String ADMIN = "/api/admin/orders";
    @Autowired private OrderService orders;
    @Autowired private ProductRepository products;

    private long product(int index) {
        return products.save(new Product(null, "Q-" + index, "Original " + index, "",
                new BigDecimal("10.25"), 200, ProductStatus.ACTIVE, null)).id();
    }

    private Order place(String email, long productId) {
        return orders.create(email, "Fixture", "0000000000", "Test address",
                List.of(new OrderService.CreateLine(productId, 3)));
    }

    private JsonNode read(String path, String token) throws Exception {
        return payload(mvc.perform(get(path).header("Authorization", "Bearer " + token))
                .andExpect(status().isOk()).andReturn());
    }

    @Test
    void customerScopeCoversBothItemsAndTotalsEvenWhenAnotherUserIdIsSent() throws Exception {
        String alice = registerCustomer();
        String bobEmail = "bob@example.test";
        long bobId = createUser(bobEmail, Role.CUSTOMER);
        String bob = login(bobEmail, ORIGINAL);
        long product = product(1);
        var first = place(EMAIL, product);
        var second = place(bobEmail, product);
        var alicePage = read(MINE + "/search?status=PENDING&code=ord-&userId=" + bobId, alice);
        var bobPage = read(MINE + "?userId=" + first.userId(), bob);

        assertThat(alicePage.path("totalElements").asInt()).isOne();
        assertThat(alicePage.path("items")).hasSize(1);
        assertThat(alicePage.at("/items/0")).isEqualTo(read("/api/orders/" + first.id(), alice));
        assertThat(bobPage.path("totalElements").asInt()).isOne();
        assertThat(bobPage.path("items")).hasSize(1);
        assertThat(bobPage.at("/items/0")).isEqualTo(read("/api/orders/" + second.id(), bob));
        assertThat(bobPage.path("page").asInt()).isZero();
        assertThat(bobPage.path("size").asInt()).isEqualTo(20);
    }

    @Test
    void adminSearchNormalizesPartialCodeAndPreservesPurchaseDataAfterCancellation() throws Exception {
        String owner = registerCustomer();
        createUser("admin@example.test", Role.ADMIN);
        String admin = login("admin@example.test", ORIGINAL);
        long product = product(1);
        var order = place(EMAIL, product);
        var original = read(ADMIN + "/" + order.id(), admin);
        jdbc.update("UPDATE products SET name='Updated',price=99.99 WHERE id=?", product);
        mvc.perform(patch("/api/orders/{id}/cancel", order.id()).header("Authorization", "Bearer " + owner))
                .andExpect(status().isOk());

        String code = order.orderCode().substring(1, 10).toLowerCase(java.util.Locale.ROOT);
        var page = payload(mvc.perform(get(ADMIN + "/search").header("Authorization", "Bearer " + admin)
                        .param("status", "CANCELLED").param("code", "  " + code + "  "))
                .andExpect(status().isOk()).andReturn());
        assertThat(page).isEqualTo(read(ADMIN + "?status=CANCELLED", admin));
        assertThat(page.path("totalElements").asInt()).isOne();
        var cancelled = page.at("/items/0");
        assertThat(cancelled).isEqualTo(read(ADMIN + "/" + order.id(), admin));
        assertThat(cancelled.path("status").asText()).isEqualTo("CANCELLED");
        assertThat(cancelled.path("items")).isEqualTo(original.path("items"));
        assertThat(cancelled.at("/items/0/productName").asText()).isEqualTo("Original 1");
        assertThat(cancelled.at("/items/0/unitPrice").decimalValue()).isEqualByComparingTo("10.25");
        assertThat(cancelled.at("/items/0/lineTotal").decimalValue()).isEqualByComparingTo("30.75");
        assertThat(cancelled.path("totalAmount").decimalValue()).isEqualByComparingTo("30.75");
        var empty = read(MINE + "/search?status=PENDING", owner);
        assertThat(empty.path("items")).isEmpty();
        assertThat(empty.path("totalPages").asInt()).isZero();
    }

    @Test
    void tiedOrdersPageAsTenTenFiveThenEmptyWithoutSplittingOrReorderingLines() throws Exception {
        String owner = registerCustomer();
        var lines = new ArrayList<OrderService.CreateLine>();
        for (int i = 1; i <= 5; i++) {
            lines.addFirst(new OrderService.CreateLine(product(i), i));
        }
        var expected = new ArrayList<Order>();
        for (int i = 0; i < 25; i++) {
            expected.addFirst(orders.create(EMAIL, "Fixture", "0000000000", "Test address",
                    lines.subList(0, 1 + i % 5)));
        }
        jdbc.update("UPDATE orders SET created_at='2026-10-01 10:00:00'");
        int seen = 0;
        for (int index = 0; index < 4; index++) {
            var page = read(MINE + "?size=10&page=" + index, owner);
            assertThat(page.path("page").asInt()).isEqualTo(index);
            assertThat(page.path("size").asInt()).isEqualTo(10);
            assertThat(page.path("totalElements").asInt()).isEqualTo(25);
            assertThat(page.path("totalPages").asInt()).isEqualTo(3);
            assertThat(page.path("items")).hasSize(List.of(10, 10, 5, 0).get(index));
            for (var order : page.path("items")) {
                var saved = expected.get(seen++);
                assertThat(order.path("id").asLong()).isEqualTo(saved.id());
                assertThat(order.path("totalAmount").decimalValue()).isEqualByComparingTo(saved.totalAmount());
                assertThat(order.path("items")).hasSize(saved.items().size());
                for (int i = 0; i < saved.items().size(); i++) {
                    var item = order.path("items").get(i);
                    assertThat(item.path("id").asLong()).isEqualTo(saved.items().get(i).id());
                    assertThat(item.path("quantity").asInt()).isEqualTo(5 - i);
                }
            }
        }
        assertThat(seen).isEqualTo(25);
    }

    @Test
    void badFiltersAndUnauthorizedRequestsKeepTheirHttpErrors() throws Exception {
        String owner = registerCustomer();
        String search = MINE + "/search";
        for (String invalid : List.of("page=-1", "size=0", "size=101", "status=UNKNOWN", "code=" + "x".repeat(33))) {
            var result = mvc.perform(get(search + "?" + invalid).header("Authorization", "Bearer " + owner))
                    .andExpect(status().isBadRequest()).andReturn();
            assertError(result, 400, "INVALID_REQUEST", search);
        }
        assertThat(read(search + "?size=1&code=" + "x".repeat(32), owner).path("items")).isEmpty();
        assertError(mvc.perform(get(MINE).header("Authorization", "Bearer invalid")).andReturn(),
                401, "UNAUTHORIZED", MINE);
        assertError(mvc.perform(get(ADMIN).header("Authorization", "Bearer " + owner)).andReturn(),
                403, "FORBIDDEN", ADMIN);
        jdbc.update("UPDATE users SET status='LOCKED' WHERE email=?", EMAIL);
        assertError(mvc.perform(get(MINE).header("Authorization", "Bearer " + owner)).andReturn(),
                409, "BUSINESS_CONFLICT", MINE);
        jdbc.update("DELETE FROM users WHERE email=?", EMAIL);
        assertError(mvc.perform(get(search).header("Authorization", "Bearer " + owner)).andReturn(),
                404, "RESOURCE_NOT_FOUND", search);
    }
}
