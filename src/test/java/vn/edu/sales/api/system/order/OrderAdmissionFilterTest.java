package vn.edu.sales.api.system.order;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.DispatcherType;
import jakarta.servlet.ServletException;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

import java.util.concurrent.Semaphore;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class OrderAdmissionFilterTest {
    private final ObjectMapper json = new ObjectMapper().findAndRegisterModules();

    @Test
    void refillsOneTokenAfterHalfASecondAndCapsTheBurst() throws Exception {
        var now = new AtomicLong();
        var filter = new OrderAdmissionFilter(json, new OrderTokenBucket(2, 2, now::get), null);
        assertThat(send(filter, "POST", "/api/orders").getStatus()).isEqualTo(201);
        assertThat(send(filter, "POST", "/api/cart/checkout").getStatus()).isEqualTo(201);
        var rejected = send(filter, "POST", "/api/orders");
        assertThat(rejected.getStatus()).isEqualTo(429);
        assertThat(rejected.getHeader("Retry-After")).isEqualTo("1");
        var error = json.readTree(rejected.getContentAsString());
        assertThat(error.get("code").asText()).isEqualTo("ORDER_RATE_EXCEEDED");
        assertThat(error.get("fields").isNull()).isTrue();
        assertThat(error.get("path").asText()).isEqualTo("/api/orders");
        now.addAndGet(500_000_000);
        assertThat(send(filter, "POST", "/api/cart/checkout").getStatus()).isEqualTo(201);
        now.addAndGet(10_000_000_000L);
        assertThat(send(filter, "POST", "/api/orders").getStatus()).isEqualTo(201);
        assertThat(send(filter, "POST", "/api/orders").getStatus()).isEqualTo(201);
        assertThat(send(filter, "POST", "/api/orders").getStatus()).isEqualTo(429);
    }

    @Test
    void deniedCapacityStillConsumesRateAndNeverReleasesAnUnacquiredPermit() throws Exception {
        var now = new AtomicLong();
        var slots = new Semaphore(0);
        var filter = new OrderAdmissionFilter(json, new OrderTokenBucket(0.4, 1, now::get), slots);
        assertThat(send(filter, "POST", "/api/orders").getStatus()).isEqualTo(503);
        assertThat(slots.availablePermits()).isZero();
        slots.release();
        var rejected = send(filter, "POST", "/api/cart/checkout");
        assertThat(rejected.getStatus()).isEqualTo(429);
        assertThat(rejected.getHeader("Retry-After")).isEqualTo("3");
        assertThat(slots.availablePermits()).isOne();
    }

    @Test
    void bypassesUnrelatedMethodsPathsAndDispatchesAndReturnsPermitAfterException() throws Exception {
        var slots = new Semaphore(1);
        var filter = new OrderAdmissionFilter(json, null, slots);
        assertThatThrownBy(() -> filter.doFilter(new MockHttpServletRequest("POST", "/api/orders"),
                new MockHttpServletResponse(), (request, response) -> {
                    assertThat(slots.availablePermits()).isZero();
                    throw new ServletException("write failed");
                })).isInstanceOf(ServletException.class);
        assertThat(slots.availablePermits()).isOne();
        slots.acquire();
        assertThat(send(filter, "GET", "/api/orders").getStatus()).isEqualTo(201);
        assertThat(send(filter, "POST", "/api/orders/other").getStatus()).isEqualTo(201);
        assertThat(send(filter, "OPTIONS", "/api/cart/checkout").getStatus()).isEqualTo(201);
        var request = new MockHttpServletRequest("POST", "/api/orders");
        request.setDispatcherType(DispatcherType.ERROR);
        var response = new MockHttpServletResponse();
        filter.doFilter(request, response, (req, res) -> response.setStatus(201));
        assertThat(response.getStatus()).isEqualTo(201);
    }

    private MockHttpServletResponse send(OrderAdmissionFilter filter, String method, String path) throws Exception {
        var request = new MockHttpServletRequest(method, path);
        request.setQueryString("source=test");
        var response = new MockHttpServletResponse();
        filter.doFilter(request, response, (req, res) -> response.setStatus(201));
        return response;
    }
}
