# $1 folder, $2 port: the whole app (start.py) with pretend Telegram and MT5
S=/tmp/claude-0/s/288371877688/scratchpad; D=$S/$1; rm -rf $D; mkdir -p $D; cp "/home/claude/Dragora Signal Reader Bot"/* $D/ 2>/dev/null; cd $D; rm -f settings.ini updates.ini
sed -i 's/allow_reuse_address = False/allow_reuse_address = True/' panel.py; sed -i "s#^PORT = 8765#PORT = $2#" panel.py; sed -i 's#https://www.dragora.lk/api/shop/reseller?app=signalbot#http://127.0.0.1:9944/#; s/^EVERY = 60/EVERY = 3/' account.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$S/upf exec python3 start.py
