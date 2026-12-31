import {NeutralToneMapping,AdditiveBlending,BufferAttribute,BufferGeometry,CanvasTexture,CapsuleGeometry,CatmullRomCurve3,Color,CylinderGeometry,DirectionalLight,ExtrudeGeometry,Group,Mesh,MeshBasicMaterial,MeshPhysicalMaterial,MeshStandardMaterial,PCFSoftShadowMap,PerspectiveCamera,PMREMGenerator,PointLight,Points,PointsMaterial,Raycaster,Scene,Shape,SphereGeometry,Sprite,SpriteMaterial,TorusGeometry,Vector2,Vector3,WebGLRenderer,CircleGeometry,BoxGeometry,BackSide,NormalBlending} from 'three'
import {RoundedBoxGeometry as RB} from 'three/addons/geometries/RoundedBoxGeometry.js'
import {Reflector} from 'three/addons/objects/Reflector.js'

export function start(host,{calm=false}={}){
 let rd;try{rd=new WebGLRenderer({antialias:true,alpha:true,powerPreference:'low-power',failIfMajorPerformanceCaveat:!window.STAGE_TEST})}catch{return null}
 const gl=rd.getContext(),info=gl.getExtension('WEBGL_debug_renderer_info'),name=info?gl.getParameter(info.UNMASKED_RENDERER_WEBGL):''
 if(!window.STAGE_TEST&&/swiftshader|basic render|llvmpipe/i.test(name)){rd.dispose();return null}
 let dpr=Math.min(devicePixelRatio||1,1.75);rd.setPixelRatio(dpr);rd.toneMapping=NeutralToneMapping;rd.toneMappingExposure=.95;rd.shadowMap.enabled=true;rd.shadowMap.type=PCFSoftShadowMap
 host.append(rd.domElement)
 const sc=new Scene(),pm=new PMREMGenerator(rd);sc.environment=pm.fromScene((()=>{ // a photo studio: dark room, soft light boxes
  const e=new Scene(),room=new Mesh(new BoxGeometry(30,16,30),new MeshBasicMaterial({color:0x11142a,side:BackSide}));e.add(room)
  const box=(w,h,c,i,x,y,z)=>{const m=new Mesh(new BoxGeometry(w,h,.1),new MeshBasicMaterial({color:new Color(c).multiplyScalar(i)}));m.position.set(x,y,z);m.lookAt(0,0,0);e.add(m)}
  box(11,5,0xffffff,7,-3,7.6,5);box(2.2,11,0x9fd4ff,6,-13,1,3);box(2.2,11,0xb7a2ff,6,13,1,2);box(9,1.1,0xffffff,5,2,3,14);box(16,3,0x3b5bff,3,0,2,-14);box(20,20,0x0a0c1c,1,0,-7.9,0);return e})(),.015).texture;sc.environmentIntensity=.95
 const cam=new PerspectiveCamera(25,1,.1,80)
 const key=new DirectionalLight(0xfff4e8,1.9);key.position.set(-3,7,7);key.castShadow=true;key.shadow.mapSize.set(1536,1536);Object.assign(key.shadow.camera,{left:-8,right:8,top:7,bottom:-4});key.shadow.radius=9;key.shadow.bias=-.0008;sc.add(key,key.target)
 const mag=new PointLight(0x8a5cff,30,18,1.8),cy=new PointLight(0x22d3ff,34,18,1.8),vi=new PointLight(0x7b5cff,40,18,1.8);sc.add(mag,cy,vi)
 const P=(c,o={})=>new MeshPhysicalMaterial({color:c,roughness:.28,clearcoat:1,clearcoatRoughness:.12,...o})
 const shell=P(0xe6eaf4,{roughness:.42,clearcoat:1,clearcoatRoughness:.06}),steel=P(0xa7adbd,{metalness:1,roughness:.3,clearcoat:.2}),glass=P(0x05060d,{roughness:.05,clearcoatRoughness:.02}),amber=P(0xffa928,{emissive:0xff8a00,emissiveIntensity:.9}),gold=P(0xffc64a,{metalness:1,roughness:.36,clearcoat:.1,emissive:0xd98a10,emissiveIntensity:.3}),line=new MeshStandardMaterial({color:0x9a7bff,emissive:0x7b4dff,emissiveIntensity:1.8}),up=P(0x12b98a,{emissive:0x00d08a,emissiveIntensity:.5,roughness:.12,metalness:.25}),down=P(0xd42a5b,{emissive:0xff2458,emissiveIntensity:.42,roughness:.12,metalness:.25})
 const put=(p,g,m,x=0,y=0,z=0,sh=true)=>{const o=new Mesh(g,m);o.position.set(x,y,z);o.castShadow=sh;o.receiveShadow=sh;p.add(o);return o}
 const dot=(()=>{const c=document.createElement('canvas');c.width=c.height=128;const g=c.getContext('2d'),r=g.createRadialGradient(64,64,0,64,64,64);r.addColorStop(0,'#fff');r.addColorStop(.25,'#ffffff90');r.addColorStop(1,'#ffffff00');g.fillStyle=r;g.fillRect(0,0,128,128);return new CanvasTexture(c)})()
 const glow=(p,c,s,x=0,y=0,z=0,o=.8)=>{const q=new Sprite(new SpriteMaterial({map:dot,color:c,transparent:true,opacity:o,blending:AdditiveBlending,depthWrite:false}));q.scale.setScalar(s);q.position.set(x,y,z);p.add(q);return q}
 const rr=(w,h,q)=>{const p=new Shape(),x=-w/2,y=-h/2,Q=Math.PI/2;p.moveTo(0,y);[[x+w-q,y+q,-Q],[x+w-q,y+h-q,0],[x+q,y+h-q,Q],[x+q,y+q,2*Q]].forEach(([a,b,t])=>{for(let k=0;k<=12;k++){const u=t+Q*k/12;p.lineTo(a+q*Math.cos(u),b+q*Math.sin(u))}});return p}
 const ext=(w,h,q,d,b)=>new ExtrudeGeometry(rr(w,h,q),{depth:d,bevelEnabled:true,bevelSize:b,bevelThickness:b,bevelSegments:6,curveSegments:20})
 const all=new Group();sc.add(all)
 /* stage */
 const floor=new Group();all.add(floor);put(floor,new CylinderGeometry(6.2,6.5,.3,96),P(0x0a0e2c,{roughness:.46,metalness:.35,clearcoat:.25,clearcoatRoughness:.5}),0,-.16,0)
 const mir=new Reflector(new CircleGeometry(6.18,96),{textureWidth:640,textureHeight:320,multisample:2,clipBias:.002});mir.rotation.x=-Math.PI/2;mir.position.y=.004;mir.material.transparent=true;mir.material.depthWrite=false
 mir.material.vertexShader=mir.material.vertexShader.replace('varying vec4 vUv;','varying vec4 vUv;varying vec2 q;').replace('vUv = textureMatrix','q=position.xy;vUv = textureMatrix')
 mir.material.fragmentShader=`uniform vec3 color;uniform sampler2D tDiffuse;varying vec4 vUv;varying vec2 q;void main(){vec2 u=vUv.xy/vUv.w;vec4 c=vec4(0.);for(int i=-2;i<=2;i++)for(int j=-1;j<=1;j++)c+=texture2D(tDiffuse,u+vec2(float(i)*.0016,float(j)*.0042));c/=15.;float f=smoothstep(6.1,2.6,length(q));gl_FragColor=vec4(c.rgb,c.a*.62*f);
 #include <colorspace_fragment>
 }`;floor.add(mir)
 const ring=(r,t,c,i,y)=>{const m=new MeshBasicMaterial({color:new Color(c).multiplyScalar(i)}),o=put(floor,new TorusGeometry(r,t,12,128),m,0,y,0,false);o.rotation.x=Math.PI/2;return o},r1=ring(6.22,.022,0x5cc8ff,1.5,0),r2=ring(4.6,.008,0x8f7bff,1.4,.012),r3=ring(2.2,.012,0x6fe3ff,1.5,.014)
 const under=glow(all,0x7a4dff,17,0,-.6,-3.4,.3),warm=glow(all,0x7a4dff,9,3.8,1.6,-3.6,.34),cool=glow(all,0x19b9ff,9,-4,1.6,-3.6,.42)
 /* robot */
 const robot=new Group(),bot=new Group();all.add(bot);bot.add(robot)
 put(robot,new RB(2.3,2.02,1.72,8,.62),shell);put(robot,ext(1.74,1.16,.44,.02,.06),steel,0,-.02,.795);put(robot,ext(1.66,1.08,.41,.03,.05),glass,0,-.02,.83)
 const eyeM=new MeshBasicMaterial({color:new Color(0xdff3ff).multiplyScalar(1.25)}),eyes=[-.36,.36].map(x=>{const e=put(robot,new SphereGeometry(.17,32,20),eyeM,x,.12,.94,false);e.scale.set(.74,1.08,.22);return e})
 const pts=[[-.46,0],[-.2,0],[-.08,.12],[.09,-.13],[.2,0],[.46,0]].map(p=>new Vector3(p[0],p[1]-.33,.94))
 for(let i=0;i<5;i++){const a=pts[i],b=pts[i+1],o=put(robot,new CapsuleGeometry(.03,a.distanceTo(b),4,8),line,0,0,0,false);o.position.copy(a).add(b).multiplyScalar(.5);o.quaternion.setFromUnitVectors(new Vector3(0,1,0),b.clone().sub(a).normalize())}
 const ears=[-1,1].map(s=>{const e=put(robot,new CylinderGeometry(.36,.36,.2,40),steel,s*1.2,-.02,0);e.rotation.z=Math.PI/2;const r=put(robot,new TorusGeometry(.25,.022,12,48),new MeshBasicMaterial({color:new Color(s<0?0x5cd4ff:0x9b82ff).multiplyScalar(1.4)}),s*1.31,-.02,0,false);r.rotation.y=Math.PI/2;return r})
 put(robot,new CylinderGeometry(.2,.26,.1,32),steel,0,1.03,0);put(robot,new CylinderGeometry(.045,.055,.42,16),steel,0,1.24,0);put(robot,new SphereGeometry(.16,32,20),amber,0,1.5,0);const lamp=glow(robot,0xffb03a,.95,0,1.5,0,.6)
 /* Telegram */
 const tg=new Group();all.add(tg);{const d=put(tg,new CylinderGeometry(1,1,.28,72),P(0x0c80e6,{roughness:.2,emissive:0x0060d0,emissiveIntensity:.3}));d.rotation.x=Math.PI/2;put(tg,new TorusGeometry(.95,.065,16,72),P(0x35a8ff),0,0,.13);const s=new Shape();[[-.6,.02],[.6,.48],[.38,-.48],[.02,-.21],[-.17,-.38],[-.2,-.11]].forEach((p,i)=>i?s.lineTo(...p):s.moveTo(...p));s.closePath();put(tg,new ExtrudeGeometry(s,{depth:.12,bevelEnabled:true,bevelSize:.025,bevelThickness:.03,bevelSegments:3}),P(0xffffff),-.02,0,.13)}
 /* gold prices as bars */
 const N=16,market=new Group();all.add(market);const candles=[...Array(N)].map((_,i)=>{const g=new Group();g.position.set((i-(N-1)/2)*.33,0,0);market.add(g);const b=put(g,new RB(.2,1,.2,2,.012),up),w=put(g,new CylinderGeometry(.011,.011,1,6),up);return{g,b,w,y:.8,h:.4,wy:.8,wh:.8,ty:.8,th:.4,twy:.8,twh:.8,up:true}}),tip=glow(market,0xffffff,.9,0,0,.2,.8)
 /* gold */
 const spark=()=>glow(all,0xbfe6ff,.34,0,0,0,.95)
 const coins=[]
 const bars=new Group();all.add(bars);bars.position.set(-3.2,0,2.1);[[0,.16,0],[.3,.16,.7],[.15,.47,.35]].forEach(([x,y,z],i)=>{const s=new Shape();s.moveTo(-.29,-.13);s.lineTo(.29,-.13);s.lineTo(.2,.13);s.lineTo(-.2,.13);s.closePath();const q=new ExtrudeGeometry(s,{depth:1.05,bevelEnabled:true,bevelSize:.022,bevelThickness:.022,bevelSegments:4});q.translate(0,0,-.52);q.rotateY(Math.PI/2);const b=put(bars,q,gold,x,y,z);b.rotation.y=.4+i*.35})
 /* messages and orders in the air */
 const way=(a,b,h)=>new CatmullRomCurve3([a,a.clone().lerp(b,.5).add(new Vector3(0,h,.6)),b]),inWay=way(new Vector3(-3.7,1.75,.5),new Vector3(-1.1,1.5,.7),1),outWay=way(new Vector3(1.1,1.5,.7),new Vector3(3,1.3,.6),.9)
 const letter=c=>{const g=new Group();put(g,new RB(.4,.25,.03,2,.012),P(c,{emissive:c,emissiveIntensity:.55}),0,0,0,false);glow(g,c,.9,0,0,0,.45);return g}
 const fly=[0,.5].map(o=>{const m=letter(0x5cc8ff);all.add(m);return{m,o,w:inWay}}).concat([.25,.75].map(o=>{const m=letter(0xffd27a);all.add(m);return{m,o,w:outWay,out:true}}))
 /* sparks */
 const K=46,pos=new Float32Array(K*3),col=new Float32Array(K*3),pal=[0x3fd8ff,0x8f7bff,0xb79bff,0xffd27a].map(c=>new Color(c));for(let i=0;i<K;i++){pos.set([(Math.random()-.5)*15,Math.random()*5,(Math.random()-.5)*7-1],i*3);pal[i%4].toArray(col,i*3)}
 const sg=new BufferGeometry();sg.setAttribute('position',new BufferAttribute(pos,3));sg.setAttribute('color',new BufferAttribute(col,3));all.add(new Points(sg,new PointsMaterial({size:.055,map:dot,vertexColors:true,transparent:true,depthWrite:false,blending:AdditiveBlending})))
 const burst=[...Array(26)].map((_,i)=>{const c=spark();c.material.color.set([0x6fe3ff,0xb79bff,0xffd27a][i%3]);c.visible=false;return{c,v:new Vector3(),t:9}})
 let W=0,H=0,mode='off',alive=false,trade=false,yaw=0,spin=0,drag=null,mx=0,my=0,hop=0,turn=0,blink=0,next=3,raf=0,last=0,slow=0,seen=0,t=0,still=calm,open=1,touched=performance.now()
 function size(){const w=host.clientWidth,h=host.clientHeight;if(!w||!h||w===W&&h===H)return;W=w;H=h;rd.setSize(w,h);cam.aspect=w/h;const D=12.4;cam.position.set(0,2.75,D);cam.lookAt(0,1.44,0);cam.updateProjectionMatrix();const hw=Math.tan(cam.fov*Math.PI/360)*D*cam.aspect,tall=w<700;all.position.x=tall?0:hw-Math.min(7,hw*.56);all.scale.setScalar(tall?Math.min(.8,hw/6.3):Math.min(1,hw*.56/5.6));all.position.y=tall?-.55:0;key.target.position.x=all.position.x;key.position.x=all.position.x-3;mag.position.set(all.position.x+5,2.5,3);cy.position.set(all.position.x-5,2.5,3);vi.position.set(all.position.x,4.6,-3);one()}
 const ray=new Raycaster(),v2=new Vector2(),hit=e=>{const r=host.getBoundingClientRect();v2.set((e.clientX-r.left)/r.width*2-1,1-(e.clientY-r.top)/r.height*2);ray.setFromCamera(v2,cam);return ray.intersectObject(robot,true).length>0}
 function cheer(){touched=performance.now();hop=.6;turn=Math.PI*2;for(const b of burst){b.c.visible=true;b.t=0;b.c.position.set((Math.random()-.5)*1.2,2.4,.4);b.v.set((Math.random()-.5)*5,4+Math.random()*3,Math.random()*2.4)}go()}
 host.addEventListener('pointerdown',e=>{drag={x:e.clientX,y:e.clientY,on:hit(e),yaw};host.setPointerCapture(e.pointerId)})
 host.addEventListener('pointermove',e=>{if(drag){yaw=Math.max(-.7,Math.min(.7,drag.yaw+(e.clientX-drag.x)/260));go()}else host.style.cursor=hit(e)?'pointer':'grab'})
 const end=e=>{if(!drag)return;if(drag.on&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<6)cheer();drag=null};host.addEventListener('pointerup',end);host.addEventListener('pointercancel',()=>drag=null)
 addEventListener('pointermove',e=>{mx=e.clientX/innerWidth*2-1;my=e.clientY/innerHeight*2-1;touched=performance.now()},{passive:true})
 function draw(dt){t+=dt;const k=1-Math.exp(-dt*5);if(!drag)yaw*=1-Math.min(1,dt*.9);const sleepy=mode==='off'
  all.rotation.y+=(yaw+(still?0:mx*.07)-all.rotation.y)*k;hop=Math.max(0,hop-dt*1.3);const q=turn*k*.8;turn-=q;spin+=q
  bot.scale.setScalar(1.24);bot.position.y=1.46+Math.sin(t*1.7)*(sleepy?.02:.09)+Math.sin(hop*Math.PI)*.8;robot.rotation.y+=((sleepy?0:mx*.42)-robot.rotation.y)*k;robot.rotation.x+=((sleepy?.18:my*.16)-robot.rotation.x)*k;bot.rotation.y=spin;robot.rotation.z=Math.sin(t*1.1)*.025
  if(t>next){blink=.14;next=t+2.4+Math.random()*3}blink=Math.max(0,blink-dt);open+=((sleepy?.1:blink>0?.08:1)-open)*Math.min(1,dt*28);eyes.forEach(e=>e.scale.y=1.08*open);lamp.material.opacity=sleepy?.12:.55+Math.sin(t*3)*.25
  tg.position.set(-3.9,1.75+Math.sin(t*1.3)*.13,0);tg.rotation.y=.42+Math.sin(t*.8)*.22;tg.rotation.x=Math.sin(t*.9)*.06
  market.position.set(3.9,.02,-.2);market.rotation.y=-.3;for(const c of candles){for(const p of['y','h','wy','wh'])c[p]+=(c['t'+p]-c[p])*k;c.b.position.y=c.y;c.b.scale.y=c.h;c.w.position.y=c.wy;c.w.scale.y=c.wh;c.b.material=c.w.material=c.up?up:down}
  const l=candles[N-1];tip.position.set(l.g.position.x,l.up?l.y+l.h/2:l.y-l.h/2,.2);tip.material.color.set(l.up?0x5dffc0:0xff6b8b);tip.scale.setScalar(.85+Math.sin(t*4)*.2)
  for(const c of coins){c.c.rotation.y=t*1.1+c.p;c.c.position.y=c.y+(c.y>1?Math.sin(t*1.2+c.p)*.16:.04+Math.abs(Math.sin(t*1.2+c.p))*.08)}
  for(const f of fly){const u=(t*.3+f.o)%1,on=alive&&(!f.out||trade);f.m.visible=on;if(on){f.w.getPoint(u,f.m.position);f.m.rotation.set(Math.sin(u*6)*.3,u*4,.2);f.m.scale.setScalar(Math.max(.01,Math.sin(u*Math.PI))**.5)}}
  for(let i=0;i<K;i++){pos[i*3+1]+=dt*(.16+i%5*.05);if(pos[i*3+1]>5.4)pos[i*3+1]=0}sg.attributes.position.needsUpdate=true
  for(const b of burst)if(b.c.visible){b.t+=dt;b.v.y-=dt*9.5;b.c.position.addScaledVector(b.v,dt);b.c.material.opacity=Math.max(0,1-b.t/1.5);if(b.t>1.8)b.c.visible=false}
  r2.rotation.z=t*.2;const g=sleepy?.35:1;under.material.opacity=.3*g;warm.material.opacity=(.24+Math.sin(t)*.06)*g;cool.material.opacity=(.24+Math.cos(t*.8)*.06)*g;rd.toneMappingExposure+=((sleepy?.5:.95)-rd.toneMappingExposure)*k;rd.render(sc,cam)}
 const one=()=>{if(W&&(still||!raf)){for(let i=0;i<30;i++)draw(.05)}}
 const shown=()=>!document.hidden&&host.isConnected&&host.clientWidth>0
 function frame(n){raf=0;if(!shown())return;const lim=!document.hasFocus()&&!window.STAGE_TEST?90:n-touched<12000?15:38,dt=n-last;if(dt<lim){raf=requestAnimationFrame(frame);return}last=n
  if(lim>15)seen=0;else if(dt<400&&++seen>12){slow=slow*.95+dt*.05;if(seen>70&&slow>40){seen=0;slow=16;if(dpr>1){dpr=Math.max(1,dpr-.4);rd.setPixelRatio(dpr);rd.setSize(W,H)}else if(mir.visible){mir.visible=false}else if(rd.shadowMap.enabled){rd.shadowMap.enabled=false;key.castShadow=false}else{still=true;return}}}
  draw(Math.min(.1,dt/1000));raf=requestAnimationFrame(frame)}
 function go(){size();if(still)return one();if(!raf&&shown()){last=performance.now();raf=requestAnimationFrame(frame)}}
 new ResizeObserver(go).observe(host);document.addEventListener('visibilitychange',go);rd.domElement.addEventListener('webglcontextlost',e=>{e.preventDefault();host.dispatchEvent(new Event('gone'))})
 go();return{go,cheer,state(s){const was=mode+trade;mode=s.on?'live':'off';alive=!!s.on;trade=!!s.trade;if(was!==mode+trade&&still)one()},
  bars(b){if(!b||b.length<N)return;const l=b.slice(-N),hi=Math.max(...l.map(x=>x[2])),lo=Math.min(...l.map(x=>x[3])),y=p=>.3+(p-lo)/((hi-lo)||1)*3;l.forEach((x,i)=>{const c=candles[i],a=y(x[1]),z=y(x[4]);c.ty=(a+z)/2;c.th=Math.max(.09,Math.abs(a-z));c.twy=(y(x[2])+y(x[3]))/2;c.twh=Math.max(.1,y(x[2])-y(x[3]));c.up=x[4]>=x[1]});if(still)one()}}}
