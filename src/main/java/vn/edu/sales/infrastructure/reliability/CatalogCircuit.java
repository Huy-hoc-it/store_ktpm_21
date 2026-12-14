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

    private final int window, minimum, failurePercent, trialLimit;
    private final long waitNanos;
    private final LongSupplier clock;
    private final ArrayDeque<Boolean> history = new ArrayDeque<>();
    private State state = State.CLOSED;
    private int failures, activeTrials, successes;
    private long openedAt, generation, requests, rejected, calls, trials, lateCompletions;

    public CatalogCircuit(int window, int minimum, int failurePercent, Duration wait,
                          int trialLimit, LongSupplier clock) {
        if (minimum < 1 || minimum > window || failurePercent < 1 || failurePercent > 100
                || wait.isNegative() || wait.isZero() || trialLimit < 1) {
            throw new IllegalArgumentException("Invalid catalog-read circuit configuration");
        }
        this.window = window;
        this.minimum = minimum;
        this.failurePercent = failurePercent;
        this.waitNanos = wait.toNanos();
        this.trialLimit = trialLimit;
        this.clock = clock;
    }

    @Override
    public <T> T read(Supplier<T> operation) {
        long ticket = admit();
        T result;
        try {
            result = operation.get();
        } catch (RuntimeException | Error error) {
            Throwable outage = databaseFailure(error);
            if (outage == null) {
                ignore(ticket);
                throw error;
            }
            long delay = complete(ticket, outage);
            throw new CatalogUnavailableException(false, delay, error);
        }
        complete(ticket, null);
        return result;
    }

    private synchronized long admit() {
        requests++;
        if (state == State.OPEN && clock.getAsLong() - openedAt >= waitNanos) {
            transition(State.HALF_OPEN, "wait_elapsed");
        }
        if (state == State.OPEN || (state == State.HALF_OPEN && activeTrials + successes >= trialLimit)) {
            rejected++;
            throw new CatalogUnavailableException(true, retryAfter(), null);
        }
        if (state == State.HALF_OPEN) {
            activeTrials++;
            trials++;
        }
        calls++;
        log.debug("catalog-read call={} state={}", calls, state);
        return generation;
    }

    private synchronized void ignore(long ticket) {
        if (ticket != generation) lateCompletions++;
        else if (state == State.HALF_OPEN) activeTrials--;
    }

    private synchronized long complete(long ticket, Throwable outage) {
        // A slow call from a previous generation must never decide a later trial.
        if (ticket != generation) {
            lateCompletions++;
            return retryAfter();
        }
        if (state == State.HALF_OPEN) {
            activeTrials--;
            if (outage != null) transition(State.OPEN, outage.getClass().getSimpleName());
            else if (++successes == trialLimit) transition(State.CLOSED, "trials_passed");
        } else {
            if (history.size() == window && history.removeFirst()) failures--;
            history.addLast(outage != null);
            if (outage != null) failures++;
            if (history.size() >= minimum && 100L * failures >= (long) failurePercent * history.size()) {
                transition(State.OPEN, outage == null ? "failure_threshold" : outage.getClass().getSimpleName());
            }
        }
        return retryAfter();
    }

    private long retryAfter() {
        if (state != State.OPEN) return 1;
        long remaining = waitNanos - (clock.getAsLong() - openedAt);
        return Math.max(1, Math.ceilDiv(remaining, 1_000_000_000L));
    }

    private void transition(State next, String reason) {
        int samples = state == State.HALF_OPEN ? successes + (next == State.OPEN ? 1 : 0) : history.size();
        log.info("catalog-read from={} to={} samples={} reason={} calls={} rejected={} trials={}",
                state, next, samples, reason, calls, rejected, trials);
        if (next == State.OPEN) openedAt = clock.getAsLong();
        state = next;
        generation++;
        history.clear();
        failures = activeTrials = successes = 0;
    }

    private static Throwable databaseFailure(Throwable error) {
        boolean startingTransaction = false;
        for (Throwable cause = error; cause != null; cause = cause.getCause()) {
            if (cause instanceof CannotCreateTransactionException) startingTransaction = true;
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
