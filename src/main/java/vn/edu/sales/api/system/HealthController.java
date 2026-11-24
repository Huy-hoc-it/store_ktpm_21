package vn.edu.sales.api.system;

import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.security.SecurityRequirements;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import vn.edu.sales.application.port.out.DatabaseProbe;

@RestController
public class HealthController {
    private final DatabaseProbe database;

    public HealthController(DatabaseProbe database) {
        this.database = database;
    }

    @SecurityRequirements
    @GetMapping("/api/health")
    public HealthResponse health() {
        return new HealthResponse("single-store-service", "UP", "base");
    }

    @SecurityRequirements
    @ApiResponse(responseCode = "200", description = "MySQL is ready", useReturnTypeSchema = true)
    @ApiResponse(responseCode = "503", description = "Database probe failed", useReturnTypeSchema = true)
    @GetMapping("/api/health/ready")
    public ResponseEntity<Readiness> ready() {
        return database.ready()
                ? ResponseEntity.ok(new Readiness("UP"))
                : ResponseEntity.status(503).body(new Readiness("DOWN"));
    }

    public record Readiness(String status) {}
    public record HealthResponse(String service, String status, String stage) {}
}
