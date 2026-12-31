import sys; sys.path.insert(0,'/home/claude/Dragora Signal Reader Bot')
from types import SimpleNamespace as N
import time, pytest
from signal_parser import parse, parse_command, Unclear
from broker import Broker, Refused, MAGIC
from core import Handler, load_config
G=dict(symbol='GOLD')
@pytest.mark.parametrize('t,side,entry,sl,tps,kind',[
 ("GOLD BUY NOW 4350-4348\nSL 4343\nTP1 4353\nTP2 4356\nTP3 4380","BUY",(4348,4350),4343,[4353,4356,4380],"AUTO"),
 ("🔥XAUUSD SELL 4,350.50\nTP 1️⃣: 4347\nTP 2️⃣: 4344\nTP 3️⃣: 4300\n🛑 Stop Loss: 4356","SELL",(4350.5,4350.5),4356,[4347,4344,4300],"AUTO"),
 ("Buy gold @4350/48 sl: 4343 tp: 4353, 4356, 4380","BUY",(4348,4350),4343,[4353,4356,4380],"AUTO"),
 ("Sell limit XAU/USD\nEntry: 4360\nSL: 4366\nTP\n4357\n4354\n4330","SELL",(4360,4360),4366,[4357,4354,4330],"LIMIT"),
 ("**GOLD BUY NOW**\nTP1. 4353\nTP2. 4356\nSL. 4343","BUY",(),4343,[4353,4356],"MARKET"),
 ("Gold buy stop 4360\nstoploss 4354\nTarget 1 - 4363\nTarget 2 - 4366\nTP3 open","BUY",(4360,4360),4354,[4363,4366],"STOP"),
 ("Buy gold 4350 - 4347 SL 4343 TP1 4353 TP2 4356 TP3 4380","BUY",(4347,4350),4343,[4353,4356,4380],"AUTO"),
])
def test_ok(t,side,entry,sl,tps,kind):
    s=parse(t); assert (s.symbol,s.side,s.entry,s.sl,s.tps,s.kind)==('GOLD',side,entry,sl,tps,kind)
def test_fx():
    s=parse("EURUSD SELL 1.1750\nSL 1.1780\nTP1 1.1730\nTP2 1.1700"); assert s.symbol=='EURUSD' and s.tps==[1.173,1.17] and s.entry==(1.175,1.175)
@pytest.mark.parametrize('t',["Good morning","TP1 HIT ✅ gold buy +30 pips","Gold buy running 50 pips TP1 done","we will buy soon"])
def test_chat(t): assert parse(t) is None
@pytest.mark.parametrize('t',["gold buy now","GOLD BUY 4350 TP 4355","GOLD BUY 4350 SL 4360 TP 4370","GOLD BUY 4350 SL 50 pips TP 100 pips",
 "GOLD BUY or SELL 4350 SL 4340 TP 4360","BUY 4350 SL 4340 TP 4360","GOLD BUY 4350 SL 4340 TP1 4360 TP2 435","GOLD EURUSD BUY 4350 SL 4340 TP 4360"])
def test_unclear(t):
    with pytest.raises(Unclear): parse(t)
def test_cmd():
    assert parse_command("Close now")=="CLOSE"; assert parse_command("Move SL to BE")=="BREAKEVEN"; assert parse_command("set breakeven")=="BREAKEVEN"
    assert parse_command("delete this")=="CANCEL"
    for x in ("close half","Don't close","close 50%","great"): assert parse_command(x) is None
