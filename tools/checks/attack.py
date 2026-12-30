import json,urllib.request,urllib.error,sys,base64
U=sys.argv[1]; D='d'*48
def c(h=None,raw=None,**b):
    r=urllib.request.Request(U,raw if raw is not None else json.dumps(b).encode(),{'Content-Type':'application/json','User-Agent':'SignalReaderBot',**(h or {})})
    try:
        with urllib.request.urlopen(r,timeout=30) as a: return a.status,json.loads(a.read())
    except urllib.error.HTTPError as e:
        t=e.read().decode(); 
        try: return e.code,json.loads(t)
        except ValueError: return e.code,t[:80]
fake=base64.urlsafe_b64encode(json.dumps({'id':'0'*8+'-0000-0000-0000-'+'0'*12,'v':1,'d':'x','exp':9e15}).encode()).decode().rstrip('=')+'.AAAA'
print('make a login without logging in :',c(action='add',username='hacker',password='Hacker-pass-99'))
print('made-up ticket                  :',c(action='add',token=fake,device=D,username='hacker',password='Hacker-pass-99'))
print('read the list                   :',c(action='list'))
print('strange username                :',c(action='login',username="x' or 1=1--",password='x',device=D)[0],c(action='login',username='*',password='x',device=D)[0],c(action='login',username='%',password='x',device=D)[0])
print('from a website                  :',c({'Origin':'https://evil.example'},action='login'))
print('garbage                         :',c(raw=b'\xff{')[0],c(raw=b'[]')[0],c(raw=b'null')[0])
if len(sys.argv)>2:
    codes=[c({'x-forwarded-for':f'1.2.3.{i}'},action='login',username='nobody%d'%i,password='x',device=D)[0] for i in range(24)]; print('24 tries with made-up addresses :',codes)
