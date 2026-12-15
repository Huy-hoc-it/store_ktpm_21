package vn.edu.sales.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class OrderAdmissionConfigTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test
    void ignoresUnusedSettingsButRejectsInvalidEnabledSettings() {
        var env = new MockEnvironment().withProperty("ORDER_RATE_PER_SECOND", "NaN")
                .withProperty("ORDER_WRITE_SLOTS", "4")
                .withProperty("spring.datasource.hikari.maximum-pool-size", "4");
        assertThatCode(() -> OrderAdmissionConfig.create(env, json)).doesNotThrowAnyException();
        env.setProperty("ORDER_THROTTLE_ENABLED", "true");
        assertThatThrownBy(() -> OrderAdmissionConfig.create(env, json))
                .isInstanceOf(IllegalArgumentException.class).hasMessageContaining("ORDER_RATE_PER_SECOND");
        env.setProperty("ORDER_THROTTLE_ENABLED", "false");
        env.setProperty("ORDER_BULKHEAD_ENABLED", "true");
        assertThatThrownBy(() -> OrderAdmissionConfig.create(env, json))
                .isInstanceOf(IllegalArgumentException.class).hasMessageContaining("ORDER_WRITE_SLOTS");
    }
}