class M:
    DEAL_ENTRY_IN=0;ACCOUNT_TRADE_MODE_DEMO=0;ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2;SYMBOL_TRADE_MODE_FULL=4
    ORDER_TYPE_BUY,ORDER_TYPE_SELL,ORDER_TYPE_BUY_LIMIT,ORDER_TYPE_SELL_LIMIT,ORDER_TYPE_BUY_STOP,ORDER_TYPE_SELL_STOP=range(6)
    ORDER_FILLING_FOK,ORDER_FILLING_IOC,ORDER_FILLING_RETURN=0,1,2
    TRADE_RETCODE_PLACED,TRADE_RETCODE_DONE,TRADE_RETCODE_DONE_PARTIAL,TRADE_RETCODE_INVALID_FILL=10008,10009,10010,10030
    TRADE_ACTION_DEAL,TRADE_ACTION_PENDING,TRADE_ACTION_SLTP,TRADE_ACTION_REMOVE=1,5,6,8
    ORDER_TIME_GTC,ORDER_TIME_SPECIFIED=0,2;POSITION_TYPE_BUY=0
    def __init__(s): s.sent=[];s.pos=[];s.ords=[];s.dl=[];s.demo=0;s.bid,s.ask=4349.8,4350.0;s.fail=None;s.mute=None
    def account_info(s): return N(trade_mode=s.demo,login=77,margin_mode=2,currency='USD',trade_allowed=True,trade_expert=True)
    def terminal_info(s): return N(connected=True,trade_allowed=True)
    def last_error(s): return 'e'
    def symbol_info(s,n): return N(name=n,trade_mode=4,volume_step=.01,volume_min=.01,digits=2) if n=='GOLD' else None
    def symbol_select(s,*a): return True
    def symbol_info_tick(s,n): return N(bid=s.bid,ask=s.ask,time=int(time.time())+7200)
    def positions_get(s): return tuple(s.pos)
    def orders_get(s): return tuple(s.ords)
    def history_deals_get(s,*a): return tuple(s.dl)
    def order_calc_profit(s,t,n,v,o,c): return (c-o)*(1 if t==0 else -1)*v*100
    def order_send(s,r):
        if r['type_filling']!=0 : return N(retcode=10030,comment='fill')
        if s.fail and r.get('comment','').endswith(s.fail): return N(retcode=10019,comment='no money')
        if s.mute=='lost': return None
        s.sent.append(r); k=100+len(s.sent); T=time.time()+7200
        if r['action']==1 and 'position' not in r: s.pos.append(N(ticket=k,magic=MAGIC,comment=r['comment'],sl=r['sl'],tp=r['tp'],type=r['type'],volume=r['volume'],symbol='GOLD',price_open=r['price'],time=T))
        if r['action']==5: s.ords.append(N(ticket=k,magic=MAGIC,comment=r['comment'],sl=r['sl'],type=r['type'],volume_current=r['volume'],symbol='GOLD',price_open=r['price'],time_setup=T))
        if s.mute=='late': return None
        return N(retcode=10009,order=k,comment='')
SIG="GOLD BUY 4350-4348\nSL 4346\nTP1 4353\nTP2 4356\nTP3 4380"
@pytest.fixture
def h(tmp_path):
    c=load_config(); assert c.place_trades is False and c.real_account==0; c.place_trades=True; c.max_loss_per_signal=10; c.practice_loss_per_signal,c.practice_loss_per_day=10,20
    m=M(); x=Handler(Broker(m,c),c,tmp_path/'d',tmp_path/'l.csv'); x.m=m; return x
def test_two_tps(h):
    n=h.handle(1,SIG,2); assert n.startswith('OPENED') and [r['tp'] for r in h.m.sent]==[4353,4356]
    assert '$8.00' in n and all(r['sl']==4346 and r['volume']==.01 for r in h.m.sent)
    h.handle(1,SIG,2); h.handle(1,SIG,2,edited=True); assert len(h.m.sent)==2
def test_real_locked(h):
    h.m.demo=2; assert 'REAL' in h.handle(1,SIG,2) and not h.m.sent
    h.cfg.real_account=77; h.handle(2,SIG,2); assert len(h.m.sent)==2
def test_watch(h): h.cfg.place_trades=False; assert 'READ OK' in h.handle(1,SIG,2) and not h.m.sent
def test_old(h): assert 'old' in h.handle(1,SIG,500) and not h.m.sent
def test_risk(h): assert 'too risky' in h.handle(1,SIG.replace('4346','4340'),2) and not h.m.sent
def test_wait(h):
    h.m.bid,h.m.ask=4351.8,4352; assert 'WAITING' in h.handle(1,SIG,2); assert all(r['type']==2 and r['price']==4350 for r in h.m.sent)
def test_past(h):
    h.m.bid,h.m.ask=4354,4354.2; assert 'reached' in h.handle(1,SIG,2)
    h.m.bid,h.m.ask=4345,4345.2; assert 'passed' in h.handle(2,SIG,2)
def test_daily(h):
    h.handle(1,SIG,2); S=lambda x:SIG.replace('4353',x); assert 'OPENED' in h.handle(2,S('4353.5'),2); assert 'signals open' in h.handle(3,S('4354'),2)
    h.m.pos=[]; h.m.dl=[N(position_id=1,magic=MAGIC,comment='s1t1',profit=0,commission=0,swap=0,time=time.time()+7200),N(position_id=1,magic=0,comment='',profit=-15,commission=0,swap=0,time=time.time()+7200)]
    assert 'daily limit' in h.handle(4,S('4354'),2)
