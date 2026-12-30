import base64
b=lambda f:base64.b64encode(open(f,'rb').read()).decode()
s=open('/home/claude/installer/setup.source.html').read()
s=s.replace('220','400')
for k,f in {'__FONT__':'/tmp/r3/node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2','@@SPRITE@@':'/tmp/r3/sprite_big.webp','@@ICON@@':'/tmp/icon64.png'}.items(): s=s.replace(k,b(f))
open('/home/claude/installer/setup.html','w').write(s)
