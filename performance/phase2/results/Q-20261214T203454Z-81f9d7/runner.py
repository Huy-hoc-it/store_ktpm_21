"""Kaggle CPU • Pha 2 • Kiểm tra và đo riêng luồng đọc Q."""
from pathlib import Path
from contextlib import contextmanager
from collections import Counter
from datetime import datetime, timezone
from math import ceil
from statistics import median, mean
import asyncio, base64, csv, hashlib, json, os, platform, re, secrets, shutil, subprocess as sp, sys, time
import httpx, psutil

SEED = 2101
PORT = 18082
HOST = f"http://127.0.0.1:{PORT}"
POOL, TIMEOUT, REPEATS = 10, 6, 3
JVM = ["-Xms256m","-Xmx1024m","-Duser.timezone=UTC"]
ADMIN, MINE = "/api/admin/orders", "/api/orders/me"
MAIN = "admin100-100000"
CASES = {MAIN:(100000,"admin",100), "admin100-1000":(1000,"admin",100),
         "admin100-10000":(10000,"admin",100), "me20-100000":(100000,"alice",20),
         "me100-100000":(100000,"alice",100)}
def check(ok, message):
    if not ok:
        raise RuntimeError(message)

def write_json(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2), encoding="utf-8")

def write_csv(path, rows):
    check(bool(rows), "Không có mẫu "+path.name)
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def sql(query, database=None):
    args=["mysql","--protocol=SOCKET","-uroot","--batch","--skip-column-names"]
    if database:
        args.append(database)
    result=sp.run(args,input=query,text=True,capture_output=True,timeout=240)
    if result.returncode:
        code=re.search(r"ERROR \d+",result.stderr)
        raise RuntimeError("Lỗi MySQL " + (code[0] if code else str(result.returncode)))
    return result.stdout.strip()