def test_partial(h): h.m.fail='t2'; n=h.handle(1,SIG,2); assert '1 x' in n and 'PROBLEM' in n
def test_manage(h):
    h.handle(1,SIG,2); assert 'not in profit' in h.handle(5,"move sl to be",2,1)
    h.m.bid=4352; assert 'moved' in h.handle(6,"move sl to be",2,1); assert 'closed' in h.handle(7,"close now",2,1)
    assert h.handle(8,"close now",2) is None
    assert 'CHECK' in h.handle(9,"nice",2,1)
def test_overview(h):
    h.handle(1,SIG,2)
    for p in h.m.pos: p.price_current=4351; p.profit=1.0
    h.m.account_info=lambda:N(trade_mode=0,login=77,balance=100.0)
    h.m.dl=[N(position_id=1,magic=MAGIC,entry=0,comment='s9t1',profit=0,commission=0,swap=0,time=time.time()),N(position_id=1,magic=0,entry=1,comment='x',profit=3,commission=0,swap=0,time=time.time()+7200)]
    o=h.broker.overview(); t,=o['trades']
    assert t['goals']==[['1',4353],['2',4356]] and t['profit']==2 and o['risk']==8 and o['today']==3 and o['closed']==[3] and h.broker.closed()[0][1]=='1'
def test_by_day(h):
    D=86400; t=1798000000
    mk=lambda i,p,when,m=0,e=1: N(position_id=i,magic=m,entry=e,comment='s1t1',profit=p,commission=0,swap=0,time=when)
    h.m.dl=[mk(1,0,t,MAGIC,0),mk(1,5,t+D),mk(2,0,t+D,MAGIC,0),mk(2,-3,t+D+9),mk(3,99,t)]
    d=h.broker.by_day(); assert [x[1:] for x in d]==[[0.0,0,0,0.0,0.0],[2.0,1,1,5.0,3.0]] and d[0][0]<d[1][0]

def test_posted_twice(h):
    h.handle(1,SIG,2); assert 'posted again' in h.handle(2,"\U0001F525 "+SIG+"\n\U0001F525\U0001F525",2) and len(h.m.sent)==2
    h.db.execute("UPDATE traded SET time=time-50000"); assert 'OPENED' in h.handle(3,SIG,2)
def test_refused_may_come_again(h):
    h.m.bid,h.m.ask=4354,4354.2; assert 'reached' in h.handle(1,SIG,2)
    h.m.bid,h.m.ask=4349.8,4350.0; assert 'OPENED' in h.handle(2,SIG,2)
def test_two_computers(h,tmp_path):
    h.handle(1,SIG,2); o=Handler(h.broker,h.cfg,tmp_path/'d2',tmp_path/'l2.csv')
    assert 'another computer' in o.handle(1,SIG,2) and len(h.m.sent)==2
def test_mt5_silent(h,monkeypatch):
    monkeypatch.setattr('broker.time.sleep',lambda x:0)
    h.m.mute='late'; assert '2 x' in h.handle(1,SIG,2); assert h.db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]==2
    h.m.mute='lost'; o=SIG.replace('4353','4353.5'); assert 'did not answer' in h.handle(2,o,2)
    h.m.mute=None; assert 'posted again' in h.handle(3,o,2) and len(h.m.sent)==2
def test_other_channel(h):
    h.use_channel(-1); h.handle(1,SIG,2); h.new(1); h.use_channel(-1); assert not h.new(1)
    h.use_channel(-2); h.m.pos=[]; assert h.new(1) and 'OPENED' in h.handle(1,SIG.replace('4353','4353.5'),2)
    assert h.handle(9,"close now",2,77) is None
def test_strange_messages(h):
    big="Hello \U0001F600 friends "*5000; T=time.time()
    for i,x in enumerate((big,big+SIG,"\U0001F525"*3000,"SL "*4000,"BUY GOLD SL 1 "+"TP 9"*3000,"GOLD BUY "+"9"*5000+" SL "+"9"*400+" TP 1","","\u0665\u0666 GOLD BUY SL TP","<script>alert(1)</script>",None)): h.handle(100+i,x or "",2)
    assert time.time()-T<5 and not [r for r in h.m.sent if r['sl']!=4346]
