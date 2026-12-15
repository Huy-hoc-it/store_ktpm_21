package vn.edu.sales.api;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.DataAccessResourceFailureException;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import vn.edu.sales.application.port.out.TokenProvider;
import vn.edu.sales.application.services.CartService;
import vn.edu.sales.domain.model.Product;
import vn.edu.sales.domain.model.ProductStatus;
import vn.edu.sales.domain.model.User;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.infrastructure.persistence.order.JdbcCartStore;
import vn.edu.sales.infrastructure.persistence.product.JdbcInventoryStore;
import vn.edu.sales.infrastructure.persistence.product.ProductRepositoryAdapter;
import vn.edu.sales.support.MemberAApiTestSupport;

import javax.sql.DataSource;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.doAnswer;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:b3-admission;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE;LOCK_TIMEOUT=15000",
        "ORDER_BULKHEAD_ENABLED=true", "ORDER_WRITE_SLOTS=1"
})
@TestExecutionListeners(inheritListeners = false, mergeMode = TestExecutionListeners.MergeMode.MERGE_WITH_DEFAULTS)
class OrderAdmissionIT extends MemberAApiTestSupport {
    private static final String CHECKOUT = """
            {"recipientName":"Buyer","recipientPhone":"0900000000","shippingAddress":"Test address"}
            """;
    private static final String BOB = "b3-bob@example.test";
    private String aliceToken;
    private String bobToken;
    private long product;
    private long probeProduct;
    @Autowired DataSource dataSource;
    @Autowired CartService carts;
    @Autowired TokenProvider tokens;
    @MockitoSpyBean ProductRepositoryAdapter products;
    @MockitoSpyBean JdbcInventoryStore inventory;
    @MockitoSpyBean JdbcCartStore cartStore;

    @BeforeEach
    void seed() {
        createUser(EMAIL, Role.CUSTOMER);
        createUser(BOB, Role.CUSTOMER);
        aliceToken = token(EMAIL);
        bobToken = token(BOB);
        product = products.save(new Product(null, "B3-HOT", "Hot", "", BigDecimal.valueOf(100),
                10, ProductStatus.ACTIVE, null)).id();
        probeProduct = products.save(new Product(null, "B3-PROBE", "Probe", "", BigDecimal.valueOf(100),
                10, ProductStatus.ACTIVE, null)).id();
        carts.put(EMAIL, product, 1);
        carts.put(BOB, product, 1);
    }

    @Test
    void directOrderHoldsSharedSlotWhileWaitingForProductLock() throws Exception {
        assertSharedSlot(false);
    }

    @Test
    void checkoutHoldsTheSameSlotAndCanCommitWithOnlyOneSlot() throws Exception {
        assertSharedSlot(true);
    }

    @Test
    void validationConflictAndFailureAfterAuditReleaseTheSlotAndRollBack() throws Exception {
        mvc.perform(post("/api/orders").header("Authorization", aliceToken)
                .contentType(MediaType.APPLICATION_JSON).content("{}")).andExpect(status().isBadRequest());
        mvc.perform(order(aliceToken, 20)).andExpect(status().isConflict());
        doAnswer(invocation -> {
            invocation.callRealMethod();
            assertThat(count("inventory_movements")).isOne();
            throw new DataAccessResourceFailureException("test fault after audit insert");
        }).doCallRealMethod().when(inventory).record(eq(product), anyLong(), eq("SALE"),
                anyInt(), anyInt(), anyInt(), anyString(), any(), anyLong());
        mvc.perform(checkout(aliceToken)).andExpect(status().isInternalServerError());
        assertThat(count("orders")).isZero();
        assertThat(count("inventory_movements")).isZero();
        assertThat(stock()).isEqualTo(10);
        assertThat(carts.mine(EMAIL)).hasSize(1);
        mvc.perform(checkout(aliceToken)).andExpect(status().isCreated());
        assertThat(count("orders")).isOne();
        assertThat(count("inventory_movements")).isOne();
        assertThat(stock()).isEqualTo(9);
        assertThat(carts.mine(EMAIL)).isEmpty();
    }

