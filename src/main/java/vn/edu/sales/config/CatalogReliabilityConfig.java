package vn.edu.sales.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import vn.edu.sales.infrastructure.reliability.CatalogCircuit;

import java.time.Duration;

@Configuration
public class CatalogReliabilityConfig {
    @Bean
    CatalogCircuit catalogCircuit(
            @Value("${CATALOG_WINDOW:20}") int windowSize,
            @Value("${CATALOG_MIN_CALLS:10}") int minimumCalls,
            @Value("${CATALOG_FAILURE_PERCENT:50}") int failurePercent,
            @Value("${CATALOG_OPEN_SECONDS:10}") int openSeconds,
            @Value("${CATALOG_HALF_OPEN_CALLS:3}") int trialLimit) {
        Duration openDuration = Duration.ofSeconds(openSeconds);
        return new CatalogCircuit(windowSize, minimumCalls, failurePercent, openDuration, trialLimit, System::nanoTime);
    }
}
