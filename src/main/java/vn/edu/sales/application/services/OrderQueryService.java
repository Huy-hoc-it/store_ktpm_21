package vn.edu.sales.application.services;

import vn.edu.sales.application.port.out.OrderPage;
import vn.edu.sales.application.port.out.OrderPageReader;
import vn.edu.sales.application.port.out.UserRepository;
import vn.edu.sales.domain.model.OrderStatus;

public class OrderQueryService {
    private final OrderPageReader reader;
    private final UserRepository users;

    public OrderQueryService(OrderPageReader reader, UserRepository users) {
        this.reader = reader;
        this.users = users;
    }

    public OrderPage searchMine(String email, OrderStatus status, String code, int page, int size) {
        var customer = OrderCustomers.requireActive(users, email);
        return reader.read(new OrderPageReader.Query(customer.id(), status, code, page, size));
    }

    public OrderPage searchAll(OrderStatus status, String code, int page, int size) {
        return reader.read(new OrderPageReader.Query(null, status, code, page, size));
    }
}
