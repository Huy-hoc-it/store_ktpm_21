# me100-100000 · B1 · lượt 5

GET /api/orders/me?page=0&size=100 với 20 client, 30 giây làm nóng, 60 giây đo. Mỗi client gửi tiếp sau khi nhận phản hồi, không retry. CPU máy và JVM tính theo %, RSS tính theo byte. Dùng JMX để lấy số kết nối bận và luồng chờ. CPU MySQL và JVM theo % của một lõi. Đã tách probes.csv và auth.csv khỏi tải. Log máy chủ chỉ lưu trong phiên tạm.
