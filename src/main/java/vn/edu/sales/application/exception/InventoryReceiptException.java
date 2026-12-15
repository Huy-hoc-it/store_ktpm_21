package vn.edu.sales.application.exception;

public class InventoryReceiptException extends RuntimeException {
    public InventoryReceiptException() {
        super("Cannot read the recorded inventory movement");
    }
}