    private void assertSharedSlot(boolean checkoutFirst) throws Exception {
        var entered = new CountDownLatch(1);
        if (checkoutFirst) {
            long userId = users.findByEmail(EMAIL).orElseThrow().id();
            doAnswer(invocation -> {
                entered.countDown();
                return invocation.callRealMethod();
            }).when(cartStore).findByUserForUpdate(userId);
        } else {
            doAnswer(invocation -> {
                entered.countDown();
                return invocation.callRealMethod();
            }).when(products).findAllByIdsForUpdate(List.of(product));
        }
        createUser("b3-admin@example.test", Role.ADMIN);
        try (var lock = dataSource.getConnection(); var update = lock.prepareStatement(
                "SELECT id FROM products WHERE id=? FOR UPDATE"); var threads = Executors.newFixedThreadPool(9)) {
            lock.setAutoCommit(false);
            update.setLong(1, product);
            try (var row = update.executeQuery()) {
                assertThat(row.next()).isTrue();
            }
            Future<MvcResult> first = threads.submit(() -> mvc.perform(checkoutFirst ? checkout(aliceToken)
                    : order(aliceToken, 1)).andReturn());
            try {
                assertThat(entered.await(5, TimeUnit.SECONDS)).isTrue();
                mvc.perform(checkout("")).andExpect(status().isUnauthorized());
                mvc.perform(order(token("b3-admin@example.test"), 1)).andExpect(status().isForbidden());
                var contenders = new ArrayList<Future<MvcResult>>();
                for (int index = 0; index < 8; index++) {
                    contenders.add(threads.submit(() -> mvc.perform(checkoutFirst ? order(bobToken, 1)
                            : checkout(bobToken)).andReturn()));
                }
                for (var contender : contenders) {
                    var response = contender.get(5, TimeUnit.SECONDS);
                    assertError(response, 503, "ORDER_CAPACITY_EXCEEDED",
                            checkoutFirst ? "/api/orders" : "/api/cart/checkout");
                    assertThat(response.getResponse().getHeader("Retry-After")).isEqualTo("1");
                }
                assertThat(carts.mine(BOB)).hasSize(1);
                mvc.perform(get("/api/products/{id}", probeProduct)).andExpect(status().isOk())
                        .andExpect(jsonPath("$.sku").value("B3-PROBE"));
                assertThat(count("orders")).isZero();
            } finally {
                lock.rollback();
            }
            assertThat(first.get(10, TimeUnit.SECONDS).getResponse().getStatus()).isEqualTo(201);
        }
        mvc.perform(checkout(bobToken)).andExpect(status().isCreated());
        assertThat(carts.mine(BOB)).isEmpty();
        assertThat(stock()).isEqualTo(8);
        assertThat(count("orders")).isEqualTo(2);
        assertThat(count("inventory_movements")).isEqualTo(2);
    }

    private String token(String email) {
        User user = users.findByEmail(email).orElseThrow();
        return "Bearer " + tokens.generate(email, user.role());
    }

    private int stock() {
        return jdbc.queryForObject("SELECT stock_quantity FROM products WHERE id=?", Integer.class, product);
    }

    private int count(String table) {
        return jdbc.queryForObject("SELECT COUNT(*) FROM " + table, Integer.class);
    }

    private MockHttpServletRequestBuilder order(String token, int quantity) {
        return post("/api/orders?source=b3").header("Authorization", token).contentType(MediaType.APPLICATION_JSON)
                .content("""
                        {"recipientName":"Buyer","recipientPhone":"0900000000","shippingAddress":"Test address",
                         "items":[{"productId":%d,"quantity":%d}]}
                        """.formatted(product, quantity));
    }

    private MockHttpServletRequestBuilder checkout(String token) {
        return post("/api/cart/checkout").header("Authorization", token).contentType(MediaType.APPLICATION_JSON)
                .content(CHECKOUT);
    }
}
