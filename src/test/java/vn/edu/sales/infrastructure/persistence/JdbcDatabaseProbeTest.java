package vn.edu.sales.infrastructure.persistence;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import org.junit.jupiter.api.Test;

import java.time.Duration;

import static org.junit.jupiter.api.Assertions.*;

class JdbcDatabaseProbeTest {
    @Test
    void boundsAcquisitionEvenWhenTheSharedPoolIsExhausted() throws Exception {
        var config = new HikariConfig();
        config.setJdbcUrl("jdbc:h2:mem:probe-busy");
        config.setMaximumPoolSize(1);
        config.setConnectionTimeout(5000);
        try (var pool = new HikariDataSource(config)) {
            var probe = new JdbcDatabaseProbe(pool, 250);
            try {
                assertTrue(probe.ready());
                assertEquals(0, pool.getHikariPoolMXBean().getActiveConnections());
                try (var held = pool.getConnection()) {
                    assertTimeout(Duration.ofSeconds(2), () -> assertFalse(probe.ready()));
                }
                assertEquals(2, probe.probeCount());
            } finally {
                probe.stop();
            }
        }
    }
}