def test_login(tmp_path,monkeypatch):
    import account as A
    monkeypatch.setattr(A,'FILE',tmp_path/'account.json'); a=A.Account(); assert not a.ok and a.check()=='out'
    good=lambda action,**d:{'token':'t1','user':{'username':'u','name':'U','role':'user'},'conflict':d.get('mt5')==5}
    monkeypatch.setattr(A,'ask',good); a.login('u','secret-pass'); assert a.ok and a.check(4)=='' and a.check(5)=='conflict'
    assert 'secret-pass' not in (tmp_path/'account.json').read_text() and A.Account().ok
    def down(*x,**k): raise A.NoServer()
    monkeypatch.setattr(A,'ask',down); assert a.check()=='' and a.ok           # website down: the bot goes on
    a.d['checked']-=4*86400; assert not a.ok and a.check()=='out' and 'three days' in a.reason
    monkeypatch.setattr(A,'ask',good); a.login('u','p')
    def no(why):
        def f(*x,**k): raise A.Denied('no',why)
        return f
    monkeypatch.setattr(A,'ask',no('')); assert a.check()=='' and a.ok         # a strange answer never stops anyone
    monkeypatch.setattr(A,'ask',no('paused')); assert a.check()=='out' and not a.ok
    (tmp_path/'account.json').write_text('{broken'); assert not A.Account().ok
def test_tricky():
    src=open('/tmp/tricky.py').read(); g={}; exec(src[src.index('S='):src.index('for n,g in')],g)
    for t in g['BAD'].values():
        try: assert parse(t) is None,t
        except Unclear: pass
    for k,t in g['GOOD'].items():
        if k!='spaces': assert parse(t) is not None,k
    assert parse(g['GOOD']['pips']).tps==[4353,4356]
def test_summer_time():
    from broker import mt5_time as f
    from datetime import datetime as D,timezone as Z
    h=lambda *a:(f(D(*a,tzinfo=Z.utc).timestamp())-D(*a,tzinfo=Z.utc).timestamp())/3600
    assert [h(2026,12,31),h(2027,3,28,0,59),h(2027,3,28,1),h(2027,7,1),h(2027,10,31,0,59),h(2027,10,31,1)]==[2,2,3,3,3,2]
def test_price_moved(h):
    real=h.m.order_send; n=[0]
    def f(r):
        if r['type_filling']==0:
            n[0]+=1
            if n[0]==1: h.m.ask=4350.4; return N(retcode=10020,comment='changed')
        return real(r)
    h.m.order_send=f; assert '2 x' in h.handle(1,SIG,2) and h.m.sent[0]['price']==4350.4
    h.m.order_send=lambda r:N(retcode=10020,comment='x') if r['type_filling']==0 else N(retcode=10030,comment='')
    assert 'moved too fast' in h.handle(2,SIG.replace('4353','4353.5'),2) and len(h.m.sent)==2
def test_excel_open(h,tmp_path):
    h.log=tmp_path; assert 'OPENED' in h.handle(1,SIG,2)
def test_window_files(tmp_path,monkeypatch):
    import panel as P
    monkeypatch.setattr(P,'HERE',tmp_path); f=tmp_path/'messages.csv'
    with f.open('w',encoding='utf-8-sig',newline='') as h:
        import csv; w=csv.writer(h); w.writerow(['time','message id','message','result'])
        for i in range(30000): w.writerow(['2026-12-31 10:00:00',i,'hello\n"world" 🔥','not a signal' if i%50 else 'OPENED: %d'%i])
    t=time.time(); r=P.message_rows(); assert r[0]['result']=='OPENED: 29950' and len(r)==40 and time.time()-t<1
    t=time.time(); [P.message_rows() for _ in range(200)]; assert time.time()-t<.2
    f.write_bytes(b'\xff\xfe\x00broken"'); assert P.message_rows()==[]
def test_frozen(tmp_path,monkeypatch):
    import start as T,os
    monkeypatch.setattr(T,'HERE',tmp_path); f=tmp_path/'status.json'; f.write_text('{}'); now=time.time()
    assert not T.frozen(now-900); os.utime(f,(now-400,now-400)); assert T.frozen(now-900) and not T.frozen(now-10)

# --- channel with automatic follow-up messages (made-up prices, same layout) ---
RRSIG="GOLD Buy Now 4350.81-4346.15\n\nTP 4360.81  (RR 1:1.07)\nTP 4366.81  (RR 1:1.72)\nTP 4390.00  (RR 1:3.99)\n\nSL 4341.50"
def test_rr():
    s=parse(RRSIG); assert (s.side,s.entry,s.sl,s.tps,s.kind)==("BUY",(4346.15,4350.81),4341.5,[4360.81,4366.81,4390.0],"AUTO")
    for x in ("(RR 1:2)","RR 1:2","R:R = 1:2.5","(R/R 1:13.35)"):
        assert parse(f"GOLD Sell Limit 4350\nTP 4340 {x}\nTP 4334 {x}\nSL 4358 {x}").tps==[4340,4334]
    assert parse("GOLD Sell Stop 4305.00-4308.50\nTP 4295.00 (RR 1:1.43)\nSL 4312.00").kind=="STOP"
