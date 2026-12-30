import json,os,subprocess,sys,time
D=os.path.dirname(os.path.abspath(__file__)); A=D+'/app'; W=D+'/world.json'
SIG="GOLD BUY 4350-4348\nSL 4346\nTP1 %s\nTP2 4356"
w=dict(net=True,group=True,msgs=[[1,time.time()-9000,SIG%4352,7]])
def save(): json.dump(w,open(W+'x','w')); os.replace(W+'x',W)
def st():
    try: s=json.load(open(A+'/status.json')); return s['mode'],s.get('error',''),round(time.time()-s['time'])
    except Exception as e: return repr(e)
save(); open(A+'/telegram.ini','w').write('[telegram]\napi_id = 1\napi_hash = a\nchat = -100\n')
s=open(A+'/settings.example.ini').read().replace('place_trades = no','place_trades = yes'); open(A+'/settings.ini','w').write(s)
b=open(A+'/bot.py').read(); open(A+'/bot.py','w').write(b.replace('asyncio.sleep(10)','asyncio.sleep(3)'))
p=subprocess.Popen([sys.executable,'-u','bot.py','run'],cwd=A,env={**os.environ,'WORLD':W,'PYTHONPATH':D+'/fake'},stdout=open(D+'/log','w'),stderr=subprocess.STDOUT)
def step(n,t): time.sleep(t); print(f'{n}: alive={p.poll() is None}',st())
step('group started',5)
w['msgs']+=[[2,time.time(),SIG%4353,99]]; save(); step('member posts a signal',12)
w['msgs']+=[[3,time.time(),SIG%4354,7]]; save(); step('admin posts a signal',12)
w['msgs']+=[[4,time.time(),'close now',99,3]]; save(); step('member says close',12)
w['msgs']+=[[5,time.time(),'close now',7,3]]; save(); step('admin says close',12)
w['msgs']+=[[6,time.time(),SIG%4353.5,-100]]; save(); step('unnamed admin',12)
open(A+'/stop.flag','w').close(); print('stop code',p.wait(15)); print(open(D+'/log').read())
