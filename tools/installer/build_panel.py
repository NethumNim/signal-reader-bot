import base64
f=base64.b64encode(open('/tmp/npmf/node_modules/@fontsource-variable/red-hat-display/files/red-hat-display-latin-wght-normal.woff2','rb').read()).decode()
open('/home/claude/Dragora Signal Reader Bot/panel.html','w').write(open('/tmp/panel.v4.html').read().replace('__FONT__',f))