END="\n━━━\n💎 𝗡𝗔𝗠𝗘 │ #AB005\n━━━\n🔁 2 GOLD 🟢 BUY trades running\n#AB005 · 4350.81 ➜ +40.2 pips · ⏳ TP1 · ⏳ TP2"
NEWSMSG=[
 ("⚡ 𝗘𝗡𝗧𝗥𝗬 𝗔𝗖𝗧𝗜𝗩𝗔𝗧𝗘𝗗 ⚡\n\n🔴 XAUUSD SELL — price is in our entry zone\n📍 Entry zone ➜ 4346.61 – 4349.93\n🛑 SL ➜ 4354.61 │ 🎯 TP1 ➜ 4342.61",None),
 ("🛡 𝗧𝗥𝗔𝗗𝗘 𝗨𝗣𝗗𝗔𝗧𝗘 🛡\n\n🟢 XAUUSD BUY is +40.1 pips in profit 🔥\n👉 Zone එකේ 4350.81 entry එක profit වලින් close කර ගන්න, අනිත් entries hold කර ගන්න !",None),
 ("🎯 𝗧𝗔𝗥𝗚𝗘𝗧 𝟭 𝗛𝗜𝗧 ✅\n\n🔴 XAUUSD SELL\n✅ TP1 ➜ 4328.99\n👉 Zone එකේ 4332.99 entry එක profit වලින් close කර ගන්න\n⏭ Next ➜ TP2 4323.35 (+96.4)","CANCEL"),
 ("🏆 𝗔𝗟𝗟 𝗧𝗔𝗥𝗚𝗘𝗧𝗦 𝗛𝗜𝗧 🏆\n\n🟢 XAUUSD BUY","CANCEL"),
 ("❌ 𝗦𝗧𝗢𝗣 𝗟𝗢𝗦𝗦 𝗛𝗜𝗧\n\n🟢 XAUUSD BUY closed ➜ 4359.50","CANCEL"),
 ("🚫 𝗦𝗜𝗚𝗡𝗔𝗟 𝗖𝗔𝗡𝗖𝗘𝗟𝗟𝗘𝗗\n\n🟢 XAUUSD BUY 4333.72 – 4329.80\n👉 Delete the pending orders / don't enter.","CANCEL"),
 ("⚠️ 𝗖𝗟𝗢𝗦𝗘 𝗡𝗢𝗪\n\n🟢 XAUUSD BUY\n👉 Close @ market ➜ 4360.74","CLOSE"),
 ("🔄 𝗖𝗟𝗢𝗦𝗘 𝗡𝗢𝗪\n\n🔴 XAUUSD SELL\nWe do not hold both directions, so this SELL ends here.","CLOSE"),
 ("🔄 DIRECTION CHANGE · guide\n\n🟢 XAUUSD BUY\nSELL #AB007 is now active\nIf you hold it, keep your stop loss on.","CLOSE"),
 ("🛡 𝗠𝗢𝗩𝗘 𝗦𝗟 𝗧𝗢 𝗕𝗥𝗘𝗔𝗞𝗘𝗩𝗘𝗡 🛡\n\n🟢 XAUUSD BUY\n👉 New SL ➜ 4308.16 (entry)","BREAKEVEN"),
 ("✏️ SIGNAL UPDATED\n\n🔴 XAUUSD SELL — the entry of this signal changed\nEntry zone ➜ 4388.69 – 4391.69\nSL ➜ 4396.69\nTP ➜ 4378.69 · 4372.69",None),
 ("👀 HEADS UP\n\nXAUUSD SELL #AB003 is still running.\nA BUY setup #AB004 was just posted at 4381.34 – 4384.34.\n👉 we close this SELL there",None),
 ("🔥 𝗥𝗨𝗡𝗡𝗜𝗡𝗚 +𝟯𝟬𝟬 𝗣𝗜𝗣𝗦 🔥\n\n🟢 XAUUSD BUY from 4308.16\n🛡 SL at breakeven ✅\n🎯 TP3 33% done",None)]
@pytest.mark.parametrize('t,do',NEWSMSG)
def test_news(t,do):
    for x in (t,t+END): assert parse(x) is None and parse_command(x)==do
