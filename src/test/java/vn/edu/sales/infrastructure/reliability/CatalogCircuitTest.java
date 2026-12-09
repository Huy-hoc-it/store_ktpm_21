package vn.edu.sales.infrastructure.reliability;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.MethodSource;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.transaction.CannotCreateTransactionException;
import vn.edu.sales.application.service.CatalogUnavailableException;
import vn.edu.sales.domain.exception.BusinessConflictException;
import vn.edu.sales.domain.exception.ResourceNotFoundException;

import java.sql.*;
import java.time.Duration;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicLong;
import java.util.stream.Stream;

import static org.assertj.core.api.Assertions.*;
import static vn.edu.sales.infrastructure.reliability.CatalogCircuit.State.*;

class CatalogCircuitTest {
    private AtomicLong now;
    private CatalogCircuit circuit;

    @BeforeEach
    void setUp() {
        now = new AtomicLong();
        circuit = new CatalogCircuit(20, 10, 50, Duration.ofSeconds(10), 3, now::get);
    }

    private void failRead() {
        assertThatThrownBy(() -> circuit.read(() -> {
            throw new CannotCreateTransactionException("connection", new SQLTransientConnectionException());
        })).isInstanceOfSatisfying(CatalogUnavailableException.class, error -> {
            assertThat(error.rejected()).isFalse();
            assertThat(error.retryAfterSeconds()).isPositive();
        });
    }

    private void openCircuit() {
        for (int i = 0; i < 5; i++) {
            failRead();
        }
        for (int i = 0; i < 4; i++) {
            circuit.read(() -> "ok");
        }
        assertThat(circuit.snapshot().state()).isEqualTo(CLOSED);
        assertThat(circuit.snapshot().samples()).isEqualTo(9);
        circuit.read(() -> "ok");
        assertThat(circuit.snapshot().state()).isEqualTo(OPEN);
    }

    private void assertRejected(long retryAfterSeconds) {
        assertThatThrownBy(() -> circuit.read(() -> fail("Unexpected repository call")))
                .isInstanceOfSatisfying(CatalogUnavailableException.class, error -> {
                    assertThat(error.rejected()).isTrue();
                    assertThat(error.retryAfterSeconds()).isEqualTo(retryAfterSeconds);
                });
    }

    @Test
    void opensAfterFiveFailuresInTenCallsAndRoundsRetryAfterUp() {
        openCircuit();
        now.set(Duration.ofMillis(1001).toNanos());
        assertRejected(9);
        now.set(Duration.ofSeconds(10).toNanos() - 1);
        assertRejected(1);
        assertThat(circuit.snapshot().calls()).isEqualTo(10);
        assertThat(circuit.snapshot().rejected()).isEqualTo(2);
    }

    @Test
    void countsOnlyTheLastTwentyCalls() {
        for (int i = 0; i < 30; i++) {
            circuit.read(() -> "ok");
        }
        for (int i = 0; i < 9; i++) {
            failRead();
        }
        assertThat(circuit.snapshot().samples()).isEqualTo(20);
        assertThat(circuit.snapshot().state()).isEqualTo(CLOSED);
        failRead();
        assertThat(circuit.snapshot().state()).isEqualTo(OPEN);
    }

    @Test
    void removesTheOldestFailureWhenTheWindowIsFull() {
        failRead();
        for (int i = 0; i < 19; i++) {
            circuit.read(() -> "ok");
        }
        assertThat(circuit.snapshot().failures()).isOne();
        circuit.read(() -> "ok");
        assertThat(circuit.snapshot().failures()).isZero();
        assertThat(circuit.snapshot().samples()).isEqualTo(20);
    }

