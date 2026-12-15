package vn.edu.sales.api.product;

import io.swagger.v3.oas.annotations.headers.Header;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import vn.edu.sales.api.system.common.ApiError;

import java.lang.annotation.*;

@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
@ApiResponse(responseCode = "200", description = "OK", useReturnTypeSchema = true)
@ApiResponse(responseCode = "503", description = "CATALOG_UNAVAILABLE or CATALOG_CIRCUIT_OPEN",
        headers = @Header(name = "Retry-After", description = "Seconds before another attempt",
                schema = @Schema(type = "integer", minimum = "1")),
        content = @Content(mediaType = "application/json", schema = @Schema(implementation = ApiError.class)))
@interface CatalogResponses {}
