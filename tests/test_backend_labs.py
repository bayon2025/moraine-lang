"""Installed-SDK labs: new state machine and budget ledger on real Oracle MySQL."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import ssl
import socket
import subprocess
import sys
import tempfile
import time
import unittest

from moraine_orm import validate
from moraine_web import ROOT, request, server
import test_deploy as deploy
from test_mysql import fixture


class LabContracts(unittest.TestCase):
    def test_compare_set_schema_validation(self):
        models=ROOT/"examples/backend-labs/tickets.json"
        source=json.loads(models.read_text())
        self.assertEqual(validate(source)["Ticket"]["compare_set"],"status")
        for invalid in ("id","title","queue_id","missing",["status"]):
            doc=json.loads(models.read_text());doc["models"][1]["compare_set"]=invalid
            with self.subTest(invalid=invalid),self.assertRaisesRegex(ValueError,"compare_set"):
                validate(doc)

    def test_sustained_deterministic_mixed_workload_contract(self):
        spec=importlib.util.spec_from_file_location("sustained_lab",ROOT/"examples/backend-labs/sustained.py")
        load=importlib.util.module_from_spec(spec);spec.loader.exec_module(load)
        for lab in ("tickets","budget"):
            plans=list(load.workload(lab,3000,2880))
            writes=[p for p in plans if p[0]!="GET"]
            self.assertEqual((len(plans),len(writes)),(2880,576))
            self.assertEqual([p[4] for p in writes],list(range(1,577)))
            self.assertTrue(all(p[1].startswith("/") for p in plans))
            self.assertTrue(all(p[3]==200 for p in plans if p[0]=="GET"))
            if lab=="tickets":
                self.assertTrue(all(p[0]=="PUT" and p[2]=={"from":1,"to":2} and p[3]==200 for p in writes))
            else:
                self.assertTrue(all(p[0]=="POST" and p[2]["id"]==100000+p[4] and p[2]["amount"]==p[5] and p[3]==201 for p in writes))
        report=dict(success=8,attempted=8,shutdown_survivors=0,latency_ms={"all":{"p95":25}})
        load.enforce_budget(report,True,25)
        with self.assertRaises(RuntimeError):load.enforce_budget(report,True,24)
        with self.assertRaises(RuntimeError):load.enforce_budget(dict(report,success=7),True,None)
        with self.assertRaises(RuntimeError):load.enforce_budget(dict(report,shutdown_survivors=1),True,None)
        sampled=dict(report,workers=4,worker_reuse=True,observed_stage_metrics={"worker_reuse":{"count":1}},
                     resources={"sample_count":1,"peak":{"lab_connections":4,"service_rss_kib":2048}})
        load.enforce_budget(sampled,True,None,2)
        with self.assertRaises(RuntimeError):load.enforce_budget(sampled,True,None,1)
        with self.assertRaises(RuntimeError):load.enforce_budget(dict(sampled,workers=3),True,None)
        with self.assertRaises(RuntimeError):load.enforce_budget(dict(sampled,observed_stage_metrics={}),True,None)
        self.assertEqual(load.percentile([1,2,3,4],.95),4)
        self.assertIsNone(load.percentile([], .5))
        self.assertEqual(load.cpu_seconds("1:02.34"),62.34)
        self.assertEqual(load.cpu_seconds("1-01:00:00"),90000)


@unittest.skipUnless(fixture.installed() and shutil.which("nginx") and shutil.which("openssl"),
                     "real Oracle MySQL 8 and Nginx TLS required")
class BackendLabs(unittest.TestCase):
    def test_two_new_projects_from_installed_sdk(self):
        with tempfile.TemporaryDirectory(prefix="mor-backend-labs-",dir="/tmp") as temp:
            root=Path(temp).resolve();home=root/"home";home.mkdir(mode=0o700)
            sdk=root/"installed";installer=root/"install.pyz"
            env=os.environ.copy();env["HOME"]=str(home)
            exe=[sys.executable,"-E","-s","-S","-B","-X","pycache_prefix=/dev/null"]
            def invoke(args,cwd=root):
                run=subprocess.run(args,cwd=cwd,env=env,capture_output=True,text=True,timeout=180)
                self.assertEqual(run.returncode,0,run.stderr+run.stdout)
                return run.stdout
            invoke([ROOT/"moraine","release","installer","-o",installer])
            invoke([*exe,installer,"--prefix",sdk])
            installer.unlink()
            env["PATH"]=str(sdk)+os.pathsep+env["PATH"]
            self.assertIn("Moraine ",invoke(["moraine","--version"]))
            projects=[]
            for lab in ("tickets","budget"):
                project=root/lab
                invoke([*exe,sdk/"examples/backend-labs/create.py",lab,project])
                invoke(["moraine","project","build","--project",project,"--locked"])
                routes=json.loads(invoke(["moraine","web","routes","--project",project,"--list"]))
                self.assertTrue(all(row["guards"]==["登录验证",'权限验证("业务查看")'] if row["method"]=="GET"
                                    else row["guards"]==["登录验证","管理员验证"] for row in routes))
                self.assertTrue((project/"moraine.lock").is_file())
                self.assertNotIn("/teams",(project/"main.zh").read_text())
                projects.append(project)
            spec=importlib.util.spec_from_file_location("lab_measure",sdk/"examples/backend-labs/measure.py")
            bench=importlib.util.module_from_spec(spec);spec.loader.exec_module(bench)
            sspec=importlib.util.spec_from_file_location("lab_sustained",sdk/"examples/backend-labs/sustained.py")
            sustained=importlib.util.module_from_spec(sspec);sspec.loader.exec_module(sustained)
            with fixture.running() as db:
                configs={}
                for i,project in enumerate(projects,1):
                    # Distinct, private schemas and least-privilege credentials.
                    schema="course_"+project.name;user="lab_user_"+str(i);pw=secrets.token_hex(32)
                    db.query(f"CREATE DATABASE {schema} CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;"
                             f"CREATE USER '{user}'@'localhost' IDENTIFIED BY '{pw}';"
                             f"GRANT SELECT,INSERT,UPDATE,DELETE ON {schema}.* TO '{user}'@'localhost';"
                             f"USE {schema};"+(project/"schema.sql").read_text())
                    issued=[json.loads(invoke(["moraine","web","account-token","--id",str(i),"--role",role]))
                            for i,role in ((1,"admin"),(2,"reader"))]
                    config=root/(project.name+".json");config.touch(mode=0o600)
                    config.write_text(json.dumps(dict(socket=str(db.sock),user=user,password=pw,schema=schema,
                                                      accounts=[v["account"] for v in issued])))
                    configs[project.name]=(config,issued[0]["login_token"],issued[1]["login_token"])
                tickets,budget=projects
                cfg,a,r=configs["tickets"]
                with server(tickets/".moraine/tickets",cfg) as port:
                    def req(method,path,token=None,data=None):
                        return request(port,method,path,token,data)
                    self.ticket_contract(req,a,r)

                def change_workers(project,workers):
                    source=project/"main.zh"
                    original=source.read_text()
                    old="分派请求(服务, 客户, 2)"
                    self.assertEqual(original.count(old),1)
                    source.write_text(original.replace(old,f"分派请求(服务, 客户, {workers})"))
                    invoke(["moraine","zh","prepare","--project",project,"--locked",source])
                    invoke(["moraine","project","build","--project",project,"--locked"])

                def performance(label,base,path,token,ca=None):
                    for concurrency in (1,4):
                        time.sleep(1.1)
                        row=bench.measure(base,path,token if path!="/health" else None,40,concurrency,ca)
                        self.assertGreater(row["statuses"].get("200",0),0)
                        self.assertEqual(sum(row["statuses"].values()),40)
                        print("LAB PERFORMANCE "+label+" "+path+" "+json.dumps(row),flush=True)

                for workers in (2,4):
                    if workers==4:change_workers(tickets,workers)
                    with server(tickets/".moraine/tickets",cfg) as port:
                        token=request(port,"POST","/auth/login",a,{})[1]["token"]
                        for path in ("/health","/tickets?page=1&limit=10"):
                            performance(f"tickets workers={workers}",f"http://127.0.0.1:{port}",path,token)
                        if workers==4:
                            time.sleep(1.1)
                            self.four_worker_contract(db,port,token)
                # New native installed entry with opt-in nonblocking structured metrics.
                with sustained.service(tickets,cfg) as (_,port,_,metric_logs):
                    token=request(port,"POST","/auth/login",a,{})[1]["token"]
                    self.four_worker_contract(db,port,token)
                    time.sleep(1.1)
                    rejects=sum(request(port,"GET","/health")[0]==429 for _ in range(70))
                    self.assertGreater(rejects,0)
                    time.sleep(1.1)
                    waiting=[socket.create_connection(("127.0.0.1",port),timeout=2) for _ in range(6)]
                    try:
                        time.sleep(.1)
                        self.assertEqual(request(port,"GET","/health")[0],503)
                    finally:
                        for sock in waiting:sock.close()
                metrics=metric_logs[3]
                self.assertEqual(metrics["worker_capacity"]["count"],2)
                self.assertEqual(metrics["rate_limit"]["count"],rejects)
                self.assertEqual(metrics["pending_capacity"]["count"],1)
                self.assertGreaterEqual(metrics["worker_total"]["count"],5)
                self.assertGreater(metrics["db_step"]["elapsed_us"],0)
                self.assertEqual(metrics["db_connect"]["errors"],0)
                print("LAB HTTP METRICS "+json.dumps(metrics),flush=True)
                cfg,a,r=configs["budget"]
                ca,cert,key=deploy.certs(root);trust=ssl.create_default_context(cafile=str(ca))
                for workers in (2,4):
                    if workers==4:change_workers(budget,workers)
                    # Real verified TLS, strict deployment filter must forward only fixed telemetry.
                    with sustained.service(budget,cfg,(ca,cert,key)) as (_,port,trust,metric_logs):
                        def req(method,path,token=None,data=None):
                            return deploy.request(port,trust,method,path,token,data)
                        if workers==2:self.budget_contract(req,a,r)
                        token=req("POST","/auth/login",a,{})[1]["token"]
                        for path in ("/health","/budgets/stats/1"):
                            performance(f"budget workers={workers}",f"https://localhost:{port}",path,token,str(ca))
                        if workers==4:
                            time.sleep(1.1)
                            db.stop()
                            self.assertEqual(req("GET","/health")[0],200)
                            self.assertEqual(req("GET","/ready")[0],503)
                            self.assertEqual(req("GET","/budgets",token)[0],503)
                            db.start()
                            self.assertEqual(req("GET","/ready")[0],200)
                    metrics=metric_logs[3]
                    self.assertGreater(metrics["worker_total"]["count"],0)
                    if workers==2:
                        self.assertGreater(metrics["db_commit"]["count"],0)
                        self.assertGreater(metrics["db_rollback"]["count"],0)
                    if workers==4:self.assertEqual(metrics["db_connect"]["errors"],2)
                    print("LAB HTTPS METRICS "+json.dumps(metrics),flush=True)
                # Separate fresh log/worker pipes and rate windows. Pace at
                # 40 arrivals/s for six seconds, four client threads, real SQL.
                tcfg,tlogin,_=configs["tickets"]
                with server(tickets/".moraine/tickets",tcfg) as paced_port:
                    token=request(paced_port,"POST","/auth/login",tlogin,{})[1]["token"]
                    time.sleep(1.1)
                    row=bench.measure(f"http://127.0.0.1:{paced_port}","/tickets?page=1&limit=10",
                                      token,240,4,rate=40)
                    self.assertEqual(sum(row["statuses"].values()),240)
                    self.assertGreater(row["statuses"].get("200",0),0)
                    print("LAB PACED tickets workers=4 "+json.dumps(row),flush=True)
                port=deploy.free_port()
                argv=[sdk/"moraine","web","serve","--project",budget,"--config",cfg,"--cert",cert,"--key",key,
                      "--ca",ca,"--hostname","localhost","--port",str(port)]
                with deploy.DeploymentTests().deployment(argv,port):
                    token=deploy.request(port,trust,"POST","/auth/login",a,{})[1]["token"]
                    time.sleep(1.1)
                    row=bench.measure(f"https://localhost:{port}","/budgets/stats/1",token,240,4,str(ca),rate=40)
                    self.assertEqual(sum(row["statuses"].values()),240)
                    self.assertGreater(row["statuses"].get("200",0),0)
                    print("LAB PACED budget workers=4 "+json.dumps(row),flush=True)
                self.assertEqual(db.query("SELECT balance FROM course_budget.project_budgets WHERE id=1"),b"200\n")
                self.assertEqual(db.query("SELECT COUNT(*),SUM(amount) FROM course_budget.project_expenses WHERE budget_id=1"),b"2\t800\n")
                self.assertEqual(db.query("SELECT status FROM course_tickets.support_tickets WHERE id=1"),b"3\n")

    def four_worker_contract(self,db,port,token):
        count="SELECT COUNT(*) FROM information_schema.processlist WHERE USER='lab_user_1';"
        self.assertEqual(db.query(count),b"0\n")
        argv=[str(db.mysql),"--no-defaults","--protocol=SOCKET",f"--socket={db.sock}",
              "--user=root","--skip-password","--batch","--raw","--skip-column-names","--unbuffered"]
        with subprocess.Popen(argv,cwd=db.root,env=db.env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,text=True) as lock:
            try:
                lock.stdin.write("LOCK TABLES course_tickets.support_tickets WRITE; SELECT 'locked';\n")
                lock.stdin.flush()
                self.assertTrue(select.select([lock.stdout],[],[],3)[0])
                self.assertEqual(lock.stdout.readline().strip(),"locked")
                with ThreadPoolExecutor(max_workers=4) as pool:
                    active=[pool.submit(request,port,"GET","/tickets",token) for _ in range(4)]
                    try:
                        until=time.monotonic()+1.5
                        while time.monotonic()<until:
                            blocked=db.query("SELECT COUNT(*) FROM information_schema.processlist WHERE USER='lab_user_1' AND COMMAND!='Sleep';")
                            if blocked==b"4\n":break
                            time.sleep(.02)
                        self.assertEqual(blocked,b"4\n")
                        self.assertFalse(any(task.done() for task in active))
                        start=time.monotonic()
                        self.assertEqual(request(port,"GET","/health")[0],200)
                        self.assertEqual(request(port,"GET","/auth/me",token)[0],200)
                        self.assertEqual(request(port,"GET","/tickets",token)[0],503)
                        self.assertEqual(request(port,"GET","/ready")[0],503)
                        self.assertLess(time.monotonic()-start,1.0,"parent liveness/auth and rejection must not wait for SQL")
                    finally:
                        lock.stdin.write("UNLOCK TABLES;\n");lock.stdin.flush()
                    self.assertEqual([task.result(timeout=5)[0] for task in active],[200]*4)
            finally:
                lock.stdin.close();lock.wait(timeout=5)
        until=time.monotonic()+3
        while time.monotonic()<until and db.query(count)!=b"0\n":time.sleep(.03)
        self.assertEqual(db.query(count),b"0\n")
        self.assertEqual(request(port,"GET","/ready")[0],200)

    def identities(self,req):
        self.assertEqual(req("GET","/health"),(200,{"ok":True}))
        self.assertEqual(req("GET","/ready"),(200,{"ok":True}))

    def ticket_contract(self,req,admin,reader):
        self.identities(req)
        self.assertEqual(req("GET","/tickets")[0],401)
        a=req("POST","/auth/login",admin,{})[1]["token"]
        r=req("POST","/auth/login",reader,{})[1]["token"]
        self.assertEqual(req("POST","/queues",r,dict(id=1,name="测试"))[0],403)
        for id,name in [(1,"开发支持"),(2,"业务支持")]:
            self.assertEqual(req("POST","/queues",a,dict(id=id,name=name))[0],201)
        entries=[dict(id=1,queue_id=1,title="登录错误",status=1,priority=5),
                 dict(id=2,queue_id=1,title="页面改进",status=1,priority=3),
                 dict(id=3,queue_id=1,title="咨询",status=1,priority=1),
                 dict(id=4,queue_id=2,title="另一队列",status=1,priority=5)]
        for entry in entries:self.assertEqual(req("POST","/tickets",a,entry)[0],201)
        self.assertEqual(req("POST","/tickets",a,dict(entries[0],id=5,status=2))[0],400)
        self.assertEqual(req("POST","/tickets",a,dict(entries[0],id=5,queue_id=999))[0],409)
        self.assertEqual(req("POST","/tickets",a,entries[0])[0],409)
        self.assertEqual(req("POST","/tickets",a,dict(entries[0],id=5,priority=0))[0],400)
        self.assertEqual(req("PUT","/tickets/1",r,{"from":1,"to":2})[0],403)
        self.assertEqual(req("PUT","/tickets/1",a,{"from":1,"to":3})[0],400)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(lambda _:req("PUT","/tickets/1",a,{"from":1,"to":2})[0],range(2)))
        self.assertEqual(sorted(outcomes),[200,409])
        self.assertEqual(req("GET","/tickets/1",r)[1]["status"],2)
        self.assertEqual(req("PUT","/tickets/1",a,{"from":1,"to":2})[0],409)
        self.assertEqual(req("PUT","/tickets/1",a,{"from":2,"to":3})[0],200)
        self.assertEqual(req("GET","/tickets/1",r)[1]["status"],3)
        data=req("GET","/tickets?page=1&limit=2",r)[1]
        self.assertEqual(data["total"],4);self.assertEqual(len(data["items"]),2)
        status,filtered=req("GET","/tickets/open?queue_id=1&min_priority=2&limit=20&offset=0",r)
        self.assertEqual((status,[item["id"] for item in filtered]),(200,[2]))
        status,related=req("GET","/queues/tickets/1",r)
        self.assertEqual((status,[item["id"] for item in related]),(200,[1,2,3]))
        self.assertEqual(req("GET","/tickets/999",r)[0],404)

    def budget_contract(self,req,admin,reader):
        self.identities(req)
        a=req("POST","/auth/login",admin,{})[1]["token"]
        r=req("POST","/auth/login",reader,{})[1]["token"]
        for id,name in [(1,"研发预算"),(2,"测试预算")]:
            self.assertEqual(req("POST","/budgets",a,dict(id=id,name=name,balance=1000))[0],201)
        item=dict(id=1,budget_id=1,title="测试设备",amount=300)
        self.assertEqual(req("POST","/expenses",r,item)[0],403)
        self.assertEqual(req("POST","/expenses",a,dict(item,amount=0))[0],400)
        self.assertEqual(req("POST","/expenses",a,item)[0],201)
        self.assertEqual(req("POST","/expenses",a,dict(item,amount=100))[0],409)
        self.assertEqual(req("GET","/budgets/1",r)[1]["balance"],700)
        self.assertEqual(req("POST","/expenses",a,dict(item,id=2,amount=701))[0],409)
        self.assertEqual(req("POST","/expenses",a,dict(item,id=2,budget_id=999))[0],409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(lambda id:req("POST","/expenses",a,dict(item,id=id,amount=500))[0],(2,3)))
        self.assertEqual(sorted(outcomes),[201,409])
        self.assertEqual(req("GET","/budgets/1",r)[1]["balance"],200)
        self.assertEqual(req("GET","/budgets/2",r)[1]["balance"],1000)
        self.assertEqual(req("GET","/budgets/stats/1",r),(200,{"count":2,"sum":800}))
        self.assertEqual(req("GET","/budgets/stats/2",r),(200,{"count":0,"sum":0}))
        self.assertEqual(req("GET","/budgets/stats/999",r)[0],404)
        self.assertEqual(len(req("GET","/budgets/expenses/1",r)[1]),2)
        self.assertEqual(req("GET","/expenses?page=1&limit=1",r)[1]["total"],2)
        self.assertEqual(req("POST","/auth/logout",a,{})[0],200)
        self.assertEqual(req("GET","/budgets",a)[0],401)
