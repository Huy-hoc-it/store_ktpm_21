package vn.edu.sales.api.system.order;

import java.util.function.LongSupplier;

public final class OrderTokenBucket {
    private final double rate;
    private final int burst;
    private final LongSupplier nanoTime;
    private double tokens;
    private long lastRefill;

    public OrderTokenBucket(double rate, int burst, LongSupplier nanoTime) {
        if (!Double.isFinite(rate) || rate <= 0 || burst <= 0) {
            throw new IllegalArgumentException("ORDER_RATE_PER_SECOND must be finite and positive, and ORDER_BURST must be positive");
        }
        this.rate = rate;
        this.burst = burst;
        this.nanoTime = nanoTime;
        tokens = burst;
        lastRefill = nanoTime.getAsLong();
    }

    // Zero indicates admission. A positive value is the Retry-After delay in seconds.
    synchronized long tryConsume() {
        long now = nanoTime.getAsLong();
        tokens = Math.min(burst, tokens + ((now - lastRefill) / 1_000_000_000.0) * rate);
        lastRefill = now;
        if (tokens >= 1) {
            tokens -= 1;
            return 0;
        }
        return Math.max(1, (long) Math.ceil((1 - tokens) / rate));
    }
}
