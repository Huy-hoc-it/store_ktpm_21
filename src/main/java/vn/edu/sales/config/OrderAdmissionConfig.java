package vn.edu.sales.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.core.env.Environment;
import vn.edu.sales.api.system.order.OrderAdmissionFilter;
import vn.edu.sales.api.system.order.OrderTokenBucket;

import java.util.concurrent.Semaphore;

final class OrderAdmissionConfig {
    private OrderAdmissionConfig() {}

    static OrderAdmissionFilter create(Environment env, ObjectMapper json) {
        OrderTokenBucket throttle = null;
        if (env.getProperty("ORDER_THROTTLE_ENABLED", Boolean.class, false)) {
            throttle = new OrderTokenBucket(env.getProperty("ORDER_RATE_PER_SECOND", Double.class, 50.0),
                    env.getProperty("ORDER_BURST", Integer.class, 10), System::nanoTime);
        }

        Semaphore writeSlots = null;
        if (env.getProperty("ORDER_BULKHEAD_ENABLED", Boolean.class, false)) {
            int poolSize = env.getProperty("spring.datasource.hikari.maximum-pool-size", Integer.class, 10);
            int slots = env.getProperty("ORDER_WRITE_SLOTS", Integer.class, 6);
            if (slots <= 0 || slots >= poolSize) {
                throw new IllegalArgumentException("ORDER_WRITE_SLOTS must be positive and smaller than the Hikari maximum pool size");
            }
            writeSlots = new Semaphore(slots);
        }
        return new OrderAdmissionFilter(json, throttle, writeSlots);
    }
}
