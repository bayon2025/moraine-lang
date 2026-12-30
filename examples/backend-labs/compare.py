"""Same local order lookup in three runtimes. External drivers must already be installed."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

from sustained import CLI, fixture_module

SQL = "SELECT amount FROM bench_orders WHERE id=? LIMIT 1"
MORAINE = r"""
import db "std:mysql";
export fn moraine_main(argc:i32)->i32 {
    using socket=string_utf8(); using user=string_utf8(); using pass=string_utf8(); using sql=string_utf8();
    if !str_append(socket,"SOCKET") || !str_append(user,"moraine_fixture") ||
       !str_append(pass,"fixture-pass-92") || !str_append(sql,"QUERY") {return 1;}
    let c:i32=db.open(borrow socket,borrow user,borrow pass,borrow user);
    if c<=0 {return 2;}
    var i:i32=0;
    var total:i32=0;
    while i<5000 {
        let stmt:i32=db.prepare(c,borrow sql);
        if stmt<=0 || db.bind_i32(stmt,1,1+i%1000)!=0 || db.step(stmt)!=1 {return 3;}
        match db.read_i32(stmt,0) {
            ok(value){total=total+value;}
            err(reason){return 4;}
        }
        if db.step(stmt)!=0 || db.finalize(stmt)!=0 {return 5;}
        i=i+1;
    }
    if db.close(c)!=0 || total!=2502500 {return 6;}
    return 0;
}
"""
GO = r"""
package main
import ("database/sql"; "os"; _ "github.com/go-sql-driver/mysql")
func check(err error) { if err!=nil {panic(err)} }
func main(){
 db,err:=sql.Open("mysql","moraine_fixture:fixture-pass-92@unix("+os.Args[1]+")/moraine_fixture")
 check(err)
 db.SetMaxOpenConns(1)
 total:=0
 for i:=0;i<5000;i++ {
  stmt,err:=db.Prepare("QUERY")
  check(err)
  var value int
  check(stmt.QueryRow(1+i%1000).Scan(&value))
  total+=value
  check(stmt.Close())
 }
 check(db.Close())
 if total!=2502500 {panic("incorrect sum")}
}
"""
NODE = r"""
const mysql=require("mysql2/promise");
(async()=>{
 const db=await mysql.createConnection({socketPath:process.argv[2],user:"moraine_fixture",
             password:"fixture-pass-92",database:"moraine_fixture"});
 let total=0;
 try{
  for(let i=0;i<5000;i++){
   const [rows]=await db.execute("QUERY",[1+i%1000]);
   db.unprepare("QUERY");
   total+=rows[0].amount;
  }
 }finally{await db.end()}
 if(total!==2502500)throw Error("incorrect sum");
})().catch(e=>{console.error(e);process.exitCode=1});
"""


def compare(work, db):
    def run(*args):
        return subprocess.run(args,cwd=work,check=True,stdout=subprocess.PIPE,text=True,
                              env={**os.environ,"GOPROXY":"off","GOTOOLCHAIN":"local","GOWORK":"off"},
                              timeout=120).stdout.strip()

    versions={"node":run("node","-v"),"mysql2":run("node","-p","require('mysql2/package.json').version"),
              "go":run("go","version"),"go_mysql":"1.6.0","moraine":run(CLI,"--version"),
              "mysql":db.query("SELECT VERSION()").decode().strip()}
    db.query("CREATE TABLE moraine_fixture.bench_orders(id INT PRIMARY KEY,amount INT NOT NULL);"
             "INSERT INTO moraine_fixture.bench_orders VALUES "+",".join(f"({i},{i})" for i in range(1,1001)))
    (work/"go.mod").write_text("module local/bench\n\ngo 1.18\nrequire github.com/go-sql-driver/mysql v1.6.0\n")
    (work/"main.go").write_text(GO.replace("QUERY",SQL))
    (work/"main.cjs").write_text(NODE.replace("QUERY",SQL))
    run("go","build","-mod=mod","-o","go-api","main.go")
    app=work/"lookup"
    app.mkdir()
    (app/"moraine.json").write_text(json.dumps(dict(version=1,name="lookup",entry="main.mor",
                                                  capabilities=["heap","db.mysql.local"])))
    (app/"main.mor").write_text(MORAINE.replace("QUERY",SQL).replace("SOCKET",str(db.sock)))
    run(CLI,"project","lock","--project",app)
    run(CLI,"project","build","--project",app,"--locked")
    commands={"Moraine":[app/".moraine/lookup"],"Go":[work/"go-api",db.sock],"Node.js":["node","main.cjs",db.sock]}
    samples={name:[] for name in commands}
    order=list(commands)
    for phase in range(4):
        for name in order:
            start=time.perf_counter()
            run(*commands[name])
            if phase:samples[name].append(round((time.perf_counter()-start)*1000,2))
        order=order[1:]+order[:1]
    return dict(versions=versions,queries=5000,expected_sum=2502500,wall_ms=samples,
                median_ms={k:statistics.median(v) for k,v in samples.items()})


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="mor-compare-",dir="/tmp") as folder,fixture_module().running() as db:
        print(json.dumps(compare(Path(folder).resolve(),db),ensure_ascii=False))
