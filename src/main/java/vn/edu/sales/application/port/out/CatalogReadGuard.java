package vn.edu.sales.application.port.out;

import java.util.function.Supplier;

@FunctionalInterface
public interface CatalogReadGuard {
    <T> T read(Supplier<T> operation);
}
