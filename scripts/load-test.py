"""Read-only cloud-backed workload. Never creates bookings or messages testers."""
import argparse
import asyncio
import json
import platform
import statistics
import time
from pathlib import Path

import httpx


async def run(base_url,total,concurrency):
    semaphore=asyncio.Semaphore(concurrency)
    samples=[]
    errors=0
    async with httpx.AsyncClient(base_url=base_url,timeout=60) as client:
        async def one():
            nonlocal errors
            async with semaphore:
                start=time.perf_counter()
                try:
                    response=await client.get('/api/v1/events?page_size=3')
                    errors+=response.status_code!=200
                except httpx.HTTPError:
                    errors+=1
                samples.append((time.perf_counter()-start)*1000)
        started=time.perf_counter()
        await asyncio.gather(*(one() for _ in range(total)))
        elapsed=time.perf_counter()-started
    ordered=sorted(samples)
    report={'workload':'GET public discovery, page_size=3, custom API to Supabase cloud PostgreSQL',
        'client_environment':platform.platform(),'database_environment':'Supabase free development project ap-south-1',
        'requests':total,'concurrency':concurrency,'elapsed_seconds':round(elapsed,2),
        'throughput_rps':round(total/elapsed,2),'median_ms':round(statistics.median(samples),2),
        'p95_ms':round(ordered[min(len(ordered)-1,int(.95*len(ordered)))],2),
        'errors':errors,'error_rate':errors/total}
    Path('docs/evidence').mkdir(parents=True,exist_ok=True)
    Path('docs/evidence/load-test.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8000')
    parser.add_argument('--requests',type=int,default=12)
    parser.add_argument('--concurrency',type=int,default=3)
    args=parser.parse_args()
    if not 1<=args.concurrency<=10 or not 1<=args.requests<=200:
        parser.error('Use 1–10 concurrency and 1–200 requests for this free-tier workload')
    asyncio.run(run(args.url,args.requests,args.concurrency))
