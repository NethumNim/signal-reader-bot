import base64
b=lambda f:base64.b64encode(open(f,'rb').read()).decode()
open('/home/claude/Dragora Signal Reader Bot/panel.html','w').write(open('/tmp/panel.v7.html').read().replace('__FONT__',b('/tmp/r3/node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2')).replace('@@SPRITE@@',b('/tmp/r3/sprite.webp')).replace('@@ICON@@',b('/tmp/icon64.png')))
