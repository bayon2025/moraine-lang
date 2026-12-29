"""Bounded loopback GET benchmark for lab APIs (one HTTP connection per request)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import math
import os
import ssl
import time
from collections import Counter
from urllib.parse import urlsplit

def measure(base,path,token=None,count=40,concurrency=1,ca=None,rate=None):
    url=urlsplit(base)
    if (url.scheme not in ("http","https") or url.hostname not in ("localhost","127.0.0.1")
        or not url.port or url.path not in ("","/") or url.username or url.password or url.query or url.fragment):
        raise ValueError("use an explicit local loopback http(s) base with port")
    if not path.startswith("/") or path.startswith("//") or "#" in path or "\r" in path or "\n" in path:
        raise ValueError("expected an absolute HTTP path")
    if not 1<=count<=512 or not 1<=concurrency<=16:
        raise ValueError("count 1–512, concurrency 1–16")
    if rate is not None and not 1<=rate<=64:
        raise ValueError("paced rate must be 1–64 requests/s")
    context=ssl.create_default_context(cafile=ca) if url.scheme=="https" else None
    def one(scheduled):
        # Paced latency includes waiting in the bounded client executor after
        # scheduled arrival, so a client-side backlog is not hidden.
        start=time.perf_counter() if scheduled is None else scheduled
        conn=(http.client.HTTPSConnection(url.hostname,url.port,timeout=5,context=context)
              if context else http.client.HTTPConnection(url.hostname,url.port,timeout=5))
        try:
            headers={"Connection":"close"}
            if token:headers["Authorization"]="Bearer "+token
            conn.request("GET",path,headers=headers)
            response=conn.getresponse();body=response.read(262145)
            status=str(response.status)
            if len(body)>262144:status="oversized_response"
            elif response.status==200:
                try:
                    if not isinstance(json.loads(body),(dict,list)):status="invalid_json"
                except (ValueError,UnicodeError):status="invalid_json"
        except (OSError,http.client.HTTPException):status="transport_error"
        finally:conn.close()
        return status,(time.perf_counter()-start)*1000
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        if rate is None:
            results=list(pool.map(one,[None]*count))
        else:
            futures=[]
            for i in range(count):
                scheduled=start+i/rate
                delay=scheduled-time.perf_counter()
                if delay>0:time.sleep(delay)
                futures.append(pool.submit(one,scheduled))
            results=[f.result() for f in futures]
    elapsed=time.perf_counter()-start
    statuses=Counter(status for status,_ in results)
    successes=sorted(ms for status,ms in results if status=="200")
    percentile=lambda q:round(successes[math.ceil(len(successes)*q)-1],3) if successes else None
    result=dict(requests=count,concurrency=concurrency,statuses=dict(sorted(statuses.items())),
                elapsed_s=round(elapsed,4),attempts_per_second=round(count/elapsed,2),
                successful_per_second=round(len(successes)/elapsed,2),
                success_p50_ms=percentile(.5),success_p95_ms=percentile(.95),success_p99_ms=percentile(.99))
    if rate is not None:result["target_rate"]=rate
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("base");p.add_argument("path");p.add_argument("--count",type=int,default=40)
    p.add_argument("--concurrency",type=int,default=1)
    p.add_argument("--rate",type=int,help="optional fixed attempted arrival rate, 1–64 requests/s")
    p.add_argument("--token-env",help="name of environment variable containing a lab session token")
    p.add_argument("--ca",help="explicit trusted test CA for HTTPS")
    args=p.parse_args()
    try:
        token=os.environ[args.token_env] if args.token_env else None
        print(json.dumps(measure(args.base,args.path,token,args.count,args.concurrency,args.ca,args.rate),ensure_ascii=False))
    except (ValueError,KeyError,OSError) as exc:
        print(str(exc));return 1
    return 0

if __name__=="__main__":raise SystemExit(main())
