import sys; sys.path.insert(0,'.'); sys.dont_write_bytecode=True
from signal_parser import parse,Unclear
S="GOLD BUY 4350-4348\nSL 4346\nTP1 4353\nTP2 4356"
BAD={ # must never become a trade
'cancel':"Cancel the GOLD BUY 4350, SL 4346, TP 4353",'cancelled':"CANCELLED\n"+S,'ignore':"Ignore this one:\n"+S,'do not':"Do not take this trade\n"+S,"don't buy":"Don't buy gold now! 4350 SL 4346 TP 4353",
'if':"If price breaks 4352 then BUY GOLD 4352 SL 4346 TP 4358",'when':"BUY GOLD when it breaks above 4355\nSL 4346\nTP 4360",'after':"Buy gold after 4355 breakout SL 4346 TP 4360",'wait':"GOLD BUY 4350 wait for my confirmation\nSL 4346\nTP 4353",
'example':"Example of a signal:\n"+S,'yesterday':"Yesterday we sent GOLD BUY 4350 SL 4346 TP 4353",'question':"Should I buy gold at 4350 with SL 4346 and TP 4353?",'exit':"Exit gold buy 4350 now, SL 4346 TP 4353",'closed manually':"Gold buy 4350 sl 4346 tp 4353 close now",
'sl hit':"GOLD BUY 4350 SL 4346 ❌ stopped out TP 4353",'updated sl':"GOLD BUY running, move SL 4350 TP 4356",'two sides':"GOLD BUY 4350 or SELL 4360 SL 4346 TP 4353",'invalid':"INVALID\n"+S,'possible':"Possible gold buy 4350 sl 4346 tp 4353 get ready",'get ready':"Get ready! GOLD BUY soon 4350 SL 4346 TP 4353"}
GOOD={'plain':S,'footer':S+"\n\nDo not risk more than 1% of your account. Not financial advice.",'pips':"GOLD BUY 4350\nSL 4346 (40 pips)\nTP1 4353 (+30 pips)\nTP2 4356 (60 pips)",'now':"XAUUSD BUY NOW @ 4350\nStop loss: 4346\nTake profit 1: 4353\nTake profit 2: 4356",'emoji':"🔥GOLD BUY NOW🔥\n\nEntry: 4350 - 4348\n\n🎯 TP 1: 4353\n🎯 TP 2: 4356\n🎯 TP 3: OPEN\n\n🛑 SL: 4346\n\nUse proper lot size, don't over trade",
'sell':"Sell Gold 4350/4352 Sl 4356 Tp 4347 Tp 4344",'limit':"GOLD BUY LIMIT 4340 SL 4335 TP 4345 TP 4350",'comma':"XAU/USD BUY 4,350.5 SL 4,346 TP 4,353.2",'spaces':"G O L D buy 4350 sl 4346 tp 4353",'risk':"GOLD BUY 4350 SL 4346 TP 4353 TP 4356\nRisk 1%",'after tp1':S+"\nMove SL to entry after TP1"}
for n,g in(('MUST NOT TRADE',BAD),('SHOULD TRADE',GOOD)):
    print('---',n)
    for k,t in g.items():
        try: r=parse(t); r='chat' if r is None else 'TRADE %s %s %s %s'%(r.side,r.entry,r.sl,r.tps)
        except Unclear as e: r='refused: %s'%e
        ok=(not r.startswith('TRADE')) if g is BAD else r.startswith('TRADE'); print('ok ' if ok else 'BAD',k.ljust(16),r)
