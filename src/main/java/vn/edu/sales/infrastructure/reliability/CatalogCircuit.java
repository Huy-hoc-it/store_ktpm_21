package vn.edu.sales.infrastructure.reliability;

import org.hibernate.exception.JDBCConnectionException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.QueryTimeoutException;
import org.springframework.jdbc.CannotGetJdbcConnectionException;
import org.springframework.transaction.CannotCreateTransactionException;
import vn.edu.sales.application.port.out.CatalogReadGuard;
import vn.edu.sales.application.service.CatalogUnavailableException;

import java.sql.*;
import java.time.Duration;
import java.util.ArrayDeque;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

/** One circuit per process. Only bookkeeping is serialized, never the database call. */
public final class CatalogCircuit implements CatalogReadGuard {
    private static final Logger log = LoggerFactory.getLogger(CatalogCircuit.class);
    public enum State { CLOSED, OPEN, HALF_OPEN }
    public record Snapshot(State state, int samples, int failures, long requests, long rejected,
                           long calls, long trials, long lateCompletions) {}

    private final int windowSize;
    private final int minimumCalls;
    private final int failurePercent;
    private final int trialLimit;
    private final long openDurationNanos;
    private final LongSupplier clock;
    private final ArrayDeque<Boolean> history = new ArrayDeque<>();
    private State state = State.CLOSED;
    private int failures;
    private int activeTrials;
    private int successfulTrials;
    private long openedAt;
    private long generation;

    private long requests;
    private long rejected;
    private long calls;
    private long trials;
    private long lateCompletions;

    public CatalogCircuit(
            int windowSize,
            int minimumCalls,
            int failurePercent,
            Duration openDuration,
            int trialLimit,
            LongSupplier clock) {
        if (minimumCalls < 1 || minimumCalls > windowSize || failurePercent < 1 || failurePercent > 100
                || openDuration.isNegative() || openDuration.isZero() || trialLimit < 1) {
            throw new IllegalArgumentException("Invalid catalog-read circuit configuration");
        }
        this.windowSize = windowSize;
        this.minimumCalls = minimumCalls;
        this.failurePercent = failurePercent;
        this.openDurationNanos = openDuration.toNanos();
        this.trialLimit = trialLimit;
        this.clock = clock;
    }

    @Override
    public <T> T read(Supplier<T> operation) {
        long callGeneration = startCall();
        T result;
        try {
            result = operation.get();
        } catch (RuntimeException | Error error) {
            Throwable databaseError = findDatabaseError(error);
            if (databaseError == null) {
                ignoreCall(callGeneration);
                throw error;
            }
            long retryAfterSeconds = finishCall(callGeneration, databaseError);
            throw new CatalogUnavailableException(false, retryAfterSeconds, error);
        }
        finishCall(callGeneration, null);
        return result;
    }

    private synchronized long startCall() {
        requests++;
        if (state == State.OPEN && clock.getAsLong() - openedAt >= openDurationNanos) {
            transition(State.HALF_OPEN, "wait_elapsed");
        }
        boolean trialLimitReached = state == State.HALF_OPEN && activeTrials + successfulTrials >= trialLimit;
        if (state == State.OPEN || trialLimitReached) {
            rejected++;
            throw new CatalogUnavailableException(true, getRetryAfterSeconds(), null);
        }
        if (state == State.HALF_OPEN) {
            activeTrials++;
            trials++;
        }
        calls++;
        log.debug("catalog-read call={} state={}", calls, state);
        return generation;
    }

    private synchronized void ignoreCall(long callGeneration) {
        if (callGeneration != generation) {
            lateCompletions++;
        } else if (state == State.HALF_OPEN) {
            activeTrials--;
        }
    }

    private synchronized long finishCall(long callGeneration, Throwable databaseError) {
        // Ignore results from calls that started before the last state change.
        if (callGeneration != generation) {
            lateCompletions++;
        } else if (state == State.HALF_OPEN) {
            recordTrial(databaseError);
        } else {
            recordClosedCall(databaseError);
        }
        return getRetryAfterSeconds();
    }

    private void recordTrial(Throwable databaseError) {
        activeTrials--;
        if (databaseError != null) {
            transition(State.OPEN, databaseError.getClass().getSimpleName());
            return;
        }
        successfulTrials++;
        if (successfulTrials == trialLimit) {
            transition(State.CLOSED, "trials_passed");
        }
    }

    private void recordClosedCall(Throwable databaseError) {
        if (history.size() == windowSize) {
            boolean oldestCallFailed = history.removeFirst();
            if (oldestCallFailed) {
                failures--;
            }
        }
        boolean failed = databaseError != null;
        history.addLast(failed);
        if (failed) {
            failures++;
        }
        int samples = history.size();
        if (samples >= minimumCalls && 100L * failures >= (long) failurePercent * samples) {
            String reason = failed ? databaseError.getClass().getSimpleName() : "failure_threshold";
            transition(State.OPEN, reason);
        }
    }

    private long getRetryAfterSeconds() {
        if (state != State.OPEN) {
            return 1;
        }
        long remainingNanos = openDurationNanos - (clock.getAsLong() - openedAt);
        return Math.max(1, Math.ceilDiv(remainingNanos, 1_000_000_000L));
    }

    private void transition(State next, String reason) {
        int samples = history.size();
        if (state == State.HALF_OPEN) {
            samples = successfulTrials;
            if (next == State.OPEN) {
                samples++;
            }
        }
        log.info("catalog-read from={} to={} samples={} reason={} calls={} rejected={} trials={}",
                state, next, samples, reason, calls, rejected, trials);
        if (next == State.OPEN) {
            openedAt = clock.getAsLong();
        }
        state = next;
        generation++;
        history.clear();
        failures = 0;
        activeTrials = 0;
        successfulTrials = 0;
    }

    private static Throwable findDatabaseError(Throwable error) {
        boolean startingTransaction = false;
        for (Throwable cause = error; cause != null; cause = cause.getCause()) {
            if (cause instanceof CannotCreateTransactionException) {
                startingTransaction = true;
            }
            // Hikari's closed proxy can fail transaction setup without a SQLState during shutdown.
            if (startingTransaction && cause instanceof SQLException sql && sql.getSQLState() == null
                    && "Connection is closed".equalsIgnoreCase(sql.getMessage())) {
                return sql;
            }
            if (cause instanceof SQLTransientConnectionException || cause instanceof SQLNonTransientConnectionException
                    || cause instanceof SQLTimeoutException || cause instanceof SQLRecoverableException
                    || cause instanceof CannotGetJdbcConnectionException || cause instanceof JDBCConnectionException
                    || cause instanceof QueryTimeoutException || cause instanceof jakarta.persistence.QueryTimeoutException
                    || (cause instanceof SQLException sql && sql.getSQLState() != null
                        && sql.getSQLState().startsWith("08"))) {
                return cause;
            }
        }
        return null;
    }

    public synchronized Snapshot snapshot() {
        return new Snapshot(state, history.size(), failures, requests, rejected, calls, trials, lateCompletions);
    }
}
