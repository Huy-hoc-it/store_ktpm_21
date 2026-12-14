package vn.edu.sales.infrastructure.persistence;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import org.junit.jupiter.api.Test;

import java.sql.Connection;
import java.time.Duration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertTimeout;

class JdbcDatabaseProbeTest {
    @Test
    void boundsAcquisitionEvenWhenTheSharedPoolIsExhausted() throws Exception {
        HikariConfig config = new HikariConfig();
        config.setJdbcUrl("jdbc:h2:mem:probe-busy");
        config.setMaximumPoolSize(1);
        config.setConnectionTimeout(5000);
        try (HikariDataSource pool = new HikariDataSource(config)) {
            JdbcDatabaseProbe probe = new JdbcDatabaseProbe(pool, 250);
            try {
                assertThat(probe.ready()).isTrue();
                assertThat(pool.getHikariPoolMXBean().getActiveConnections()).isZero();
                try (Connection connection = pool.getConnection()) {
                    assertThat(connection.isClosed()).isFalse();
                    assertTimeout(Duration.ofSeconds(2), () -> assertThat(probe.ready()).isFalse());
                }
                assertThat(probe.probeCount()).isEqualTo(2);
            } finally {
                probe.stop();
            }
        }
    }
}
