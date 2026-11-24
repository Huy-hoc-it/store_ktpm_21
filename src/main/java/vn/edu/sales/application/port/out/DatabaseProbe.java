package vn.edu.sales.application.port.out;

@FunctionalInterface
public interface DatabaseProbe {
    boolean ready();
}
