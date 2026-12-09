package vn.edu.sales.api;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.context.TestExecutionListeners;
import org.springframework.test.context.support.DependencyInjectionTestExecutionListener;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;
import vn.edu.sales.application.port.out.ProductRepository;
import vn.edu.sales.application.port.out.TokenProvider;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.application.service.CatalogUnavailableException;
import vn.edu.sales.domain.model.*;
import vn.edu.sales.infrastructure.reliability.CatalogCircuit;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {
        "spring.datasource.url=jdbc:h2:mem:catalog-r;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "app.seed.enabled=false", "CATALOG_OPEN_SECONDS=60"
})
@AutoConfigureMockMvc
@TestExecutionListeners(DependencyInjectionTestExecutionListener.class)
class CatalogReliabilityTest {
    @Autowired MockMvc mvc;
    @Autowired CatalogCircuit circuit;
    @Autowired TokenProvider tokens;
    @Autowired ProductRepository products;
    @Autowired UserRepository users;
    @Autowired JdbcTemplate jdbc;

    @Test
    void openingTheCatalogCircuitStillAllowsReadinessChecksAndOrders() throws Exception {
        Product product = products.save(new Product(null, "R-01", "Sample", "", BigDecimal.TEN,
                10, ProductStatus.ACTIVE, null));
        String detailPath = "/api/products/" + product.id();
        checkPublicReads(detailPath);
        checkInvalidRequests();
        openCircuit();

        long callsBefore = circuit.snapshot().calls();
        checkRejectedReads(detailPath);
        mvc.perform(get("/api/health/ready")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("UP"));
        createOrderAndCheckStock(product.id());
        assertThat(circuit.snapshot().rejected()).isEqualTo(50);
        assertThat(circuit.snapshot().calls()).isEqualTo(callsBefore);
        assertThat(circuit.snapshot().state()).isEqualTo(CatalogCircuit.State.OPEN);
    }

    private void checkPublicReads(String detailPath) throws Exception {
        mvc.perform(get("/api/health")).andExpect(status().isOk());
        mvc.perform(get("/api/health/ready")).andExpect(status().isOk());
        mvc.perform(get("/api/products")).andExpect(status().isOk()).andExpect(jsonPath("$.items[0].sku").value("R-01"));
        mvc.perform(get(detailPath)).andExpect(status().isOk()).andExpect(jsonPath("$.stockQuantity").value(10));
        mvc.perform(get("/api/products/search?q=")).andExpect(status().isOk());
        assertThat(circuit.snapshot().state()).isEqualTo(CatalogCircuit.State.CLOSED);
        assertThat(circuit.snapshot().samples()).isEqualTo(3);
    }

    private void checkInvalidRequests() throws Exception {
        Product inactive = products.save(new Product(null, "R-02", "Hidden", "", BigDecimal.TEN,
                10, ProductStatus.INACTIVE, null));
        mvc.perform(get("/api/products/{id}", inactive.id())).andExpect(status().isNotFound());
        for (int i = 0; i < 12; i++) {
            mvc.perform(get("/api/products/9999999")).andExpect(status().isNotFound());
            mvc.perform(get("/api/products?size=0")).andExpect(status().isBadRequest());
        }
        mvc.perform(post("/api/products")).andExpect(status().isUnauthorized());
        assertThat(circuit.snapshot().samples()).isEqualTo(3);
        assertThat(circuit.snapshot().failures()).isZero();
    }

    private void openCircuit() {
        for (int i = 0; i < 7; i++) {
            assertThatThrownBy(() -> circuit.read(() -> {
                throw new QueryTimeoutException("sensitive details");
            })).isInstanceOf(CatalogUnavailableException.class);
        }
        assertThat(circuit.snapshot().state()).isEqualTo(CatalogCircuit.State.OPEN);
    }

    private void checkRejectedReads(String detailPath) throws Exception {
        List<String> routes = List.of(detailPath, "/api/products", "/api/products/search");
        for (int i = 0; i < 50; i++) {
            String path = routes.get(i % routes.size());
            MockHttpServletResponse response = mvc.perform(get(path)).andExpect(status().isServiceUnavailable())
                    .andExpect(jsonPath("$.code").value("CATALOG_CIRCUIT_OPEN"))
                    .andExpect(jsonPath("$.status").value(503)).andExpect(jsonPath("$.path").value(path))
                    .andExpect(jsonPath("$.timestamp").exists()).andReturn().getResponse();
            assertThat(Integer.parseInt(response.getHeader("Retry-After"))).isPositive();
            assertThat(response.getContentAsString()).doesNotContain("sensitive");
        }
        mvc.perform(get("/api/products?size=101")).andExpect(status().isBadRequest());
    }

    private void createOrderAndCheckStock(Long productId) throws Exception {
        String customer = bearer("r-customer@example.test", Role.CUSTOMER);
        String admin = bearer("r-admin@example.test", Role.ADMIN);
        mvc.perform(post("/api/orders").header("Authorization", customer).contentType(MediaType.APPLICATION_JSON)
                .content("""
                        {"recipientName":"Test","recipientPhone":"0","shippingAddress":"Test",
                         "items":[{"productId":%d,"quantity":1}]}
                        """.formatted(productId))).andExpect(status().isCreated());
        mvc.perform(get("/api/admin/products/{id}/inventory", productId).header("Authorization", admin))
                .andExpect(status().isOk()).andExpect(jsonPath("$[0].quantityChange").value(-1));
        Integer stock = jdbc.queryForObject("select stock_quantity from products where id=?", Integer.class, productId);
        assertThat(stock).isEqualTo(9);
    }

    private String bearer(String email, Role role) {
        users.save(new User(null, email, "hash", "Test", role, UserStatus.ACTIVE, null));
        return "Bearer " + tokens.generate(email, role);
    }

    @Test
    void openApiDescribesThePublic503Responses() throws Exception {
        ResultActions docs = mvc.perform(get("/v3/api-docs")).andExpect(status().isOk());
        for (String path : List.of("/api/health/ready", "/api/products", "/api/products/search", "/api/products/{id}")) {
            String get = "$.paths['" + path + "'].get";
            docs.andExpect(jsonPath(get + ".responses['200'].content").exists())
                    .andExpect(jsonPath(get + ".responses['503'].content").exists())
                    .andExpect(jsonPath(get + ".security").isEmpty());
            if (path.startsWith("/api/products")) {
                docs.andExpect(jsonPath(get + ".responses['503'].headers['Retry-After']").exists());
            }
        }
    }
}