def test_partial_close(): assert parse_command("CLOSE NOW\nhalf of the trade") is None
def test_news_in_action(h):
    assert "OPENED" in h.handle(1,SIG,2); n=len(h.m.sent)
    for i,(t,do) in enumerate(NEWSMSG):
        if do in (None,"CANCEL"): assert h.handle(100+i,t+END,2,1) is None and len(h.m.sent)==n     # quiet, trades untouched
    assert "CLOSE" in h.handle(200,NEWSMSG[7][0]+END,2,1) and len(h.m.sent)==n+2
def test_practice_limits(h):
    wide=SIG.replace('4346','4340'); h.cfg.practice_loss_per_signal=30; h.cfg.practice_loss_per_day=100
    assert "OPENED" in h.handle(1,wide,2)
def test_practice_limits_never_on_real_money(h):
    wide=SIG.replace('4346','4340'); h.cfg.practice_loss_per_signal=30; h.cfg.practice_loss_per_day=100
    h.m.demo=2; h.cfg.real_account=77
    assert "your limit is $10.00" in h.handle(1,wide,2) and not h.m.sent
def test_waiting_order_removed_when_target_was_reached_without_us(h):
    h.m.bid,h.m.ask=4351.8,4352; assert 'WAITING' in h.handle(1,SIG,2)
    seen=[]; h.broker.manage=lambda tickets,cmd: seen.append((len(tickets),cmd)) or "cancelled 1"
    assert "cancelled" in h.handle(2,NEWSMSG[2][0]+END,2,1) and seen==[(2,"CANCEL")]

# --- learning by itself (learn.py) ---
import learn, random
from learn import Book, outcome, losing_kinds
from broker import mt5_time
def bars(t0,*ohlc): return [dict(time=t0-t0%60+60*(i+1),open=o,high=hi,low=lo,close=cl,spread=0) for i,(o,hi,lo,cl) in enumerate(ohlc)]
BUY=parse("GOLD Buy Now 4350-4346\nTP 4360\nTP 4366\nTP 4390\nSL 4340"); SELL=parse("GOLD Sell Now 4350-4354\nTP 4340\nTP 4334\nSL 4360")
T0=1_800_000_000
@pytest.mark.parametrize('s,b,orders,want',[
 (BUY,[(4350,4351,4349,4351),(4351,4361,4350,4360),(4360,4367,4359,4366)],(),1.3),      # both targets
 (BUY,[(4350,4361,4349,4360),(4360,4360,4339,4340)],(),0.0),                            # target 1, then the stop
 (BUY,[(4350,4351,4339,4340)],(),-1.0),
 (BUY,[(4350,4367,4339,4340)],(),-1.0),                                                 # not sure which came first: a loss
 (SELL,[(4350,4351,4339,4340),(4340,4341,4333,4334)],(),1.3),
 (SELL,[(4350,4361,4349,4360)],(),-1.0),
 (BUY,[(4350,4351,4349,4351),(4351,4352,4350,4352),(4355,4356,4354,4355)],[(T0+150,"CLOSE")],0.5),
 (BUY,[(4350,4351,4349,4351),(4355,4356,4354,4355),(4355,4356,4345,4346)],[(T0+90,"BREAKEVEN")],0.0)])
def test_outcome(s,b,orders,want):
    st,r,_=outcome(s,T0,bars(T0,*b),.01,orders); assert st=="done" and r==pytest.approx(want)
def test_outcome_not_traded_or_open():
    assert outcome(BUY,T0,[],.01)[0]=="open"
    assert outcome(BUY,T0,bars(T0,(4350,4351,4349,4350)),.01)[0]=="open"
    assert outcome(BUY,T0,bars(T0,(4361,4362,4360,4361)),.01)[0]=="none"
    up=bars(T0,(4355,4356,4354,4355),(4355,4356,4349,4350),(4350,4370,4350,4370))
    assert outcome(BUY,T0,up,.01)[:2]==("done",pytest.approx(1.3))                      # waited at 4350, then won
    assert outcome(BUY,T0,up,.01,[(T0+100,"CANCEL")])[0]=="none"
def rowset(mean,n,seed=3,side="BUY"):
    g=random.Random(seed); return [(dict(side=side,part="Asia",trend=None,before=None,stop="big"),g.gauss(mean,1)) for _ in range(n)]
def test_needs_strong_proof():
    assert losing_kinds(rowset(-.6,60))==[]                                             # clear, but too few
    assert ("side","BUY") in losing_kinds(rowset(-.6,200))
    assert losing_kinds(rowset(.1,400))==[] and losing_kinds(rowset(-.05,150))==[]
    assert losing_kinds(rowset(-.6,200)+rowset(.5,40,4))==[]                            # it got better: trade again
