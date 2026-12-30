"""Loopback health requests, fresh TCP connections, no external services."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

from sustained import CLI, percentile, process_rows, request

GO = """
package main
import ("fmt"; "net"; "net/http")
func main(){
    l,e:=net.Listen("tcp","127.0.0.1:0")
    if e!=nil {panic(e)}
    fmt.Println(l.Addr().(*net.TCPAddr).Port)
    http.HandleFunc("/health",func(w http.ResponseWriter,r *http.Request){
        w.Header().Set("Content-Type","application/json")
        fmt.Fprint(w,`{"ok":true}`)
    })
    panic(http.Serve(l,nil))
}
"""
NODE = """
const server=require("http").createServer((req,res)=>{
  if(req.url!=="/health")return res.writeHead(404).end();
  res.writeHead(200,{"Content-Type":"application/json"});
  res.end('{"ok":true}');
});
server.listen(0,"127.0.0.1",()=>console.log(server.address().port));
"""


def exercise(command, root):
    with subprocess.Popen(command,cwd=root,stdout=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stdout],[],[],10)[0]:
                raise RuntimeError("startup timeout")
            port=int(proc.stdout.readline())
            def one(_):
                start=time.perf_counter()
                if request(port,None,"GET","/health")!=("200",{"ok":True}):
                    raise RuntimeError("health response mismatch")
                return (time.perf_counter()-start)*1000
            with ThreadPoolExecutor(4) as clients:
                list(clients.map(one,range(4)))
                start=time.perf_counter()
                times=list(clients.map(one,range(48)))
                elapsed=time.perf_counter()-start
            return dict(rps=round(48/elapsed,2),p95_ms=percentile(times,.95),
                        end_rss_kib=process_rows()[proc.pid][1])
        finally:
            proc.terminate()
            try:proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise


def compare(root):
    def run(*args):
        subprocess.run(args,cwd=root,check=True,timeout=180,stdout=subprocess.DEVNULL,
                       env=dict(os.environ,GOPROXY="off",GOWORK="off",GOTOOLCHAIN="local"))
    run(CLI,"new","server","--template","zh-web")
    (root/"main.go").write_text(GO)
    (root/"main.cjs").write_text(NODE)
    builds={}
    for name,args in [("Moraine",[CLI,"project","build","--locked","--project","server"]),
                      ("Go",["go","build","-o","go-api","main.go"])]:
        start=time.perf_counter()
        run(*args)
        builds[name]=round((time.perf_counter()-start)*1000,2)
    commands={"Moraine":["./server/.moraine/server"],"Go":["./go-api"],"Node.js":["node","main.cjs"]}
    samples={name:[] for name in commands}
    order=list(commands)
    for _ in range(3):
        for name in order:
            samples[name].append(exercise(commands[name],root))
        order=order[1:]+order[:1]
    return dict(build_ms=builds,requests=48,concurrency=4,samples=samples)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(compare(Path(tmp).resolve())))