@contextmanager
def server(jar,work):
    suffix=secrets.token_hex(8)
    db,user="q8_"+suffix,"qa"+suffix
    pwd=secrets.token_hex(24)
    password="Test@8"+secrets.token_hex(16)
    sql(f"CREATE DATABASE {db} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;")
    proc=None
    log=work/(suffix+".log")
    try:
        for host in ("localhost","127.0.0.1"):
            sql(f"CREATE USER '{user}'@'{host}' IDENTIFIED BY '{pwd}'; GRANT ALL ON {db}.* TO '{user}'@'{host}';")
        env=dict(os.environ,SPRING_PROFILES_ACTIVE="mysql",SERVER_ADDRESS="127.0.0.1",SERVER_PORT=str(PORT),
                 DB_URL=f"jdbc:mysql://127.0.0.1:3306/{db}?serverTimezone=UTC&allowPublicKeyRetrieval=true&useSSL=false",
                 DB_USERNAME=user,DB_PASSWORD=pwd,JWT_SECRET=base64.b64encode(secrets.token_bytes(48)).decode(),
                 SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE=str(POOL),SPRING_JPA_SHOW_SQL="false",
                 BOOTSTRAP_ADMIN_EMAIL="admin@example.test",BOOTSTRAP_ADMIN_PASSWORD=password)
        with log.open("w") as fp:
            proc=sp.Popen(["java",*JVM,"-jar",str(jar)],env=env,cwd=work,stdout=fp,stderr=sp.STDOUT)
        with httpx.Client(base_url=HOST,timeout=10,trust_env=False) as client:
            for _ in range(150):
                check(proc.poll() is None,f"JVM dừng sớm. Kiểm tra log riêng tại {log}")
                try:
                    login=client.post("/api/auth/login",json={"email":"admin@example.test","password":password})
                    if login.status_code==200 and login.json()["role"]=="ADMIN":
                        break
                except httpx.TransportError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Không đăng nhập được admin. Kiểm tra log riêng trong /tmp.")
            check(sql("SELECT GROUP_CONCAT(version ORDER BY installed_rank),SUM(success=0) FROM flyway_schema_history",db)=="1,2\t0","Flyway khác V1/V2")
            check(sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name IN ('users','products','orders','order_items','cart_items','inventory_movements')",db)=="6","Thiếu bảng")
            check(sql("SELECT COUNT(*) FROM orders",db)=="0","Schema có sẵn dữ liệu")
            tokens={"admin":login.json()["accessToken"]}
            for actor in ("alice","bob","warm"):
                reg=client.post("/api/auth/register",json={"email":actor+"@example.test","password":password,"fullName":actor})
                check(reg.status_code==201,"Không tạo được tài khoản thử")
                tokens[actor]=reg.json()["accessToken"]
            with read_pool(work,proc.pid) as reader:
                yield db,proc,client,tokens,password,reader
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except sp.TimeoutExpired:
                proc.kill()
                proc.wait()
        # Only this invocation's random, newly created schema and local accounts.
        sql(f"DROP DATABASE {db}; DROP USER IF EXISTS '{user}'@'localhost','{user}'@'127.0.0.1';")

def seed(db,n):
    check(n in (1000,10000,100000),"Quy mô lạ")
    sql(f"""
    SET time_zone = '+00:00';
    SET @a=(SELECT id FROM users WHERE email='alice@example.test');
    SET @b=(SELECT id FROM users WHERE email='bob@example.test');
    SET @w=(SELECT id FROM users WHERE email='warm@example.test');
    CREATE TABLE q_digits (d INT PRIMARY KEY);
    INSERT INTO q_digits VALUES (0),(1),(2),(3),(4),(5),(6),(7),(8),(9);
    CREATE TEMPORARY TABLE ids (id INT PRIMARY KEY, k INT NOT NULL);
    INSERT INTO ids SELECT x,1+MOD(x+{SEED},5) FROM
      (SELECT 1+a.d+10*b.d+100*c.d+1000*e.d+10000*f.d AS x
       FROM q_digits a CROSS JOIN q_digits b CROSS JOIN q_digits c CROSS JOIN q_digits e CROSS JOIN q_digits f) q
    WHERE x<={n} ORDER BY x;
    INSERT INTO products(id,sku,name,price,stock_quantity)
       SELECT 100+d,CONCAT('Q-',d),CONCAT('Q Item ',d),12.25,1000000 FROM q_digits WHERE d BETWEEN 1 AND 5;
    INSERT INTO inventory_movements(product_id,movement_type,quantity_change,stock_before,stock_after,reference_code)
       SELECT id,'OPENING_BALANCE',1000000,0,1000000,CONCAT('OPEN-',sku) FROM products WHERE id BETWEEN 101 AND 105;
    INSERT INTO orders(id,order_code,user_id,recipient_name,recipient_phone,shipping_address,status,total_amount,created_at,updated_at)
       SELECT id,CONCAT('ORD-Q-',LPAD(id,6,'0')),IF(id<=100,@w,IF(MOD(id+{SEED},4)=0,@a,@b)),
              'Test','0000000000','Fixture',ELT(1+MOD(FLOOR(id/4)+{SEED},4),'PENDING','CONFIRMED','SHIPPING','COMPLETED'),
              12.25*k*(k+1)/2,TIMESTAMPADD(SECOND,FLOOR((id-1)/5),'2026-01-01 00:00:00'),'2026-02-01 00:00:00'
       FROM ids ORDER BY id;
    INSERT INTO order_items(id,order_id,product_id,product_name,unit_price,quantity)
       SELECT 10*i.id+d,i.id,100+d,CONCAT('Q Item ',d),12.25,d
       FROM ids i JOIN q_digits ON d BETWEEN 1 AND k ORDER BY i.id,d;
    INSERT INTO inventory_movements(product_id,order_id,movement_type,quantity_change,stock_before,stock_after,reference_code)
       SELECT product_id,order_id,'SALE',-quantity,1000000-(rownum_1-1)*quantity,1000000-rownum_1*quantity,CONCAT('SALE-',id)
       FROM (SELECT id,order_id,product_id,quantity,ROW_NUMBER() OVER(PARTITION BY product_id ORDER BY id) rownum_1 FROM order_items) x;
    UPDATE products p JOIN (SELECT product_id,SUM(quantity) sold FROM order_items GROUP BY product_id) s
       ON p.id=s.product_id SET p.stock_quantity=1000000-s.sold;
    DROP TABLE q_digits;
    """,db)

def audit(db,n):
    counts=sql("""SELECT (SELECT COUNT(*) FROM orders),(SELECT COUNT(*) FROM order_items),
      (SELECT COUNT(*) FROM inventory_movements WHERE movement_type='SALE'),
      (SELECT COUNT(*) FROM inventory_movements WHERE movement_type='SALE_REVERSAL'),
      (SELECT SUM(quantity) FROM order_items),
      (SELECT SUM(stock_quantity) FROM products WHERE id BETWEEN 101 AND 105),
      (SELECT COUNT(*) FROM products WHERE stock_quantity<0),
      (SELECT SUM(CRC32(CONCAT_WS('|',id,user_id,status,total_amount,order_code,created_at))) FROM orders),
      (SELECT COUNT(*) FROM orders WHERE user_id=(SELECT id FROM users WHERE email='alice@example.test'))""", db)
    r=dict(zip(("orders","lines","sale","reversals","units","stock","negative","checksum","customer_orders"),map(int,counts.split())))
    check(r["orders"]==n and r["lines"]==r["sale"]==3*n and r["reversals"]==r["negative"]==0
          and r["stock"]+r["units"]==5000000 and r["customer_orders"]==(n-100)//4,"Sai dữ liệu seed")
    return r

def auth(token):
    return {"Authorization":"Bearer "+token}

def route(actor,size,page=0):
    return (ADMIN if actor=="admin" else MINE)+f"?page={page}&size={size}"

def select_counts(db):
    # Observe counters outside the timed interval. No general log, SQL text or credentials in the ZIP.
    rows=sql(f"""SELECT DIGEST_TEXT, COUNT_STAR FROM performance_schema.events_statements_summary_by_digest
                 WHERE SCHEMA_NAME='{db}' AND DIGEST_TEXT LIKE 'SELECT%'""")
    orders=users=0
    for row in rows.splitlines():
        query,count=row.rsplit("\t",1)
        query=query.lower().replace(chr(96),"")
        if re.search(r"\b(from|join)\s+(orders|order_items)\b",query):
            orders+=int(count)
        elif re.search(r"\bfrom\s+users\b",query):
            users+=int(count)
    return orders,users

def verify_page(res,expected_ids,total,size,page):
    check(res.status_code==200,"GET trả HTTP "+str(res.status_code))
    data=res.json()
    check((data["page"],data["size"],data["totalElements"],data["totalPages"])==
          (page,size,total,ceil(total/size)),"Sai phân trang")
    check([o["id"] for o in data["items"]]==expected_ids,"Sai ID hoặc thứ tự đơn")
    for o in data["items"]:
        i=o["id"]
        k=1+(i+SEED)%5
        owner=4 if i<=100 else (2 if (i+SEED)%4==0 else 3)
        check(o["userId"]==owner and o["orderCode"]==f"ORD-Q-{i:06d}" and
              o["totalAmount"]==12.25*k*(k+1)/2,"Sai chủ đơn, mã hoặc tổng")
        check([(x["id"],x["productId"],x["productName"],x["unitPrice"],x["quantity"],x["lineTotal"]) for x in o["items"]]
              ==[(10*i+j,100+j,f"Q Item {j}",12.25,j,12.25*j) for j in range(1,k+1)],"Sai dữ liệu dòng hàng")
    return hashlib.sha256(res.content).hexdigest()

def probes(db,version,client,tokens,n):
    # admin và khách có cùng giới hạn SELECT dữ liệu đơn. Các mẫu này không tính vào p95.
    rows=[]
    def probe(actor,path,ids,total,size,idx,kind):
        before=select_counts(db)
        start=time.perf_counter()
        res=client.get(path,headers=auth(tokens[actor]))
        cost=1000*(time.perf_counter()-start)
        after=select_counts(db)
        count,users=[a-b for a,b in zip(after,before)]
        digest=verify_page(res,ids,total,size,idx)
        check(count>0, "Không đọc được bộ đếm SELECT trên MySQL. Kiểm tra performance_schema.")
        if version=="B1":
            check(count<=(3 if ids else 2), "Vượt giới hạn SELECT của Q-07")
        rows.append(dict(actor=actor,kind=kind,path=path,returned=len(ids),order_selects=count,
                         user_selects=users,probe_ms=round(cost,3),body_sha256=digest))
    for actor in ("admin","alice"):
        total=n if actor=="admin" else (n-100)//4
        ids=[i for i in range(n,n-401,-1) if actor=="admin" or (i+SEED)%4==0]
        for size in (10,20,50,100):
            probe(actor,route(actor,size),ids[:size],total,size,0,"first")
        probe(actor,route(actor,100,n//100),[],total,100,n//100,"past_end")
    deep=n//100-2
    probe("admin",route("admin",100,deep),list(range(200,100,-1)),n,100,deep,"deep")
    probe("admin",ADMIN+"/search?code=Q-00025&size=100",list(range(259,249,-1)),10,100,0,"selective")
    probe("admin",ADMIN+"/search?code=MISSING&size=100",[],0,100,0,"empty")
    return rows

def auth_probes(client,tokens,password):
    values=[]
    for name in ("login","profile"):
        for attempt in range(1,4):
            t=time.perf_counter()
            if name=="login":
                r=client.post("/api/auth/login",json={"email":"alice@example.test","password":password})
            else:
                r=client.get("/api/users/me",headers=auth(tokens["alice"]))
            ms=1000*(time.perf_counter()-t)
            check(r.status_code==200,"Lỗi kiểm tra xác thực")
            values.append(dict(probe=name,attempt=attempt,duration_ms=round(ms,3)))
    return values

async def traffic(path,token,digest,clients,seconds,pid,scenario,reader=None):
    loop=asyncio.get_running_loop()
    limits=httpx.Limits(max_connections=clients,max_keepalive_connections=clients,keepalive_expiry=30)
    transport=httpx.AsyncHTTPTransport(retries=0,limits=limits)
    samples,requests=[],[]
    app=psutil.Process(pid)
    mysql, = [p for p in psutil.process_iter(['name']) if p.info['name']=='mysqld']
    mysql.cpu_percent(None)
    app.cpu_percent(None)
    psutil.cpu_percent(None)
    async with httpx.AsyncClient(base_url=HOST,headers=auth(token),transport=transport,
                                 timeout=None,trust_env=False,follow_redirects=False) as http:
        start=loop.time()
        stop=start+seconds

        async def worker():
            while loop.time()<stop:
                t=loop.time()
                status=amount=0
                error=""
                try:
                    result=await asyncio.wait_for(http.get(path),TIMEOUT)
                    end=loop.time()
                    status=result.status_code
                    amount=len(result.content)
                    if status==200:
                        outcome="ok" if hashlib.sha256(result.content).hexdigest()==digest else "invalid_json"
                    else:
                        outcome="http_"+str(status)
                        try:
                            code=result.json().get("code","")
                            error=code if re.fullmatch("[A-Z0-9_]+",str(code)) else ""
                        except (ValueError,AttributeError):
                            pass
                except (asyncio.TimeoutError,httpx.TimeoutException):
                    end=loop.time()
                    outcome="timeout"
                except httpx.HTTPError as exc:
                    end=loop.time()
                    outcome="transport"
                    error=type(exc).__name__
                requests.append(dict(request_id=len(requests)+1,t_start_ms=round((t-start)*1000,3),
                    duration_ms=round((end-t)*1000,3),scenario=scenario,route=path,kind="GET",status=status,
                    error_code=error,outcome=outcome,order_id="",bytes=amount))

        async def monitor():
            while loop.time()<stop:
                tick=loop.time()
                busy,waiting=await asyncio.to_thread(pool_sample,reader) if reader else ('','')
                samples.append(dict(t_ms=round((loop.time()-start)*1000),cpu_pct=psutil.cpu_percent(None),
                    jvm_cpu_pct=app.cpu_percent(None),jvm_rss_bytes=app.memory_info().rss,
                    busy_connections=busy,waiting_connections=waiting,mysql_cpu_pct=mysql.cpu_percent(None),active_writes=0))
                await asyncio.sleep(max(0,min(tick+1,stop)-loop.time()))
        await asyncio.wait_for(asyncio.gather(monitor(),*(worker() for _ in range(clients))),seconds+30)
    return requests,samples

def percentile(data,p):
    return sorted(data)[ceil(len(data)*p)-1] if data else None

def summarize(rows,samples,seconds):
    ok=[r for r in rows if r["outcome"]=="ok"]
    counts=Counter(r["outcome"] for r in rows)
    summary=[]
    for group,subset in [("all",rows),("success",ok)]:
        values=[x["duration_ms"] for x in subset]
        summary.append(dict(group=group,route=rows[0]["route"],n=len(values),seconds=seconds,
            p50_ms=percentile(values,.50),p95_ms=percentile(values,.95),p99_ms=percentile(values,.99),
            success_rps=round(len(ok)/seconds,3),error_count=len(rows)-len(ok),timeouts=counts["timeout"],
            http5xx=sum(r["status"]>=500 for r in rows),transport=counts["transport"],
            bad_json=counts["invalid_json"],error_pct=round(100*(1-len(ok)/len(rows)),4),
            timeout_pct=round(100*counts["timeout"]/len(rows),4),
            cpu_pct=round(mean(s["cpu_pct"] for s in samples[1:] or samples),2),
            jvm_cpu_pct=round(mean(s["jvm_cpu_pct"] for s in samples[1:] or samples),2)))
    return summary

def optional_file(path):
    p=Path(path)
    return p.read_text().strip() if p.is_file() else None

def environment(work):
    code=Path(__file__).read_bytes()
    cpu=next((r.split(":",1)[1].strip() for r in Path("/proc/cpuinfo").read_text().splitlines()
              if r.startswith("model name")),"unknown")
    return dict(json.loads((work/"build.json").read_text()),platform=platform.platform(),
        cpu_model=cpu,logical_cpus=os.cpu_count(),cpu_limit=optional_file("/sys/fs/cgroup/cpu.max"),
        ram_bytes=psutil.virtual_memory().total,ram_limit=optional_file("/sys/fs/cgroup/memory.max"),
        java=sp.check_output(["java","--version"],text=True).splitlines()[0],python=sys.version.split()[0],
        httpx=httpx.__version__,psutil=psutil.__version__,load_tool="httpx asyncio, closed loop",
        runner_sha=sp.check_output(["git","hash-object",str(Path(__file__))],text=True).strip(),
        runner_sha_kind="git blob",runner_sha256=hashlib.sha256(code).hexdigest(),
        jvm=JVM,hikari_pool=POOL,http_timeout_s=TIMEOUT,api_port=PORT,mysql_port=3306,seed=SEED,
        row_distribution="100 warm-up, then Alice 1/4 and Bob 3/4. 1 to 5 lines. Q-1 to Q-5.")

def run_one(work,out,env,name,case,version,repeat,pilot):
    n,actor,size=case
    clients,warm_s,measure_s=(5,3,5) if pilot else (20,30,60)
    folder=out/version/name/str(repeat)
    if (folder/"done.json").exists():
        old=json.loads((folder/"metadata.json").read_text())
        check(old["runner_sha256"]==env["runner_sha256"] and old["run_id"]==out.name,"Khác runner hoặc phiên")
        print("Đã lưu",version,name,repeat,flush=True)
        return
    check(not folder.exists(),"Có lượt dở dang. Giữ file cũ và chạy lại cả cặp ở phiên mới.")
    folder.mkdir(parents=True)
    print(f"{version} | {name} | lượt {repeat} | {n:,} đơn | {clients} client",flush=True)
    path=route(actor,size)
    with server(work/(version+".jar"),work) as (db,proc,client,tokens,password,reader):
        seed(db,n)
        before=audit(db,n)
        checks=probes(db,version,client,tokens,n)
        write_csv(folder/"probes.csv",checks)
        write_csv(folder/"auth.csv",auth_probes(client,tokens,password))
        digest=next(x["body_sha256"] for x in checks if x["path"]==path)
        # 100 oldest rows belong to a separate warm-up account.
        wp=route("warm",100) if actor=="alice" else route("admin",100,n//100-1)
        warm_token=tokens["warm" if actor=="alice" else "admin"]
        warm_page=client.get(wp,headers=auth(warm_token))
        wd=verify_page(warm_page,list(range(100,0,-1)),100 if actor=="alice" else n,100,
                       0 if actor=="alice" else n//100-1)
        warm_rows,_=asyncio.run(traffic(wp,warm_token,wd,clients,warm_s,proc.pid,name+"-warmup"))
        check(warm_rows and all(v["outcome"]=="ok" for v in warm_rows),"Làm nóng lỗi")
        check(sql("SELECT @@global.general_log")=="0","Phải tắt general_log trước khi đo")
        check(client.get(path,headers=auth(tokens[actor])).status_code==200,"Kiểm tra token thất bại")
        meta=dict(env,run_id=out.name,app_sha=env["commits"][version],version=version,scenario=name,
                  repeat=repeat,started_at_utc=datetime.now(timezone.utc).isoformat(),orders=n,route=path,
                  clients=clients,http_pool=clients,warmup_seconds=warm_s,measure_seconds=measure_s,
                  warmup_excluded=len(warm_rows),pilot=pilot)
        write_json(folder/"metadata.json",meta)
        plan=explain(db) if version=='B1' else None
        initial=sql_stats(db)
        rows,samples=asyncio.run(traffic(path,tokens[actor],digest,clients,measure_s,proc.pid,name,reader))
        delta=sql_delta(db,initial)
        if plan:
            write_json(folder/'explain.json',dict(before=plan,after=explain(db),actual=explain(db,'ANALYZE')))
        write_csv(folder/'sql.csv',delta)
        print('  Dòng quét/truy vấn', [x['rows_per_call'] for x in delta],
              '| CPU mysqld (%)', round(mean(x['mysql_cpu_pct'] for x in samples[1:]),1),
              '| Hikari bận/chờ (trung vị)',median(x['busy_connections'] for x in samples),
              median(x['waiting_connections'] for x in samples),flush=True)
        write_csv(folder/"requests.csv",rows)
        write_csv(folder/"samples.csv",samples)
        sums=summarize(rows,samples,measure_s)
        write_csv(folder/"summary.csv",sums)
        after=audit(db,n)
        valid=before==after and not sums[1]["bad_json"] and sums[1]["n"]>0
        report=dict(before=before,after=after,audit_valid=valid,
                    reason="ok" if valid else "dataset changed, incorrect JSON or no valid samples",
                    outcomes=dict(Counter(v["outcome"] for v in rows)))
        write_json(folder/"audit.json",report)
        (folder/"notes.md").write_text(
            f"# {name} · {version} · lượt {repeat}\n\nGET {path} với {clients} client, {warm_s} giây làm nóng, "
            f"{measure_s} giây đo. Mỗi client gửi tiếp sau khi nhận phản hồi, không retry. "
            "CPU máy và JVM tính theo %, RSS tính theo byte. Dùng JMX để lấy số kết nối bận và luồng chờ. "
            "CPU MySQL và JVM theo % của một lõi. Đã tách probes.csv và auth.csv khỏi tải. "
            "Log máy chủ chỉ lưu trong phiên tạm.\n",encoding="utf-8")
        check(valid,"Đối soát thất bại, xem audit.json")
        if pilot:
            check(sums[1]["error_count"]==0,"Pilot có lỗi HTTP hoặc timeout")
    result=dict(version=version,case=name,repeat=repeat,sha=meta["app_sha"],checksum=before["checksum"],
                probes=[x["body_sha256"] for x in checks],**sums[1])
    write_json(folder/"done.json",result)
    print("  n thành công",result["n"],"p95 (ms)",result["p95_ms"],
          "lỗi",result["error_count"],"RPS",result["success_rps"],flush=True)

def compare(out,name,reps):
    by={"A":[],"B1":[]}
    for r in range(4,4+reps):
        for v in by:
            record=json.loads((out/v/name/str(r)/"done.json").read_text())
            by[v].append(record)
        a,b=by["A"][-1],by["B1"][-1]
        check(a["checksum"]==b["checksum"] and a["probes"]==b["probes"],"A và B1 khác dữ liệu hoặc JSON")
    line={"scenario":name,"pairs":reps}
    for v,records in by.items():
        p=[x["p95_ms"] for x in records]
        line.update({v+"_p95_ms":median(p),v+"_min":min(p),v+"_max":max(p),
                     v+"_success_n":sum(x["n"] for x in records),
                     v+"_errors":sum(x["error_count"] for x in records),
                     v+"_timeouts":sum(x["timeouts"] for x in records),
                     v+"_median_rps":median(x["success_rps"] for x in records),
                     v+"_median_p99":median(x["p99_ms"] for x in records),
                     v+"_cpu_pct":median(x["cpu_pct"] for x in records)})
    a,b=line["A_p95_ms"],line["B1_p95_ms"]
    line["drop_pct"]=round(100*(a-b)/a,3) if a else None
    if name==MAIN:
        line["target_30pct"]=bool(a and 100*(a-b)/a>=30)
    else:
        line["target_30pct"]=""
    return line


import select
JAVA_SOURCE = """import com.sun.tools.attach.VirtualMachine;
import javax.management.*;
import javax.management.remote.*;
public class PoolReader {
    public static void main(String[] args) throws Exception {
        VirtualMachine vm = VirtualMachine.attach(args[0]);
        String url;
        try { url = vm.startLocalManagementAgent(); } finally { vm.detach(); }
        try (JMXConnector conn = JMXConnectorFactory.connect(new JMXServiceURL(url))) {
            var server = conn.getMBeanServerConnection();
            var pool = new ObjectName("com.zaxxer.hikari:type=Pool (Q8Pool)");
            var input = new java.io.BufferedReader(new java.io.InputStreamReader(System.in));
            while (input.readLine() != null) {
                System.out.println(server.getAttribute(pool,"ActiveConnections") + " " +
                                   server.getAttribute(pool,"ThreadsAwaitingConnection"));
            }
        }
    }
}
"""

def pool_sample(reader):
    reader.stdin.write('read\n')
    reader.stdin.flush()
    check(select.select([reader.stdout],[],[],8)[0], 'JMX timeout')
    busy,waiting=map(int,reader.stdout.readline().split())
    check(0<=busy<=POOL and waiting>=0, 'Hikari sample out of range')
    return busy,waiting

@contextmanager
def read_pool(work,pid):
    with sp.Popen(['java','--add-modules','jdk.attach','-cp',str(work),'PoolReader',str(pid)],
                  stdin=sp.PIPE,stdout=sp.PIPE,text=True) as p:
        try:
            pool_sample(p)
            yield p
        finally:
            p.stdin.close()
            try:
                p.wait(timeout=5)
            except sp.TimeoutExpired:
                p.kill()
                p.wait()

def sql_stats(db):
    data=sql(f"""SELECT DIGEST, DIGEST_TEXT, COUNT_STAR, SUM_ROWS_EXAMINED, SUM_SORT_ROWS, SUM_TIMER_WAIT
        FROM performance_schema.events_statements_summary_by_digest
        WHERE SCHEMA_NAME='{db}' AND DIGEST_TEXT LIKE 'SELECT%'""")
    result={}
    for line in data.splitlines():
        key,query,*counts=line.split('\t')
        if re.search(r'\b(from|join)\s+(orders|order_items)\b',query.lower().replace(chr(96),'')):
            result[key]=(query,list(map(int,counts)))
    return result

def sql_delta(db,initial):
    rows=[]
    for key,(query,counts) in sql_stats(db).items():
        prev=initial[key][1] if key in initial else [0]*4
        calls,examined,sorted_rows,ticks=[v-u for u,v in zip(prev,counts)]
        if calls>0:
            rows.append(dict(digest=key,normalized_sql=query,calls=calls,rows_examined=examined,
                rows_per_call=round(examined/calls,3),sort_rows=sorted_rows,ms_per_call=round(ticks/calls/1e9,3)))
    return rows

def explain(db,mode="FORMAT=TRADITIONAL"):
    return sql(f"""EXPLAIN {mode}
        SELECT o.id,o.order_code,o.user_id,o.recipient_name,o.recipient_phone,o.shipping_address,
            o.status,o.total_amount,o.created_at,o.updated_at,i.id AS item_id,i.product_id,
            i.product_name,i.unit_price,i.quantity
        FROM orders o JOIN (SELECT id FROM orders WHERE user_id=2
            ORDER BY created_at DESC,id DESC LIMIT 100 OFFSET 0) selected ON selected.id=o.id
        LEFT JOIN order_items i ON i.order_id=o.id WHERE o.user_id=2
        ORDER BY o.created_at DESC,o.id DESC,i.id ASC""",db).splitlines()


def main():
    work,parent,out=map(Path,sys.argv[1:])
    check(work.parent==Path('/tmp') and parent.parent==out.parent==Path('/kaggle/working/phase2/results'),'Kaggle only')
    name='me100-100000'
    ref=json.loads((parent/'environment.json').read_text())
    env=environment(work)
    check(all(env[k]==v for k,v in ref.items() if k not in ('runner_sha','runner_sha256')), 'Environment changed')
    check(hashlib.sha256((parent/'runner.py').read_bytes()).hexdigest()==ref['runner_sha256'], 'Parent runner changed')
    control=json.loads((parent/'A'/name/'1'/'done.json').read_text())
    for v in ('A','B1'):
        for i in (1,2,3):
            prev=json.loads((parent/v/name/str(i)/'done.json').read_text())
            check(prev['sha']==env['commits'][v] and prev['checksum']==control['checksum'] and prev['probes']==control['probes'],'Original samples differ')
    JVM.extend(['-Dspring.datasource.hikari.register-mbeans=true','-Dspring.datasource.hikari.pool-name=Q8Pool'])
    env.update(parent_run=parent.name,parent_runner_sha256=ref['runner_sha256'],jvm=JVM,
               observer='Hikari JMX, mysqld CPU, MySQL digest deltas, B1 EXPLAIN',repeats=[4,5])
    write_json(out/'environment.json',env)
    (work/'PoolReader.java').write_text(JAVA_SOURCE)
    sp.run(['javac','--add-modules','jdk.attach','PoolReader.java'],cwd=work,check=True)
    for rep,v in [(4,'B1'),(4,'A'),(5,'A'),(5,'B1')]:
        run_one(work,out,env,name,CASES[name],v,rep,False)
        item=json.loads((out/v/name/str(rep)/'done.json').read_text())
        check(item['checksum']==control['checksum'] and item['probes']==control['probes'],'Data or JSON differ from parent')
    write_csv(out/'comparison.csv',[compare(out,name,2)])

if __name__=='__main__':
    main()