def book(h,tmp_path,mean,n=200):
    b=Book(h.broker,h.cfg,tmp_path/'learn'); b.use_channel(5); g=random.Random(1); h.broker.mt5.TIMEFRAME_M1=1; h.broker.mt5.copy_rates_range=lambda *a:None
    for i in range(n):
        b.see(i+1,RRSIG,time.time()-864000+i*3600); b.db.execute("UPDATE notes SET state='done',size=.002,trend='with',result=?,ended=? WHERE msg=?",(g.gauss(mean,1),mt5_time()-800000+i*3600,i+1))
    b.db.commit(); b.study(); h.book=b; return b
def test_skips_only_what_loses(h,tmp_path):
    book(h,tmp_path,-.7); assert "learned" in h.handle(9001,SIG,2) and not h.m.sent
def test_good_signals_are_never_skipped(h,tmp_path):
    b=book(h,tmp_path,.2); assert b.bad==[] and "OPENED" in h.handle(9001,SIG,2)
def test_learning_not_used_on_real_money(h,tmp_path):
    book(h,tmp_path,-.7); h.m.demo=2; h.cfg.real_account=77; assert "OPENED" in h.handle(9001,SIG,2)
def test_learning_mistake_never_stops_a_trade(h,tmp_path):
    b=book(h,tmp_path,-.7); b.expects_loss=lambda s:1/0; assert "OPENED" in h.handle(9001,SIG,2)
def test_book_from_messages(h,tmp_path):
    b=Book(h.broker,h.cfg,tmp_path/'learn2'); b.use_channel(7); when=time.time()-7200; start=int(mt5_time(when))
    b.see(1,RRSIG,when); b.see(1,RRSIG,when); b.see(2,"nice day",when); b.see(3,"CLOSE NOW\nXAUUSD BUY",when+180,1)
    allb=bars(start,*[(4350.5,4351,4349,4350.5)]*3,*[(4355.5,4356,4355,4355.5)]*60)
    h.broker.mt5.TIMEFRAME_M1=1; h.broker.mt5.copy_rates_range=lambda n,tf,a,z:[x for x in allb if a<=x["time"]<=z]
    si=h.m.symbol_info; h.m.symbol_info=lambda n:(lambda i:i and N(**vars(i),point=.01))(si(n))
    assert len(b.unfinished())==1; b.finish(*b.unfinished()[0]); st,r=b.db.execute("SELECT state,result FROM notes").fetchone()
    assert st=="done" and 0<r<1 and b.study()==1 and b.unfinished()==[]

# --- pictures for the window (build 24) ---
def test_picture_and_old_database(h,tmp_path):
    import sqlite3
    f=tmp_path/'old'; d=sqlite3.connect(f)
    d.executescript("""CREATE TABLE notes(chat INTEGER, msg INTEGER, time REAL, signal TEXT, state TEXT, tries INTEGER, trend TEXT, size REAL, result REAL, ended REAL, PRIMARY KEY(chat, msg));
      CREATE TABLE orders(chat INTEGER, msg INTEGER, about INTEGER, time REAL, do TEXT, PRIMARY KEY(chat, msg));CREATE TABLE read(chat INTEGER PRIMARY KEY, last INTEGER);""")
    now=time.time(); sig=__import__('json').dumps(vars(parse(RRSIG)))
    d.execute("INSERT INTO notes VALUES(5,1,?,?, 'done',0,'with',.002,1.4,?)",(now-90000*3,sig,mt5_time(now)-1000)); d.execute("INSERT INTO notes VALUES(5,2,?,?, 'done',0,'with',.002,1.4,?)",(now-1,sig,mt5_time(now)-1000)); d.commit(); d.close()
    b=Book(h.broker,h.cfg,f); b.use_channel(5)
    assert len(b.unfinished())==2 and b.unfinished()[0][0]==2                        # looked up again for the dollars, newest first
    allb=bars(int(mt5_time(now-1)),*[(4350.5,4351,4349,4350.5)],*[(4355,4368,4354,4366)]*9)
    h.broker.mt5.TIMEFRAME_M1=1; h.broker.mt5.copy_rates_range=lambda n,tf,a,z:[x for x in allb if a<=x["time"]<=z+900]
    si=h.m.symbol_info; h.m.symbol_info=lambda n:(lambda i:i and N(**vars(i),point=.01))(si(n))
    b.finish(*b.unfinished()[0]); p=b.picture()
    assert list(p["items"])==["2"] and p["items"]["2"]["state"]=="done" and 20<p["items"]["2"]["usd"]<30 and p["won"]==1 and len(p["line"])==1     # only from today
    Book(h.broker,h.cfg,f).use_channel(5)                                            # opening it again changes nothing
    assert b.db.execute("SELECT COUNT(*) FROM notes WHERE state='done'").fetchone()[0]==1 and b.newest_symbol()=="GOLD"
