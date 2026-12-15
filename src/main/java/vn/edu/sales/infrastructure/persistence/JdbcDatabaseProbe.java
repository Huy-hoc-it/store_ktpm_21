package vn.edu.sales.infrastructure.persistence;

import jakarta.annotation.PreDestroy;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import vn.edu.sales.application.port.out.DatabaseProbe;

import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.concurrent.*;
import java.util.concurrent.atomic.LongAdder;

@Component
public final class JdbcDatabaseProbe implements DatabaseProbe {
    private final DataSource dataSource;
    private final int timeoutMs;
    private final LongAdder probes = new LongAdder();
    // Bound both the caller's wait and the number of outstanding JDBC operations.
    private final ThreadPoolExecutor worker = new ThreadPoolExecutor(0, 1, 30, TimeUnit.SECONDS,
            new SynchronousQueue<>(), Thread.ofPlatform().daemon().name("mysql-ready").factory());

    public JdbcDatabaseProbe(DataSource dataSource, @Value("${DB_PROBE_TIMEOUT_MS:1500}") int timeoutMs) {
        if (timeoutMs <= 0) {
            throw new IllegalArgumentException("DB_PROBE_TIMEOUT_MS must be positive");
        }
        this.dataSource = dataSource;
        this.timeoutMs = timeoutMs;
    }

    @Override
    public boolean ready() {
        probes.increment();
        Future<Boolean> result;
        try {
            result = worker.submit(this::checkConnection);
        } catch (RejectedExecutionException busy) {
            return false;
        }
        try {
            return result.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            return false;
        } catch (TimeoutException | ExecutionException failure) {
            return false;
        } finally {
            if (!result.isDone()) {
                result.cancel(true);
            }
        }
    }

    private boolean checkConnection() throws SQLException {
        try (Connection connection = dataSource.getConnection();
             Statement statement = connection.createStatement()) {
            statement.setQueryTimeout(1);
            try (ResultSet result = statement.executeQuery("SELECT 1")) {
                return result.next() && result.getInt(1) == 1;
            }
        }
    }

    public long probeCount() {
        return probes.sum();
    }

    @PreDestroy
    void stop() {
        worker.shutdownNow();
    }
}
