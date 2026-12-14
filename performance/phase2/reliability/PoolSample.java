import com.sun.tools.attach.VirtualMachine;
import javax.management.ObjectName;
import javax.management.remote.JMXConnectorFactory;
import javax.management.remote.JMXServiceURL;

/** Local attach only. Record the shared Hikari pool without adding an HTTP metrics route. */
class PoolSample {
    public static void main(String[] args) throws Exception {
        var vm = VirtualMachine.attach(args[0]);
        String url;
        try {
            url = vm.startLocalManagementAgent();
        } finally {
            vm.detach();
        }
        try (var connector = JMXConnectorFactory.connect(new JMXServiceURL(url))) {
            var server = connector.getMBeanServerConnection();
            var pool = new ObjectName("com.zaxxer.hikari:type=Pool (HikariPool-1)");
            while (server.isRegistered(pool)) {
                System.out.printf("%d,%s,%s%n", System.currentTimeMillis(),
                        server.getAttribute(pool, "ActiveConnections"),
                        server.getAttribute(pool, "ThreadsAwaitingConnection"));
                Thread.sleep(200);
            }
        }
    }
}
