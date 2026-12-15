package vn.edu.sales.application.service;

public final class CatalogUnavailableException extends RuntimeException {
    private final boolean rejected;
    private final long retryAfterSeconds;

    public CatalogUnavailableException(boolean rejected, long retryAfterSeconds, Throwable cause) {
        super(rejected ? "Catalog circuit open" : "Catalog unavailable", cause);
        this.rejected = rejected;
        this.retryAfterSeconds = retryAfterSeconds;
    }

    public boolean rejected() {
        return rejected;
    }

    public long retryAfterSeconds() {
        return retryAfterSeconds;
    }
}
