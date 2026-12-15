package vn.edu.sales.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import vn.edu.sales.application.port.out.OrderPageReader;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.application.services.OrderQueryService;

@Configuration(proxyBeanMethods = false)
public class OrderQueryConfig {
    @Bean
    OrderQueryService orderQueryService(OrderPageReader reader, UserRepository users) {
        return new OrderQueryService(reader, users);
    }
}
