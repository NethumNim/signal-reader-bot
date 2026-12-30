"""python make_release.py "what changed" build label  -> raises BUILD and writes release.json"""
import hashlib,json,re,sys
from pathlib import Path
d=Path('/home/claude/Dragora Signal Reader Bot'); sys.dont_write_bytecode=True
names=eval(re.search(r'ALLOWED = (\{.*?\})',(d/'start.py').read_text(),re.S)[1])
if len(sys.argv)>2: (d/'BUILD').write_text(sys.argv[2])
b=int((d/'BUILD').read_text())
label=sys.argv[3]; h=d/'panel.html'; h.write_text(re.sub(r'const LABEL="[^"]*"','const LABEL="%s"'%label,h.read_text(),count=1))
f={n:hashlib.sha256((d/n).read_bytes()).hexdigest() for n in sorted(names) if (d/n).exists()}
(d/'release.json').write_text(json.dumps(dict(build=b,version=sys.argv[1],label=label,files=f),indent=1))