def test_window_understands_signals():
    import panel
    s=panel.signal_of(RRSIG); assert s==dict(side="BUY",symbol="GOLD",start=4350.81,sl=4341.5,goals=[4360.81,4366.81])
    assert panel.signal_of("good morning") is None and panel.signal_of("GOLD BUY now") is None
def test_signal_is_noted_at_once(h,tmp_path):
    b=Book(h.broker,h.cfg,tmp_path/'n'); b.use_channel(5); h.book=b; h.handle(9,SIG,90)
    assert "9" in b.picture()["items"] and abs(b.picture()["items"]["9"]["at"]-(time.time()-90))<3

def test_real_limit_is_20_also_for_old_settings(tmp_path):
    new=tmp_path/'new.ini'; c=load_config(new); assert (c.max_loss_per_signal,c.max_loss_per_day,c.real_account)==(20,20,0)
    old=tmp_path/'old.ini'; old.write_text("[bot]\nplace_trades = yes\nmax_loss_per_signal = 10\nmax_loss_per_day = 20\nreal_account = 0\n")
    c=load_config(old); assert (c.max_loss_per_signal,c.max_loss_per_day,c.real_account,c.practice_loss_per_signal)==(20,20,0,30)
    own=tmp_path/'own.ini'; own.write_text("[bot]\nmax_loss_per_signal = 5\n"); assert load_config(own).max_loss_per_signal==5
    now=tmp_path/'now.ini'; now.write_text("[bot]\nmax_loss_per_signal = 10\nlimits_version = 2\n"); assert load_config(now).max_loss_per_signal==10

# --- channels page (build 26) ---
def channel_book(h,tmp_path):
    b=Book(h.broker,h.cfg,tmp_path/'ch'); b.use_channel(5,'First'); now=time.time()
    for i,(usd,risk) in enumerate([(26,14),(-14,14),(-30,30),(40,28),(-6,6)]):
        b.see(i+1,RRSIG,now-90000*(9-i)); b.db.execute("UPDATE notes SET state='done',result=?,usd=?,risk=?,ended=? WHERE msg=?",(usd/risk,usd,risk,i,i+1))
    b.see(9,RRSIG,now); b.db.execute("UPDATE notes SET state='none' WHERE msg=9"); b.db.commit(); return b
def test_channel_report(h,tmp_path):
    b=channel_book(h,tmp_path); r=b.report(5)
    assert (r['name'],r['signals'],r['unopened'],r['high'],r['low'],r['limit'])==('First',6,1,30,6,20)
    assert (r['all']['total'],r['all']['won'],r['all']['lost'],r['all']['fall'])==(16,2,3,-44) and (r['rule']['total'],r['rule']['traded'])==(6,3)
    assert r['trouble'] is None and r['looking']
def test_old_channels_are_kept(h,tmp_path):
    b=channel_book(h,tmp_path); b.use_channel(6,'Second'); b.use_channel(6,'Second, new name')
    c=b.channels(); assert [(x['name'],x['now']) for x in c]==[('Second, new name',True),('First',False)] and c[1]['all']['total']==16
def test_says_when_it_cannot_read(h,tmp_path):
    b=Book(h.broker,h.cfg,tmp_path/'c2'); b.use_channel(7,'Odd'); 
    for i in range(6): b.see(i+1,f"XAUUSD BUY NOW 43{i}5\nTp open",time.time())
    b.see(50,"GOLD do not buy now 4350 sl 4340 tp 4360",time.time()); b.see(51,"We like gold this week and may buy it on Monday after the news, stay safe everyone",time.time())
    assert b.report(7)['trouble'] is None                                       # not before everything was looked at once
    b.read_until(60); t=b.report(7)['trouble']; assert (t['read'],t['of'],t['why'])==(0,6,'no stop loss') and len(t['samples'])==5
    for i in range(30): b.see(100+i,RRSIG,time.time())
    assert b.report(7)['trouble'] is None                                       # mostly read: fine
    e=Book(h.broker,h.cfg,tmp_path/'c3'); e.use_channel(8,'Pics'); e.read_until(9); [e.passed(time.time(),i%2==0) for i in range(40)]
    assert 'pictures' in e.report(8)['trouble']['why']
