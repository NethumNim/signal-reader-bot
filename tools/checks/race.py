import json,urllib.request,urllib.error,sys
from concurrent.futures import ThreadPoolExecutor
def go(i):
    r=urllib.request.Request('http://127.0.0.1:9944/',json.dumps(dict(action='login',username='victim',password='guess-%d-x'%i,device='d'*48)).encode(),{'Content-Type':'application/json','cf-connecting-ip':'5.5.%d.%d'%(i//200,i%200)})
    try: urllib.request.urlopen(r,timeout=60); return 200
    except urllib.error.HTTPError as e: return e.code
with ThreadPoolExecutor(40) as p: c=list(p.map(go,range(120)))
print('120 guesses from 120 addresses at once: really checked',c.count(401),', stopped',c.count(429))
