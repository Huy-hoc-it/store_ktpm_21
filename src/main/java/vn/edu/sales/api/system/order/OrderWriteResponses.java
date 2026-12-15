package vn.edu.sales.api.system.order;

import io.swagger.v3.oas.annotations.headers.Header;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import vn.edu.sales.api.system.common.ApiError;

import java.lang.annotation.*;

@Target(ElementType.METHOD)
@Retention(RetentionPolicy.RUNTIME)
@ApiResponse(responseCode = "201", description = "Đã tạo đơn hàng.",
        content = @Content(mediaType = "application/json", schema = @Schema(implementation = OrderController.OrderResponse.class)))
@ApiResponse(responseCode = "429", description = "ORDER_RATE_EXCEEDED khi hết hạn mức tốc độ đặt hàng.",
        headers = @Header(name = "Retry-After", required = true,
                description = "Số giây đến khi có thêm một lượt, làm tròn lên và tối thiểu 1 giây.",
                schema = @Schema(type = "integer", format = "int64", minimum = "1")),
        content = @Content(mediaType = "application/json", schema = @Schema(implementation = ApiError.class)))
@ApiResponse(responseCode = "503", description = "ORDER_CAPACITY_EXCEEDED khi tất cả suất ghi đơn đều đang bận.",
        headers = @Header(name = "Retry-After", required = true, description = "Luôn chờ 1 giây trước khi thử lại.",
                schema = @Schema(type = "integer", format = "int64", minimum = "1", maximum = "1")),
        content = @Content(mediaType = "application/json", schema = @Schema(implementation = ApiError.class)))
@interface OrderWriteResponses {}
