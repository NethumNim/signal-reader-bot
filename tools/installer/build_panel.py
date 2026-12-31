import base64,json
b=lambda f:base64.b64encode(open(f,'rb').read()).decode()
t=open('/tmp/panel.v10.html').read().replace('__FONT__',b('/tmp/r3/node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2')).replace('@@SPRITE@@',b('/tmp/r3/sprite.webp')).replace('@@ICON@@',b('/tmp/icon64.png'))
t=t.replace('@@STAGE@@',open('/tmp/stage/stage.min.js').read().replace('</script','<\\/script').replace('__TOKEN__',''))
open('/home/claude/Dragora Signal Reader Bot/panel.html','w').write(t)
