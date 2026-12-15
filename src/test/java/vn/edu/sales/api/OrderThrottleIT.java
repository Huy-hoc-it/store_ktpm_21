package vn.edu.sales.api;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import vn.edu.sales.application.port.out.TokenProvider;
import vn.edu.sales.domain.model.Role;
import vn.edu.sales.support.MemberAApiTestSupport;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:b3-throttle;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE",
        "ORDER_THROTTLE_ENABLED=true", "ORDER_RATE_PER_SECOND=0.01", "ORDER_BURST=1"
})
class OrderThrottleIT extends MemberAApiTestSupport {
    @Autowired TokenProvider tokens;

    @Test
    void countsOnlyAuthorizedRequestsAndSharesRateAcrossBothWrites() throws Exception {
        String admin = "b3-rate-admin@example.test";
        createUser(admin, Role.ADMIN);
        createUser(EMAIL, Role.CUSTOMER);
        mvc.perform(post("/api/orders")).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/cart/checkout").header("Authorization", "Bearer " + tokens.generate(admin, Role.ADMIN)))
                .andExpect(status().isForbidden());
        String customer = "Bearer " + tokens.generate(EMAIL, Role.CUSTOMER);
        mvc.perform(post("/api/orders?source=b3").header("Authorization", customer)
                .contentType(MediaType.APPLICATION_JSON).content("{}")).andExpect(status().isBadRequest());
        var rejected = mvc.perform(post("/api/cart/checkout?source=b3").header("Authorization", customer)).andReturn();
        assertError(rejected, 429, "ORDER_RATE_EXCEEDED", "/api/cart/checkout");
        assertThat(Long.parseLong(rejected.getResponse().getHeader("Retry-After"))).isBetween(1L, 100L);
        mvc.perform(get("/api/health")).andExpect(status().isOk());
        mvc.perform(get("/api/orders/me").header("Authorization", customer)).andExpect(status().isOk());
    }
}
