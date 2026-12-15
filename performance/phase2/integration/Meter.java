import java.io.*;
import java.util.concurrent.Semaphore;
import org.springframework.boot.SpringApplication;
import org.springframework.security.web.SecurityFilterChain;
import com.zaxxer.hikari.HikariDataSource;
import vn.edu.sales.SalesServiceApplication;

/** Reads the actual Spring filter and Hikari pool without changing order handling. */
public class Meter {
  public static void main(String[] args) throws Exception {
    var app = SpringApplication.run(SalesServiceApplication.class, args);
    var ds = app.getBean(javax.sql.DataSource.class).unwrap(HikariDataSource.class);
    if (ds.getMaximumPoolSize()!=10) throw new IllegalStateException("Unexpected Hikari pool");
    var pool = ds.getHikariPoolMXBean();
    Semaphore found = null;
    boolean filter=false, bucket=false;
    for (var chain : app.getBeansOfType(SecurityFilterChain.class).values()) {
      for (var f : chain.getFilters()) {
        if (!f.getClass().getSimpleName().equals("OrderAdmissionFilter")) continue;
        filter = true;
        var s=f.getClass().getDeclaredField("writeSlots");
        var t=f.getClass().getDeclaredField("throttle");
        s.setAccessible(true);
        t.setAccessible(true);
        found=(Semaphore)s.get(f);
        bucket=t.get(f)!=null;
      }
    }
    String v=System.getenv("B3_MODE");
    int cap=found==null ? 0 : found.availablePermits();
    if (filter == v.equals("A") || bucket!=v.contains("T") || (found!=null)!=v.contains("B")
        || (found!=null && cap!=Integer.parseInt(System.getenv("ORDER_WRITE_SLOTS"))))
      throw new IllegalStateException("Unexpected filter settings");
    final Semaphore slots=found;
    var thread=new Thread(() -> {
      try (var out=new PrintWriter(new FileWriter(System.getenv("B3_METER")),true)) {
        out.println("unix_ms,hikari_active,hikari_waiting,slots_used");
        while (true) {
          out.println(System.currentTimeMillis()+","+pool.getActiveConnections()+","+
              pool.getThreadsAwaitingConnection()+","+(slots==null ? "" : String.valueOf(cap-slots.availablePermits())));
          Thread.sleep(100);
        }
      } catch (Exception e) { e.printStackTrace(); }
    });
    thread.setDaemon(true);
    thread.start();
  }
}
