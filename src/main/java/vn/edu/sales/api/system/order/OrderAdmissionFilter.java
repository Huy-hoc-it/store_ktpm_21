package vn.edu.sales.api.system.order;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.DispatcherType;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.web.servlet.util.matcher.PathPatternRequestMatcher;
import org.springframework.security.web.util.matcher.OrRequestMatcher;
import org.springframework.security.web.util.matcher.RequestMatcher;
import org.springframework.web.filter.OncePerRequestFilter;
import vn.edu.sales.api.system.common.ApiError;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Semaphore;

public final class OrderAdmissionFilter extends OncePerRequestFilter {
    private static final RequestMatcher ORDER_WRITES = new OrRequestMatcher(
            PathPatternRequestMatcher.withDefaults().matcher(HttpMethod.POST, "/api/orders"),
            PathPatternRequestMatcher.withDefaults().matcher(HttpMethod.POST, "/api/cart/checkout"));

    private final ObjectMapper json;
    private final OrderTokenBucket throttle;
    private final Semaphore writeSlots;

    public OrderAdmissionFilter(ObjectMapper json, OrderTokenBucket throttle, Semaphore writeSlots) {
        this.json = json;
        this.throttle = throttle;
        this.writeSlots = writeSlots;
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return (throttle == null && writeSlots == null)
                || request.getDispatcherType() != DispatcherType.REQUEST || !ORDER_WRITES.matches(request);
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        if (throttle != null) {
            long retryAfter = throttle.tryConsume();
            if (retryAfter > 0) {
                deny(request, response, HttpStatus.TOO_MANY_REQUESTS, "ORDER_RATE_EXCEEDED",
                        "Quá giới hạn tốc độ đặt hàng. Vui lòng thử lại sau.", retryAfter);
                return;
            }
        }
        if (writeSlots == null) {
            chain.doFilter(request, response);
            return;
        }
        if (!writeSlots.tryAcquire()) {
            deny(request, response, HttpStatus.SERVICE_UNAVAILABLE, "ORDER_CAPACITY_EXCEEDED",
                    "Hệ thống đang xử lý nhiều đơn. Vui lòng thử lại sau.", 1);
            return;
        }
        try {
            chain.doFilter(request, response);
        } finally {
            writeSlots.release();
        }
    }

    private void deny(HttpServletRequest request, HttpServletResponse response, HttpStatus status,
                      String code, String message, long retryAfter) throws IOException {
        response.setStatus(status.value());
        response.setHeader(HttpHeaders.RETRY_AFTER, Long.toString(retryAfter));
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        json.writeValue(response.getWriter(), ApiError.of(status.value(), code, message, request.getRequestURI()));
    }
}
