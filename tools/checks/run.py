import json,os,subprocess,sys,time
D=os.path.dirname(os.path.abspath(__file__)); A=D+'/app'; W=D+'/world.json'
SIG="GOLD BUY 4350-4348\nSL 4346\nTP1 %s\nTP2 4356"
w=dict(net=False,msgs=[[1,time.time()-9000,SIG%4352]])
def save(): json.dump(w,open(W+'x','w')); os.replace(W+'x',W)
def st():
    try: s=json.load(open(A+'/status.json')); return s['mode'],s.get('error',''),round(time.time()-s['time'])
    except Exception as e: return repr(e)
save(); open(A+'/telegram.ini','w').write('[telegram]\napi_id = 1\napi_hash = a\nchat = -100\n')
s=open(A+'/settings.example.ini').read().replace('place_trades = no','place_trades = yes'); open(A+'/settings.ini','w').write(s)
b=open(A+'/bot.py').read(); open(A+'/bot.py','w').write(b.replace('asyncio.sleep(10)','asyncio.sleep(3)'))
p=subprocess.Popen([sys.executable,'-u','bot.py','run'],cwd=A,env={**os.environ,'WORLD':W,'PYTHONPATH':D+'/fake'},stdout=open(D+'/log','w'),stderr=subprocess.STDOUT)
def step(n,t): time.sleep(t); print(f'{n}: alive={p.poll() is None}',st())
step('started without internet',5); w['net']=True; save(); step('internet back',9)
w['msgs'].append([2,time.time(),SIG%4353]); save(); step('signal',5)
w['net']=False; save(); step('internet cut',8)
n=time.time(); w['msgs']+=[[3,n-600,SIG%4354],[4,n-500,'good morning'],[5,n-3,SIG%4353],[6,n,SIG%4355]]; save(); w['net']=True; save(); step('back, 4 messages missed',8)
w['out']=1; save(); step('logged out on the phone',14); print('login file gone',not os.path.exists(A+'/telegram.ini')); open(A+'/stop.flag','w').close(); print('stop code',p.wait(15)); print(open(D+'/log').read())
