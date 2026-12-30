"""Disposable, local mixed-load benchmark. Creates its own MySQL; never uses an existing database."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
import importlib.util
import json
import math
import os
from pathlib import Path
import secrets
import select
import shutil
import signal
import socket
import ssl
import statistics
import subprocess
import sys
import tempfile
import threading
import time

LABS=Path(__file__).resolve().parent
SDK=LABS.parents[1]
CLI=SDK/"moraine"
PY=[sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null"]
OK={200,201}

def run(args,cwd=None,env=None,timeout=120):
    return subprocess.run(args,cwd=cwd,env=env,check=True,capture_output=True,text=True,timeout=timeout).stdout

def fixture_module():
    spec=importlib.util.spec_from_file_location("isolated_oracle",SDK/"examples/mysql-records/fixture.py")
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    return fixture

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));return s.getsockname()[1]

def certs(root):
    ca,ca_key,key,csr,cert=[root/name for name in ("ca.pem","ca-key.pem","key.pem","cert.csr","cert.pem")]
    run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=Moraine lab CA",
         "-addext","basicConstraints=critical,CA:TRUE","-keyout",ca_key,"-out",ca])
    run(["openssl","req","-newkey","rsa:2048","-nodes","-subj","/CN=localhost","-keyout",key,"-out",csr])
    ext=root/"ext.cnf";ext.write_text("subjectAltName=DNS:localhost\nbasicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n")
    run(["openssl","x509","-req","-in",csr,"-CA",ca,"-CAkey",ca_key,"-CAcreateserial","-out",cert,"-days","1","-extfile",ext])
    key.chmod(0o600);return ca,cert,key

def cpu_seconds(value):
    days=0
    if "-" in value:
        day,value=value.split("-",1);days=int(day)
    seconds=0.0
    for part in value.split(":"):
        seconds=seconds*60+float(part)
    return round(days*86400+seconds,2)

def process_rows():
    out=run(["ps","-axo","pid=,ppid=,rss=,%cpu=,time=,lstart="],env=dict(os.environ,LC_ALL="C"),timeout=5)
    rows={}
    for line in out.splitlines():
        try:
            pid,ppid,rss,cpu,total,start=line.split(None,5)
            rows[int(pid)]=(int(ppid),int(rss),float(cpu),cpu_seconds(total),start)
        except (ValueError,TypeError):continue
    return rows

def tree(rows,root):
    ids={root}
    while True:
        children={pid for pid,row in rows.items() if row[0] in ids}
        if children<=ids:return {pid:rows[pid] for pid in ids if pid in rows}
        ids|=children

@contextmanager
def service(project,config,tls=None):
    if tls:
        ca,cert,key=tls;port=free_port()
        argv=[CLI,"web","serve","--project",project,"--config",config,"--cert",cert,"--key",key,
              "--ca",ca,"--hostname","localhost","--port",str(port)]
        context=ssl.create_default_context(cafile=str(ca))
    else:
        argv=[project/".moraine"/project.name,config];context=None;port=None
    with subprocess.Popen(argv,cwd=project,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,start_new_session=True,
                          env={**os.environ,"MORAINE_WORKER_METRICS":"1"}) as proc:
        logs=[0,0,0,{}];thread=None
        try:
            if not select.select([proc.stdout],[],[],120)[0]:raise RuntimeError("service startup timeout")
            line=proc.stdout.readline().strip()
            if tls:
                if not line.startswith(b"HTTPS ready:"):raise RuntimeError("TLS service failed to start")
            else:
                if not line.isdigit():raise RuntimeError("native service failed to start")
                port=int(line)
            # Keep log sink flowing, without retaining request bodies or logs.
            def drain():
                for line in proc.stdout:
                    logs[0]+=1
                    try:row=json.loads(line)
                    except (ValueError,UnicodeError):continue
                    if isinstance(row,dict) and set(row)=={"metric","count","errors","elapsed_us"}:
                        rec=logs[3].setdefault(row["metric"],{"observed_events":0,"count":0,"errors":0,"elapsed_us":0})
                        rec["observed_events"]+=1
                        for key in ("count","errors","elapsed_us"):rec[key]+=row[key]
            thread=threading.Thread(target=drain,daemon=True);thread.start()
            yield proc,port,context,logs
        finally:
            # Snapshot exact currently owned identities; process start time
            # avoids conflating a later unrelated PID reuse with a leak.
            snapshot_ok=True
            try:owned_at_stop=tree(process_rows(),proc.pid)
            except (OSError,subprocess.SubprocessError,ValueError):
                owned_at_stop={};snapshot_ok=False
            if proc.poll() is None:proc.terminate()
            try:code=proc.wait(timeout=25)
            except subprocess.TimeoutExpired:
                # Child groups belong only to our launch tree. Fail closed
                # instead of leaving our temporary benchmark workers running.
                try:owned=tree(process_rows(),proc.pid)
                except (OSError,subprocess.SubprocessError,ValueError):owned={}
                for pid in reversed(list(owned)):
                    if pid==proc.pid:continue
                    try:
                        if os.getpgid(pid)==pid:os.killpg(pid,signal.SIGTERM)
                        else:os.kill(pid,signal.SIGTERM)
                    except ProcessLookupError:pass
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL);proc.wait(timeout=5)
                raise RuntimeError("service required forced cleanup")
            if thread:thread.join(timeout=5)
            if code:raise RuntimeError(f"service exited with code {code}; inspect private config/startup prerequisites")
            if not snapshot_ok:raise RuntimeError("service stopped but process identity snapshot failed")
            until=time.monotonic()+2
            while True:
                remaining=process_rows()
                survivors=[pid for pid,row in owned_at_stop.items()
                           if pid in remaining and remaining[pid][4]==row[4]]
                if not survivors or time.monotonic()>=until:break
                time.sleep(.05)
            logs[1]=len(owned_at_stop);logs[2]=len(survivors)
            if survivors:raise RuntimeError("owned process identity remained after shutdown")
            # The exact loopback port must be closed after our service stopped.
            if port is not None:
                try:
                    with socket.create_connection(("127.0.0.1",port),timeout=.3):
                        raise RuntimeError("service port remained open")
                except ConnectionRefusedError:pass

def request(port,context,method,path,token=None,payload=None):
    conn=(http.client.HTTPSConnection("localhost",port,context=context,timeout=5)
          if context else http.client.HTTPConnection("127.0.0.1",port,timeout=5))
    try:
        headers={"Connection":"close"}
        if token:headers["Authorization"]="Bearer "+token
        body=None if payload is None else json.dumps(payload,ensure_ascii=False).encode()
        if body is not None:headers["Content-Type"]="application/json"
        conn.request(method,path,body=body,headers=headers)
        reply=conn.getresponse();raw=reply.read(262145)
        if len(raw)>262144:return "oversized_response",None
        try:value=json.loads(raw)
        except (ValueError,UnicodeError):value=None
        if reply.status in OK and not isinstance(value,(dict,list)):return "invalid_json",None
        return str(reply.status),value
    except (OSError,http.client.HTTPException):return "transport_error",None
    finally:conn.close()

def seed(db,project,lab,schema,user,password,rows,writes):
    db.query(f"CREATE DATABASE {schema} CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;"
             f"CREATE USER '{user}'@'localhost' IDENTIFIED BY '{password}';"
             f"GRANT SELECT,INSERT,UPDATE,DELETE ON {schema}.* TO '{user}'@'localhost';"
             f"USE {schema};"+(project/"schema.sql").read_text())
    if lab=="tickets":
        db.query(f"INSERT INTO {schema}.support_queues VALUES "+",".join(f"({i},'Queue {i}')" for i in range(1,21)))
        seed_rows=[f"({i},{(i%20)+1},'Ticket {i:05d}',{1 if i<=writes else 1+i%3},{1+i%5})" for i in range(1,rows+1)]
        table="support_tickets"
    else:
        # Seed an actual debit ledger, with starting balance consistent with
        # the sum of pre-existing expenses; not just empty sample tables.
        totals=[0]*41;seed_rows=[]
        for i in range(1,rows+1):
            k=1+i%40;amount=1+i%250;totals[k]+=amount
            seed_rows.append(f"({i},{k},'Expense {i:05d}',{amount})")
        db.query(f"INSERT INTO {schema}.project_budgets VALUES "+
                 ",".join(f"({i},'Budget {i}',{1000000-totals[i]})" for i in range(1,41)))
        table="project_expenses"
    for i in range(0,len(seed_rows),200):
        db.query(f"INSERT INTO {schema}.{table} VALUES "+",".join(seed_rows[i:i+200]))

def workload(lab,rows,total):
    n=0
    for i in range(total):
        if i%5==0:
            n+=1
            if lab=="tickets":yield ("PUT",f"/tickets/{n}",{"from":1,"to":2},200,n,0)
            else:yield ("POST","/expenses",dict(id=100000+n,budget_id=1+n%40,title=f"Load expense {n}",amount=1+n%50),201,n,1+n%50)
        elif lab=="tickets":
            k=1+(i*97)%rows
            paths=[f"/tickets/{k}",f"/tickets?page={1+(i*13)%(rows//10)}&limit=10",
                   f"/tickets/open?queue_id={1+i%20}&min_priority=2&limit=10&offset=0",
                   f"/queues/tickets/{1+i%20}"]
            yield ("GET",paths[i%4],None,200,0,0)
        else:
            k=1+(i*97)%rows
            paths=[f"/expenses/{k}",f"/expenses?page={1+(i*13)%(rows//10)}&limit=10",
                   f"/budgets/stats/{1+i%40}",f"/budgets/expenses/{1+i%40}"]
            yield ("GET",paths[i%4],None,200,0,0)

def sample(db,user,pid):
    rows=process_rows()
    if pid not in rows or db.proc.pid not in rows:raise RuntimeError("unable to sample owned service/database process")
    branch=tree(rows,pid);database=rows[db.proc.pid]
    connections=int(db.query(f"SELECT COUNT(*) FROM information_schema.processlist WHERE USER='{user}'"))
    return dict(service_processes=len(branch),service_rss_kib=sum(row[1] for row in branch.values()),
                service_cpu_percent=round(sum(row[2] for row in branch.values()),2),
                mysql_rss_kib=database[1],mysql_cpu_percent=database[2],
                mysql_cpu_seconds_total=database[3],
                lab_connections=connections)

def summarize_samples(before,after,samples):
    fields=list(before)
    def peak(name):return max([v[name] for v in samples],default=before[name])
    def median(name):return round(statistics.median([v[name] for v in samples]),2) if samples else None
    return dict(before=before,after=after,peak={f:peak(f) for f in fields},
                median={f:median(f) for f in fields},sample_count=len(samples),
                mysql_cpu_seconds_delta=round(after["mysql_cpu_seconds_total"]-before["mysql_cpu_seconds_total"],2))

def percentile(values,q):
    if not values:return None
    values=sorted(values)
    return round(values[math.ceil(len(values)*q)-1],3)

def load(project,lab,schema,user,db,config,secret,tls,duration,rate,rows,batch):
    plans=list(workload(lab,rows,duration*rate));counts=Counter();latencies=[];read=[];write=[]
    written=[];samples=[];stop=threading.Event()
    with service(project,config,tls) as (proc,port,context,logs):
        def req(method,path,token=None,payload=None):return request(port,context,method,path,token,payload)
        status,body=req("POST","/auth/login",secret,{})
        if status!="200":raise RuntimeError("lab login failed")
        token=body["token"]
        if req("GET","/ready")[0]!="200":raise RuntimeError("seeded lab readiness failed")
        time.sleep(1.1)
        before=sample(db,user,proc.pid)
        if before["lab_connections"]!=0:raise RuntimeError("unexpected parent database connection")
        sample_errors=[]
        def sampler():
            while not stop.wait(1):
                try:samples.append(sample(db,user,proc.pid))
                except (OSError,RuntimeError,subprocess.SubprocessError,ValueError) as exc:
                    sample_errors.append(type(exc).__name__)
        thread=threading.Thread(target=sampler,daemon=True);thread.start()
        start=time.perf_counter()
        def one(plan,scheduled):
            method,path,payload,expected,id,amount=plan
            status,_=req(method,path,token,payload)
            return status,(time.perf_counter()-scheduled)*1000,method,expected,id,amount
        # In smooth mode batch=1. In burst mode up to eight arrivals share a
        # timestamp, each group spaced by batch/rate; load and pool stay bounded.
        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures=[]
                for i,plan in enumerate(plans):
                    scheduled=start+(i//batch)*batch/rate
                    wait=scheduled-time.perf_counter()
                    if wait>0:time.sleep(wait)
                    if len(futures)>=64 and not futures[-64].done():
                        raise RuntimeError("client fell behind by 64 requests")
                    futures.append(pool.submit(one,plan,scheduled))
                for f in futures:
                    status,ms,method,expected,id,amount=f.result()
                    counts[status]+=1
                    if status==str(expected):
                        latencies.append(ms);(read if method=="GET" else write).append(ms)
                        if id:written.append((id,amount))
                    elif status not in ("429","503"):raise RuntimeError("unexpected benchmark status "+status)
            elapsed=time.perf_counter()-start
        finally:
            stop.set();thread.join(timeout=10)
        if sample_errors:raise RuntimeError("resource sampler failed: "+str(sample_errors))
        until=time.monotonic()+5
        while time.monotonic()<until:
            after=sample(db,user,proc.pid)
            if after["lab_connections"]==0:break
            time.sleep(.05)
        if after["lab_connections"]!=0:raise RuntimeError("database connection remained after workload")
        if req("GET","/ready")[0]!="200":raise RuntimeError("readiness did not recover")
        # Wait for ready probe's own worker before process shutdown.
        time.sleep(.15)
        if lab=="tickets":
            # Only the planned write row ids were initialized to open.
            result=db.query(f"SELECT COUNT(*) FROM {schema}.support_tickets WHERE id<={sum(1 for p in plans if p[4])} AND status=2")
            if int(result)!=len(written):raise RuntimeError("confirmed transitions differ from committed rows")
        else:
            result=db.query(f"SELECT COUNT(*),COALESCE(SUM(amount),0) FROM {schema}.project_expenses WHERE id>100000")
            if tuple(map(int,result.decode().split()))!=(len(written),sum(a for _,a in written)):
                raise RuntimeError("confirmed expenses differ from committed ledger")
            result=db.query(f"SELECT SUM(balance)+(SELECT SUM(amount) FROM {schema}.project_expenses) FROM {schema}.project_budgets")
            if int(result)!=40000000:raise RuntimeError("ledger balance+expenses conservation invariant failed")
        report=dict(lab=lab,rows=rows,target_rate=rate,duration_s=duration,burst_batch=batch,
                    client_concurrency=8,attempted=len(plans),statuses=dict(sorted(counts.items())),
                    actual_elapsed_s=round(elapsed,3),actual_attempts_s=round(len(plans)/elapsed,2),
                    actual_success_s=round(len(latencies)/elapsed,2),success=len(latencies),
                    read_success=len(read),write_success=len(write),confirmed_writes=len(written),
                    latency_ms={kind:{f"p{int(q*100)}":percentile(data,q) for q in (.5,.95,.99)}
                                for kind,data in [("all",latencies),("read",read),("write",write)]},
                    resources=summarize_samples(before,after,samples),observed_log_lines=logs[0])
    if int(db.query(f"SELECT COUNT(*) FROM information_schema.processlist WHERE USER='{user}'")):
        raise RuntimeError("connection remained after service shutdown")
    report["observed_log_lines"]=logs[0]
    report["shutdown_process_identities_checked"]=logs[1]
    report["shutdown_survivors"]=logs[2]
    report["observed_stage_metrics"]=logs[3]
    report["stage_metrics_scope"]="best-effort startup/health/readiness/load/shutdown; not a complete audit log"
    if not logs[3].get("worker_total",{}).get("count"):
        raise RuntimeError("no worker diagnostics observed")
    return report

def enforce_budget(report,strict,max_p95,max_rss=None,max_p99=None):
    if max_p99 is not None:
        tail=report["latency_ms"]["all"]["p99"]
        if tail is None or tail>max_p99:raise RuntimeError("p99 budget exceeded")
    if max_rss is not None and (not report["resources"]["sample_count"] or
            report["resources"]["peak"]["service_rss_kib"] > max_rss*1024):
        raise RuntimeError("service RSS budget exceeded or no samples")
    if strict and "resources" in report:
        if report["resources"]["peak"]["lab_connections"] > report["workers"]:
            raise RuntimeError("database connection budget exceeded")
        if report["worker_reuse"] and not report["observed_stage_metrics"].get("worker_reuse",{}).get("count"):
            raise RuntimeError("no worker reuse observed")
    if strict and (report["success"]!=report["attempted"] or report["shutdown_survivors"]):
        raise RuntimeError("strict workload requires all requests and clean shutdown")
    p95=report["latency_ms"]["all"]["p95"]
    if max_p95 is not None and (p95 is None or p95>max_p95):
        raise RuntimeError("p95 budget exceeded or no successful request")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lab",choices=("tickets","budget","both"),default="both")
    p.add_argument("--max-rss-mib",type=int,help="sampled service tree RSS ceiling in MiB")
    p.add_argument("--max-p99-ms",type=int)
    p.add_argument("--strict",action="store_true",help="fail on any rejected request or shutdown survivor")
    p.add_argument("--max-p95-ms",type=int,help="also fail when successful request p95 exceeds this budget")
    p.add_argument("--workers",choices=("4","8","both"),default="both")
    p.add_argument("--duration",type=int,default=60,help="seconds per phase (60–3600)")
    p.add_argument("--rate",type=int,default=48,help="planned attempts/s (1–48)")
    p.add_argument("--rows",type=int,default=3000,help="seed rows per independent schema (2000–5000)")
    p.add_argument("--batch",type=int,default=1,help="arrival group size (1 smooth, up to 8 burst)")
    args=p.parse_args()
    if args.max_rss_mib is not None and args.max_rss_mib<=0:p.error("RSS budget must be positive")
    if args.max_p95_ms is not None and args.max_p95_ms<=0:p.error("p95 budget must be positive")
    if not 60<=args.duration<=3600 or not 1<=args.rate<=48 or not 2000<=args.rows<=5000 or not 1<=args.batch<=8:
        p.error("duration 60–3600, rate 1–48, rows 2000–5000, batch 1–8")
    if args.lab!="budget" and (args.duration*args.rate+4)//5>args.rows:
        p.error("increase --rows to cover unique ticket writes")
    if os.getuid()==0:p.error("run as an ordinary user in a disposable environment")
    fixture=fixture_module()
    if not fixture.installed() or not shutil.which("nginx") or not shutil.which("openssl"):
        p.error("actual Oracle MySQL 8, Nginx TLS and OpenSSL required")
    labs=("tickets","budget") if args.lab=="both" else (args.lab,)
    limits=(4,8) if args.workers=="both" else (int(args.workers),)
    reports=[]
    with tempfile.TemporaryDirectory(prefix="mor-sustained-",dir="/tmp") as folder,fixture.running() as db:
        root=Path(folder).resolve();tls=certs(root)
        for lab in labs:
            for worker in limits:
                # One freshly generated project and isolated schema per phase.
                work=root/f"{lab}{worker}";work.mkdir(mode=0o700);project=work/lab
                run([*PY,LABS/"create.py",lab,project,"--workers",str(worker)])
                start=time.perf_counter()
                run([CLI,"project","build","--project",project,"--locked"])
                build_ms=round(1000*(time.perf_counter()-start),2)
                schema=f"bench_{lab}_{worker}";user=f"bench_{lab}_{worker}";password=secrets.token_hex(32)
                writes=sum(1 for i in range(args.duration*args.rate) if i%5==0)
                seed(db,project,lab,schema,user,password,args.rows,writes)
                issue=json.loads(run([CLI,"web","account-token","--id","1","--role","admin"]))
                config=work/"config.json";config.touch(mode=0o600)
                config.write_text(json.dumps(dict(socket=str(db.sock),user=user,password=password,schema=schema,
                                                  accounts=[issue["account"]])))
                report=load(project,lab,schema,user,db,config,issue["login_token"],
                            tls if lab=="budget" else None,args.duration,args.rate,args.rows,args.batch)
                report["workers"]=worker;report["transport"]="HTTPS" if lab=="budget" else "HTTP"
                report["worker_reuse"]=os.getenv("MORAINE_WORKER_REUSE")=="1"
                report["queue"]=os.getenv("MORAINE_WORKER_QUEUE")=="1"
                report["build_ms"]=build_ms
                print(json.dumps(report,ensure_ascii=False,sort_keys=True),flush=True)
                enforce_budget(report,args.strict,args.max_p95_ms,args.max_rss_mib,args.max_p99_ms)
                reports.append(report)
    return 0

if __name__=="__main__":
    try:raise SystemExit(main())
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print("sustained benchmark failed: "+str(exc),file=sys.stderr);raise SystemExit(1)
