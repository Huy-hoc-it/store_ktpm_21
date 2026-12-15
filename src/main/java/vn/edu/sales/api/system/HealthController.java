package vn.edu.sales.api.system;

import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.security.SecurityRequirements;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import vn.edu.sales.application.port.out.DatabaseProbe;

@RestController
public class HealthController {
    private final DatabaseProbe databaseProbe;

    public HealthController(DatabaseProbe databaseProbe) {
        this.databaseProbe = databaseProbe;
    }

    @GetMapping("/api/health")
    @SecurityRequirements
    public HealthResponse health() {
        return new HealthResponse("single-store-service", "UP", "base");
    }

    @GetMapping("/api/health/ready")
    @SecurityRequirements
    @ApiResponses({
        @ApiResponse(responseCode = "200", description = "MySQL is ready", useReturnTypeSchema = true),
        @ApiResponse(responseCode = "503", description = "Database probe failed", useReturnTypeSchema = true)
    })
    public ResponseEntity<Readiness> ready() {
        if (!databaseProbe.ready()) {
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).body(new Readiness("DOWN"));
        }
        return ResponseEntity.ok(new Readiness("UP"));
    }

    public record Readiness(String status) {}
    public record HealthResponse(String service, String status, String stage) {}
}
