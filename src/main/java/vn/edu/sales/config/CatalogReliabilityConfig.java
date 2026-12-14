package vn.edu.sales.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import vn.edu.sales.infrastructure.reliability.CatalogCircuit;

import java.time.Duration;

@Configuration
public class CatalogReliabilityConfig {
    @Bean
    CatalogCircuit catalogCircuit(@Value("${CATALOG_WINDOW:20}") int window,
                                  @Value("${CATALOG_MIN_CALLS:10}") int minimum,
                                  @Value("${CATALOG_FAILURE_PERCENT:50}") int threshold,
                                  @Value("${CATALOG_OPEN_SECONDS:10}") int seconds,
                                  @Value("${CATALOG_HALF_OPEN_CALLS:3}") int trials) {
        return new CatalogCircuit(window, minimum, threshold, Duration.ofSeconds(seconds), trials, System::nanoTime);
    }
}