    @Test
    void limitsHalfOpenCallsAndIgnoresLateResultsAfterReopening() throws Exception {
        openCircuit();
        now.addAndGet(Duration.ofSeconds(10).toNanos());
        CountDownLatch entered = new CountDownLatch(2);
        CountDownLatch release = new CountDownLatch(1);
        Callable<String> slowRead = () -> circuit.read(() -> {
            entered.countDown();
            try {
                assertThat(release.await(5, TimeUnit.SECONDS)).isTrue();
            } catch (InterruptedException exception) {
                Thread.currentThread().interrupt();
                throw new AssertionError(exception);
            }
            return "ok";
        });

        try (ExecutorService executor = Executors.newFixedThreadPool(2)) {
            Future<String> first = executor.submit(slowRead);
            Future<String> second = executor.submit(slowRead);
            try {
                assertThat(entered.await(4, TimeUnit.SECONDS)).isTrue();
                assertThatThrownBy(() -> circuit.read(() -> {
                    assertRejected(1);
                    throw new QueryTimeoutException("failed trial");
                })).isInstanceOfSatisfying(CatalogUnavailableException.class, error ->
                        assertThat(error.rejected()).isFalse());
                assertThat(circuit.snapshot().state()).isEqualTo(OPEN);
                assertRejected(10);
            } finally {
                release.countDown();
            }
            assertThat(first.get()).isEqualTo("ok");
            assertThat(second.get()).isEqualTo("ok");
            assertThat(circuit.snapshot().trials()).isEqualTo(3);
            assertThat(circuit.snapshot().lateCompletions()).isEqualTo(2);
            assertThat(circuit.snapshot().state()).isEqualTo(OPEN);
        }
    }

    @ParameterizedTest
    @MethodSource("ignoredErrors")
    void propagatesErrorsThatDoNotAffectDatabaseHealth(RuntimeException error) {
        assertThatThrownBy(() -> circuit.read(() -> {
            throw error;
        })).isSameAs(error);
        assertThat(circuit.snapshot().samples()).isZero();
    }

    static Stream<RuntimeException> ignoredErrors() {
        return Stream.of(
                new ResourceNotFoundException("missing"),
                new BusinessConflictException("conflict"),
                new IllegalArgumentException("size"),
                new DataIntegrityViolationException("constraint"),
                new RuntimeException(new SQLSyntaxErrorException("bug")),
                new CannotCreateTransactionException("transaction", new SQLSyntaxErrorException("syntax"))
        );
    }

    @ParameterizedTest
    @MethodSource("databaseErrors")
    void countsConnectionFailuresAndKeepsTheOriginalCause(RuntimeException error) {
        assertThatThrownBy(() -> circuit.read(() -> {
            throw error;
        })).isInstanceOf(CatalogUnavailableException.class).hasCauseReference(error);
        assertThat(circuit.snapshot().samples()).isOne();
        assertThat(circuit.snapshot().failures()).isOne();
    }

    static Stream<RuntimeException> databaseErrors() {
        return Stream.of(
                new RuntimeException(new SQLException("network", "08S01")),
                new RuntimeException(new SQLTimeoutException()),
                new RuntimeException(new SQLNonTransientConnectionException()),
                new CannotCreateTransactionException("transaction",
                        new RuntimeException(new SQLException("Connection is closed")))
        );
    }

    @Test
    void releasesIgnoredTrialAndClosesAfterThreeSuccessfulReads() {
        openCircuit();
        now.addAndGet(Duration.ofSeconds(10).toNanos());
        assertThatThrownBy(() -> circuit.read(() -> {
            throw new ResourceNotFoundException("missing");
        })).isInstanceOf(ResourceNotFoundException.class);
        circuit.read(() -> "ok");
        circuit.read(() -> "ok");
        assertThat(circuit.snapshot().state()).isEqualTo(HALF_OPEN);
        circuit.read(() -> "ok");
        assertThat(circuit.snapshot().state()).isEqualTo(CLOSED);
        assertThat(circuit.snapshot().samples()).isZero();
        assertThat(circuit.snapshot().trials()).isEqualTo(4);
    }

    @ParameterizedTest
    @CsvSource({
        "9, 10, 50, 10, 3",
        "20, 0, 50, 10, 3",
        "20, 10, 0, 10, 3",
        "20, 10, 101, 10, 3",
        "20, 10, 50, 0, 3",
        "20, 10, 50, 10, 0"
    })
    void rejectsInvalidSettings(int window, int minimumCalls, int failurePercent, int openSeconds, int trials) {
        assertThatIllegalArgumentException().isThrownBy(() -> new CatalogCircuit(
                window, minimumCalls, failurePercent, Duration.ofSeconds(openSeconds), trials, now::get));
    }
}
