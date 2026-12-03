package vn.edu.sales.infrastructure.reliability;

import org.junit.jupiter.api.Test;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.transaction.CannotCreateTransactionException;
import vn.edu.sales.application.service.CatalogUnavailableException;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.ResourceNotFoundException;

import java.sql.*;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicLong;

import static org.junit.jupiter.api.Assertions.*;
import static vn.edu.sales.infrastructure.reliability.CatalogCircuit.State.*;

class CatalogCircuitTest {
    private final AtomicLong now = new AtomicLong();
    private final CatalogCircuit circuit = new CatalogCircuit(20, 10, 50, Duration.ofSeconds(10), 3, now::get);

    private void failRead() {
        var error = assertThrows(CatalogUnavailableException.class, () -> circuit.read(() -> {
            throw new CannotCreateTransactionException("connection", new SQLTransientConnectionException());
        }));
        assertFalse(error.rejected());
        assertTrue(error.retryAfterSeconds() >= 1);
    }

    private void open() {
        for (int i = 0; i < 5; i++) failRead();
        for (int i = 0; i < 4; i++) circuit.read(() -> "ok");
        assertEquals(CLOSED, circuit.snapshot().state());
        assertEquals(9, circuit.snapshot().samples());
        circuit.read(() -> "ok");
        assertEquals(OPEN, circuit.snapshot().state());
    }

    private void blocked(int seconds) {
        var error = assertThrows(CatalogUnavailableException.class, () -> circuit.read(() -> fail("adapter reached")));
        assertTrue(error.rejected());
        assertEquals(seconds, error.retryAfterSeconds());
    }

    @Test
    void r03OpensAtTheMinimumAndRoundsRemainingDelayUp() {
        open();
        now.set(1_001_000_000L);
        blocked(9);
        now.set(9_999_999_999L);
        blocked(1);
        assertEquals(10, circuit.snapshot().calls());
        assertEquals(2, circuit.snapshot().rejected());
    }

    @Test
    void onlyTheMostRecentTwentyCompletionsCount() {
        for (int i = 0; i < 30; i++) circuit.read(() -> "ok");
        for (int i = 0; i < 9; i++) failRead();
        assertEquals(20, circuit.snapshot().samples());
        assertEquals(CLOSED, circuit.snapshot().state());
        failRead();
        assertEquals(OPEN, circuit.snapshot().state());
    }

    @Test
    void r04OnlyThreeTrialsCanEnterAndLateResultsCannotCloseANewGeneration() throws Exception {
        open();
        now.addAndGet(Duration.ofSeconds(10).toNanos());
        var entered = new CountDownLatch(2);
        var release = new CountDownLatch(1);
        try (var executor = Executors.newFixedThreadPool(2)) {
            Callable<String> held = () -> circuit.read(() -> {
                entered.countDown();
                try {
                    assertTrue(release.await(5, TimeUnit.SECONDS));
                } catch (InterruptedException e) {
                    throw new AssertionError(e);
                }
                return "ok";
            });
            var first = executor.submit(held);
            var second = executor.submit(held);
            try {
                assertTrue(entered.await(4, TimeUnit.SECONDS));
                circuit.read(() -> {
                    blocked(1);
                    throw new QueryTimeoutException("failed trial");
                });
                fail("expected failed trial");
            } catch (CatalogUnavailableException exception) {
                assertFalse(exception.rejected());
                assertEquals(OPEN, circuit.snapshot().state());
                blocked(10);
            } finally {
                release.countDown();
            }
            assertEquals("ok", first.get());
            assertEquals("ok", second.get());
            assertEquals(3, circuit.snapshot().trials());
            assertEquals(2, circuit.snapshot().lateCompletions());
            assertEquals(OPEN, circuit.snapshot().state());
        }
    }

    @Test
    void r02BusinessErrorsAndBugsDoNotDiluteOrTripTheCircuit() {
        for (var ex : List.of(new ResourceNotFoundException("missing"), new BusinessConflictException("conflict"),
                new IllegalArgumentException("size"), new DataIntegrityViolationException("constraint"),
                new RuntimeException(new SQLSyntaxErrorException("bug")))) {
            assertSame(ex, assertThrows(RuntimeException.class, () -> circuit.read(() -> { throw ex; })));
        }
        assertEquals(0, circuit.snapshot().samples());
        for (var ex : List.of(new SQLException("network", "08S01"), new SQLTimeoutException(),
                new SQLNonTransientConnectionException())) {
            assertThrows(CatalogUnavailableException.class, () -> circuit.read(() -> { throw new RuntimeException(ex); }));
        }
        assertEquals(3, circuit.snapshot().failures());
    }

    @Test
    void r06IgnoredTrialFreesItsPlaceAndThreeGoodTrialsCloseTheCircuit() {
        open();
        now.addAndGet(Duration.ofSeconds(10).toNanos());
        assertThrows(ResourceNotFoundException.class, () -> circuit.read(() -> {
            throw new ResourceNotFoundException("missing");
        }));
        for (int i = 0; i < 2; i++) circuit.read(() -> "ok");
        assertEquals(HALF_OPEN, circuit.snapshot().state());
        circuit.read(() -> "ok");
        assertEquals(CLOSED, circuit.snapshot().state());
        assertEquals(0, circuit.snapshot().samples());
        assertEquals(4, circuit.snapshot().trials());
    }

    @Test
    void closedHikariProxyAtTransactionStartIsAnOutageButSqlBugsStillPropagate() {
        var closed = new CannotCreateTransactionException("transaction",
                new RuntimeException(new SQLException("Connection is closed")));
        var failure = assertThrows(CatalogUnavailableException.class, () -> circuit.read(() -> { throw closed; }));
        assertSame(closed, failure.getCause());
        var invalid = new CannotCreateTransactionException("transaction", new SQLSyntaxErrorException("syntax"));
        assertSame(invalid, assertThrows(CannotCreateTransactionException.class,
                () -> circuit.read(() -> { throw invalid; })));
        assertEquals(1, circuit.snapshot().samples());
        assertEquals(1, circuit.snapshot().failures());
    }

    @Test
    void rejectsUnreachableOrUnsafeThresholdsAtStartup() {
        assertThrows(IllegalArgumentException.class,
                () -> new CatalogCircuit(9, 10, 50, Duration.ofSeconds(1), 3, now::get));
        assertThrows(IllegalArgumentException.class,
                () -> new CatalogCircuit(20, 10, 0, Duration.ofSeconds(1), 3, now::get));
        assertThrows(IllegalArgumentException.class,
                () -> new CatalogCircuit(20, 10, 50, Duration.ZERO, 3, now::get));
    }
}
