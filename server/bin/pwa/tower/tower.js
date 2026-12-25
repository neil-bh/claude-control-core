/* tower.js: the Tower view of Claude Control's map (0.68.0), the third way to draw the live sessions beside Orbits
   and Office. A cutaway building rendered in Blender (tools/tower-art/), one room per state, and one robot per
   session placed in the same 3D space the building was rendered in (tower.json carries the camera's matrix). The robot
   is CC, the astro buddy of the 2D mascot (white helmet, dark visor, ear pods and sleeves in the colour it wears); it has no legs and
   hovers on a thruster, so its "walk" frames are a glide and its anchor is the floor under it, not its feet:

     Control room  needs input      the robot waves, a coral "!" over its head, the room's alarm glows
     Workshop      working          the robot works at a floating panel; its helpers are small robots beside it
     Lounge        idle             ready for a request
     Charging bay  quiet 10 min+    asleep on a charging pad (an ended session too, dimmer)

   The owner is part of the workforce (0.100.0) and, since 0.103.0, a modelled boss (boss.webp, built in Blender like the robots:
   a teal suit, coral tie, headset, watch). It stands at the far end of the control room with the name tag beside the robots'
   tags. Calm: it idles, sips coffee, checks a tablet, conducts an invisible orchestra or paces; while sessions need you it
   checks its watch, takes calls, waves its arms and paces faster, with an "N waiting" bubble; a session that finishes or
   asks for you gets a cheer or a point. Which move, and when, is a pure function of the clock (nothing jitters); with
   reduced motion it stands still. Since 0.104.0 it also walks the building (see "the boss walks the building" below). It is not a session: it is not in bots(), a click on it opens nothing.

   A session that changes state walks to the lift, rides it and walks to its new room. This script is part of the page (board_tower.py puts it
   there) but fetches its pictures only when Tower is chosen. Drawn on a plain 2D canvas: no WebGL anywhere, so it is the same on a
   phone, in the Android app's WebView and in the Windows app. It draws about 30 frames a second while it is on
   screen and sleeps when the tab is hidden, the panel is off screen or another map style is chosen. With reduced
   motion (or ?still=1) nothing moves: one still frame per change, each robot in its room with a state badge.
   The same information is in a visually hidden list of links under the canvas, for screen readers and the keyboard.
   Data, tooltips and what a click does all come from the page (window.boardApp), exactly as the other two views. */
(function(){'use strict';
if(window.boardTower)return;
var BASE='/pwa/tower/',VQ='';
function boot(){
var A=window.boardApp,root=document.documentElement,box=document.getElementById('skyb');if(!A||!box||window.boardTower)return;
try{VQ='?v='+encodeURIComponent(String(A.state().ver||''))}catch(e){}
var U=new URLSearchParams(location.search),RMQ=window.matchMedia?matchMedia('(prefers-reduced-motion: reduce)'):null;
function still(){return !!(RMQ&&RMQ.matches)||U.get('still')==='1'}
var cv=document.createElement('canvas');cv.id='tower';cv.setAttribute('role','img');cv.setAttribute('aria-label','Tower: a building with a room per state and a robot per session. The same sessions are listed after this picture.');
var list=document.createElement('ul');list.id='towerlist';list.className='tw-sr';list.setAttribute('aria-label','Sessions in the tower');
box.appendChild(cv);box.appendChild(list);
var g=cv.getContext('2d'),W=0,H=0,DPR=1;
var META=null,IM={},failed=false;
var ROOMS={control:'Control room',workshop:'Workshop',lounge:'Lounge',dock:'Charging bay'},QUIET=600;
var FONT='ui-sans-serif,system-ui,sans-serif';
var C={},dark=true,L=null,LN='',SC=1,OX=0,OY=0,K=40,FR={},FB={};
var bots={},car={z:0,floor:0,state:'open',from:0,to:0,t0:0,dur:1,since:0},sparks=[],hits=[],frames=0,synced=false,focusId=null,hoverId=null;
var on=false,vis=true,raf=0,last=0,prev=0;

/* ---------- assets ---------- */
function img(name){var o=IM[name];if(o)return o;o=IM[name]={im:new Image(),ok:false};
  o.im.onload=function(){o.ok=true;render()};o.im.onerror=function(){if(name.indexOf('gemini')!==0)failed=true;render()};  /* without Gemini's sheet CC stands in */o.im.src=BASE+name+'.webp'+VQ;return o}
function loadMeta(){if(META||loadMeta.q)return;loadMeta.q=1;
  fetch(BASE+'tower.json'+VQ).then(function(r){if(!r.ok)throw new Error('http '+r.status);return r.json()}).then(function(j){META=j;j.robots.frames.forEach(function(n,i){FR[n]=i});if(j.boss)j.boss.frames.forEach(function(n,i){FB[n]=i});render()}).catch(function(){failed=true;render()})}
function bgName(){return 'tower-'+LN+'-'+(dark?'night':'day')}
function ready(){return !!(META&&L&&img(bgName()).ok&&img('robots').ok&&img('boss').ok&&img('robots-glow').ok&&img('robots-wear').ok&&img('lift').ok)}

/* ---------- colours and theme ---------- */
function css(v){return getComputedStyle(root).getPropertyValue(v).trim()}
function readColours(){['bg','panel','line','fg','fg2','mut','work','need','idle','warn','accent','h1','h2','h3','h4','h5','gm'].forEach(function(k){C[k]=css('--'+k)||'#888888'});
  var m=/^#?([0-9a-f]{6})$/i.exec(C.bg),n=m?parseInt(m[1],16):0;dark=!m||((n>>16&255)*0.299+(n>>8&255)*0.587+(n&255)*0.114)<128}
function rgba(hex,a){var h=String(hex).replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];var n=parseInt(h,16)||0;return 'rgba('+(n>>16&255)+','+(n>>8&255)+','+(n&255)+','+a+')'}
var HT={explorer:'h1',implementer:'h2',reviewer:'h3',verifier:'h4'};
function hcol(t){return C[HT[t]||(/^Gemini /.test(t)?'gm':'h5')]}

/* ---------- which room, and where in it ---------- */
function roomOf(s){var st=s.state;if(st==='needs-input')return 'control';if(st==='working')return 'workshop';if(st==='ended')return 'dock';return A.now()-s.since>QUIET?'dock':'lounge'}
function stateCol(s){return s.state==='needs-input'?C.need:s.state==='working'?(A.longOp(s)?C.warn:C.work):C.idle}
var LIT={need:'#ff6471',work:'#3fe79a',warn:'#ffbe45',idle:'#c4d6ff',accent:'#6ba4ff'};
function eyeCol(s){return s.state==='needs-input'?LIT.need:s.state==='working'?(A.longOp(s)?LIT.warn:LIT.work):LIT.idle}
function floorOf(r){return L.rooms[r].floor}
function sideOf(r){return L.rooms[r].x<L.shaft[0]?-1:1}
var LY=1.75,OWNW=1.5;
function landing(r){return {x:sideOf(r)<0?L.shaft[0]-0.6:L.shaft[1]+0.6,y:LY,z:floorOf(r)*L.fh}}
function carX(){return (L.shaft[0]+L.shaft[1])/2}
/* n places in a room: one row while it fits, then staggered rows; the robots shrink before they overlap. In the
   charging bay the first sleepers take the pads the building was drawn with. The tall building (a phone held upright)
   has narrower rooms, so there the robots stand closer and shrink sooner: three workers share one row, each with its
   helpers tucked in beside it (helperHome), where they used to stand in two rows on top of each other. */
function slots(r,n){var o=[],rx=L.rooms[r].x,x0=rx+0.7,x1=rx+L.rw-0.7,z=floorOf(r)*L.fh,i;
  if(sideOf(r)<0)x1-=0.75;else x0+=0.75;
  if(r==='control'){if(sideOf(r)<0)x0+=OWNW;else x1-=OWNW}   /* the owner's desk takes the far end of the control room */
  if(r==='dock'){var pn=L.pads.n,gap=(L.rw-0.8)/pn,take=Math.min(n,pn),from=sideOf(r)<0?0:pn-1,step=sideOf(r)<0?1:-1;
    for(i=0;i<take;i++)o.push({x:rx+0.4+gap*(from+step*i+0.5),y:L.pads.y,z:z,sc:0.86,pw:gap,pad:true});n-=take;if(!n)return o}
  if(!n)return o;
  var use=x1-x0,tall=LN==='tall',need=r==='workshop'?(tall?1.4:2.0):(tall?1.2:1.45),per=Math.max(1,Math.floor(use/need)),rows=Math.min(3,Math.ceil(n/per));per=Math.ceil(n/rows);
  var ys=r==='dock'?[0.85,0.35,1.4]:rows===1?[tall&&r==='workshop'?1.7:1.05]:rows===2?[1.55,0.6]:[1.8,1.1,0.4];
  for(i=0;i<n;i++){var row=Math.floor(i/per),inRow=row<rows-1?per:n-per*(rows-1),col=i-row*per,pitch=use/Math.max(inRow,rows>1?per:1),
    x=x0+use/2+(col-(inRow-1)/2)*pitch+(rows>1?(row%2?0.22:-0.22)*pitch:0);
    o.push({x:x,y:ys[row],z:z,sc:Math.max(0.55,Math.min(1,pitch/(r==='workshop'?1.75:1.2)))*(tall&&rows>1?0.85:1),pw:pitch})}
  return o}
function hash(s){var h=0;for(var i=0;i<s.length;i++)h=(h*31+s.charCodeAt(i))|0;return Math.abs(h%1000)/1000}

/* ---------- the model: follow the page's state ---------- */
function sync(snap){var S=A.state(),by={},seen={},now=performance.now();snap=snap||still()||!synced;
  S.sessions.forEach(function(s){var r=roomOf(s);(by[r]=by[r]||[]).push(s)});
  Object.keys(by).forEach(function(r){var a=by[r].slice().sort(function(p,q){return p.project<q.project?-1:p.project>q.project?1:p.id<q.id?-1:1}),sl=slots(r,a.length);
    a.forEach(function(s,i){var b=bots[s.id],h=sl[i];seen[s.id]=1;
      if(!b){b=bots[s.id]={id:s.id,x:h.x,y:h.y,z:h.z,sc:h.sc,room:r,st:'home',alpha:snap?1:0,seed:hash(s.id),h:{},face:1,crates:0,cheer:0};
        if(!snap){var ld=landing(r);b.x=ld.x;b.y=ld.y;b.st='walkhome'}}
      if(!snap&&b.s&&b.s.state!==s.state)ownerNote(b.s.state,s.state);
      b.s=s;b.want=r;b.home=h;b.gone=0;
      if(snap){b.room=r;b.x=h.x;b.y=h.y;b.z=h.z;b.st='home';b.alpha=1;b.carry=false;b.moving=false}
      else if(b.room!==r){if(b.st==='home'||b.st==='walkhome'){b.st='toland';b.carry=r==='workshop'&&b.room!=='control';b.crates=0}}
      else if(b.st==='home'&&Math.hypot(b.x-h.x,b.y-h.y)>0.04)b.st='walkhome';
      else if(b.st==='toland'||b.st==='wait')b.st='walkhome';
      helpers(b,snap,now)})});
  Object.keys(bots).forEach(function(id){var b=bots[id];if(seen[id])return;if(snap){delete bots[id];return}if(!b.gone)b.gone=now});
  synced=true;listSync(S)}
function helpers(b,snap,now){var live={},hs=b.s.helpers||[];
  hs.slice(0,3).forEach(function(d,j){var m=b.h[d.aid];live[d.aid]=1;
    if(!m){m=b.h[d.aid]={aid:d.aid,x:b.x,y:b.y,st:'home',alpha:1,seed:hash(String(d.aid)),face:1};
      if(!snap&&b.st==='home'){var ld=landing(b.room);m.x=ld.x;m.y=ld.y;m.st='in';m.alpha=0;m.carry=true}}
    m.d=d;m.n=j;m.out=0});
  Object.keys(b.h).forEach(function(aid){var m=b.h[aid];if(live[aid])return;
    if(snap){delete b.h[aid];return}
    if(!m.out){m.out=now;m.st='cheer';m.carry=false;b.cheer=now+850;var q=bots[b.id];
      for(var i=0;i<10;i++)sparks.push({x:(m.x+q.x)/2,y:Math.min(m.y,q.y),z:q.z+1.25*q.sc,vx:(Math.random()-0.5)*1.6,vz:0.6+Math.random()*1.4,t0:now,col:hcol(m.d.type)});
      if(sparks.length>120)sparks.splice(0,sparks.length-120)}})}
var HOFF=[[-0.66,-0.4],[0.7,-0.45],[0.05,-0.72]],HTALL=[[-0.6,-0.2],[0.4,-0.3],[-0.16,-0.4]],HSC=0.56,HSCT=0.5;
function helperHome(b,m){var tall=LN==='tall',o=(tall?HTALL:HOFF)[m.n%3];return {x:b.x+o[0]*b.sc*(!tall&&b.room==='workshop'&&m.n===1?1.5:1),y:Math.max(0.12,b.y+o[1]*b.sc)}}

/* ---------- movement ---------- */
function walk(e,tx,ty,dt,v){var dx=tx-e.x,dy=ty-e.y,d=Math.hypot(dx,dy),st=(v||2.3)*dt;
  if(d<=st){e.x=tx;e.y=ty;e.moving=false;return true}
  e.x+=dx/d*st;e.y+=dy/d*st;e.moving=true;if(Math.abs(dx)>0.02)e.face=dx>0?1:-1;return false}
var CARSPOT=[[-0.42,0],[0.42,0.05],[0,0.45],[-0.3,-0.4],[0.35,-0.4]];
function ease(p){return p<0.5?2*p*p:1-Math.pow(-2*p+2,2)/2}
function step(now,dt){var ids=Object.keys(bots),riders=[],waiters=[],busy=false,i;
  /* the lift */
  if(car.state==='move'){var p=(now-car.t0)/car.dur;if(p>=1){car.z=car.to*L.fh;car.floor=car.to;car.state='open';car.since=now}else car.z=(car.from+(car.to-car.from)*ease(p))*L.fh}
  ids.forEach(function(id){var b=bots[id],h=b.home,ld;
    if(b.gone){b.alpha=Math.max(0,1-(now-b.gone)/500);if(b.alpha<=0)delete bots[id];return}
    if(b.alpha<1)b.alpha=Math.min(1,b.alpha+dt*3);
    b.sc+=((h.sc||1)-b.sc)*Math.min(1,dt*5);
    switch(b.st){
    case 'walkhome':if(walk(b,h.x,h.y,dt)){b.st='home';if(b.carry){b.carry=false;b.crates=1}}break;
    case 'toland':ld=landing(b.room);if(walk(b,ld.x,ld.y,dt))b.st='wait';break;
    case 'wait':b.moving=false;if(b.want===b.room){b.st='walkhome';break}waiters.push(b);
      if(car.state==='open'&&car.floor===floorOf(b.room)){b.st='board';b.spot=countIn()}break;
    case 'board':busy=true;var sp=CARSPOT[(b.spot||0)%5];if(walk(b,carX()+sp[0],LY+sp[1],dt))b.st='ride';break;
    case 'ride':b.moving=false;b.z=car.z;riders.push(b);
      if(car.state==='open'&&floorOf(b.want)===car.floor){b.st='alight';b.room=b.want;b.z=car.floor*L.fh}break;
    case 'alight':ld=landing(b.room);if(Math.abs(b.x-carX())<L.shaft[1]-L.shaft[0])busy=true;if(walk(b,ld.x,ld.y,dt))b.st=b.want===b.room?'walkhome':'wait';break;
    default:b.moving=false}
    if(b.st!=='ride')b.z+=(floorOf(b.room)*L.fh-b.z)*Math.min(1,dt*12);
    Object.keys(b.h).forEach(function(aid){var m=b.h[aid],t=helperHome(b,m);
      if(m.st==='cheer'){m.moving=false;m.face=b.x>=m.x?1:-1;if(now-m.out>850)m.st='out';return}
      if(m.st==='out'){var q=landing(b.room);walk(m,q.x,q.y,dt,2.8);m.alpha=Math.max(0,1-(now-m.out-850)/900);if(m.alpha<=0)delete b.h[aid];return}
      if(m.alpha<1)m.alpha=Math.min(1,m.alpha+dt*3);
      if(walk(m,t.x,t.y,dt,b.st==='home'?2.6:3.2)&&m.st==='in'){m.st='home';if(m.carry){m.carry=false;b.crates=Math.min(3,b.crates+1)}}})});
  var fl={busy:busy,count:0};if(L.rooms.control){fl.count=countIn();bossStep(now,dt,riders,waiters,fl);busy=fl.busy}
  function countIn(){var n=0;ids.forEach(function(id){var q=bots[id];if(q&&(q.st==='board'||q.st==='ride'))n++});if(ME.mode==='route'&&(ME.ph==='board'||ME.ph==='ride'))n++;return n}
  if(car.state==='open'&&!busy&&now-car.since>320){var to=null;
    for(i=0;i<riders.length&&to===null;i++)if(floorOf(riders[i].want)!==car.floor)to=floorOf(riders[i].want);
    for(i=0;i<waiters.length&&to===null;i++)if(floorOf(waiters[i].room)!==car.floor)to=floorOf(waiters[i].room);
    if(to!==null){car.state='move';car.from=car.floor;car.to=to;car.t0=now;car.dur=650+Math.abs(to-car.floor)*900}}
  sparks=sparks.filter(function(q){return now-q.t0<900})}

/* ---------- drawing ---------- */
function P(x,y,z){var m=L.m;return [OX+(m.o[0]+x*m.x[0]+y*m.y[0]+z*m.z[0])*SC,OY+(m.o[1]+x*m.x[1]+y*m.y[1]+z*m.z[1])*SC]}
var tint={},tintN=0;
function tinted(col,fi,gl){gl=gl||'robots-glow';var key=gl+'/'+col+'/'+fi,c=tint[key];if(c)return c;if(tintN>=96){tint={};tintN=0}
  var R=META.robots,cw=R.cell[0],ch=R.cell[1];c=document.createElement('canvas');c.width=cw;c.height=ch;var x=c.getContext('2d');
  x.drawImage(IM[gl].im,(fi%R.cols)*cw,Math.floor(fi/R.cols)*ch,cw,ch,0,0,cw,ch);x.globalCompositeOperation='source-in';x.fillStyle=col;x.fillRect(0,0,cw,ch);
  tint[key]=c;tintN++;return c}
/* What a robot wears: its ear pods, sleeves, shoulder balls and cuffs are baked teal on the sheet; robots-wear.webp
   holds the same parts as grey shading (alpha = where they show). The colour is multiplied into that shading and the result
   laid over the robot, so the shell and gloves stay white and the cuffs stay a shade darker. One small canvas per colour
   and frame, kept. A session wears what its 2D figure wears: its own colour when the page's state gives it one
   (s.colour), else the page's accent; a helper wears its type's colour. */
var worn={},wornN=0,HEX=/^#[0-9a-f]{3}([0-9a-f]{3})?$/i;
function wearCol(s){return HEX.test(s.colour||'')?s.colour:C.accent}
function wearing(col,fi){var key=col+'/'+fi,c=worn[key];if(c)return c;if(wornN>=160){worn={};wornN=0}
  var R=META.robots,cw=R.cell[0],ch=R.cell[1],sx=(fi%R.cols)*cw,sy=Math.floor(fi/R.cols)*ch,im=IM['robots-wear'].im;c=document.createElement('canvas');c.width=cw;c.height=ch;var x=c.getContext('2d');
  x.drawImage(im,sx,sy,cw,ch,0,0,cw,ch);x.globalCompositeOperation='multiply';x.fillStyle=col;x.fillRect(0,0,cw,ch);x.globalCompositeOperation='destination-in';x.drawImage(im,sx,sy,cw,ch,0,0,cw,ch);
  worn[key]=c;wornN++;return c}
/* Gemini's helpers are a different robot (gemini.webp, same frames and cell as CC's sheet; it wears no session colour).
   The plate on its chest is blank in the art: the model is written on it here (H, C, Ne, Ar), at the spot tower.json holds
   for the frame (none while it faces away or carries), never mirrored with the figure. CC stands in until the sheet loads. */
function gemReady(){return !!(META&&META.gemini&&img('gemini').ok&&img('gemini-glow').ok)}
function gemLetter(model,fi,p,q,flip,alpha,col){var G=META.gemini,at=G.chest&&G.chest[fi],d=A.glyph&&A.glyph(model);if(!at||!d)return;
  var x=p[0]+(flip?-1:1)*(at[0]-G.anchor[0])*q,y=p[1]+(at[1]-G.anchor[1])*q,s=Math.max(0.75,2.5*q);  /* never under about 7 px tall */
  g.save();g.globalAlpha=alpha;g.translate(x,y);if(s>2.5*q){g.fillStyle='#0b1020';g.beginPath();g.arc(0,0,8.5*s,0,6.283);g.fill()}
  g.scale(s,s);g.translate(-48,-72);g.strokeStyle=col;g.lineWidth=2.2;g.lineCap='round';g.lineJoin='round';g.stroke(new Path2D(d));g.restore()}
function sprite(name,x,y,z,sc,flip,alpha,col,ga,wc,gem){var fi=FR[name]||0,R=META.robots,cw=R.cell[0],ch=R.cell[1],p=P(x,y,z),q=K/R.ppu*sc;
  g.save();g.translate(p[0],p[1]);if(flip)g.scale(-1,1);g.globalAlpha=alpha;
  g.drawImage(IM[gem?'gemini':'robots'].im,(fi%R.cols)*cw,Math.floor(fi/R.cols)*ch,cw,ch,-R.anchor[0]*q,-R.anchor[1]*q,cw*q,ch*q);
  if(wc)g.drawImage(wearing(wc,fi),-R.anchor[0]*q,-R.anchor[1]*q,cw*q,ch*q);
  if(col&&ga>0){var t=tinted(col,fi,gem?'gemini-glow':'');g.globalAlpha=alpha*Math.min(1,ga);g.drawImage(t,-R.anchor[0]*q,-R.anchor[1]*q,cw*q,ch*q);
    if(ga>0.5){g.globalCompositeOperation='lighter';g.globalAlpha=alpha*(ga-0.5)*0.9;g.drawImage(t,-R.anchor[0]*q,-R.anchor[1]*q,cw*q,ch*q);g.globalCompositeOperation='source-over'}}
  g.restore();return p}
function shadow(x,y,z,r,a){var p=P(x,y,z),rx=r*K,ry=rx*0.27;g.save();g.translate(p[0],p[1]);g.scale(1,ry/rx);
  var gr=g.createRadialGradient(0,0,rx*0.15,0,0,rx);gr.addColorStop(0,'rgba(2,4,12,'+(dark?0.55:0.3)*a+')');gr.addColorStop(1,'rgba(2,4,12,0)');g.fillStyle=gr;g.beginPath();g.arc(0,0,rx,0,6.283);g.fill();g.restore()}
function ring(x,y,z,r,col,a,lw,dash){var p=P(x,y,z);g.save();g.translate(p[0],p[1]);g.scale(1,0.27);g.strokeStyle=rgba(col,a);g.lineWidth=lw/0.6;if(dash)g.setLineDash(dash);g.beginPath();g.arc(0,0,r*K,0,6.283);g.stroke();g.restore()}
function rr(x,y,w,h,r){r=Math.min(r,h/2,w/2);g.beginPath();g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath()}
/* A tag's text: the whole name when it fits; else the name without its "SA › " style prefix, then without its last words
   ("family-game-night" > "family-game" > "family"); an ellipsis only when one word still does not fit. A robot that needs
   you, or is hovered or focused, keeps its whole name and is clipped only when even the whole line cannot hold it. */
function fit(text,max,full){if(full||g.measureText(text).width<=max)return clip(text,max);
  var base=text.replace(/^.*›\s*/,''),w=base.split(/(?=[-_ ])/),k;if(g.measureText(base).width<=max)return base;
  for(k=w.length-1;k>=1;k--){var t=w.slice(0,k).join('');if(g.measureText(t).width<=max)return t}
  return clip(w[0],max)}
function clip(text,max){if(g.measureText(text).width<=max)return text;while(text.length>2&&g.measureText(text+'…').width>max)text=text.slice(0,-1);return text+'…'}
/* the floating panel a working robot works at: scrolling lines of "code", a caret, a few rising motes */
function panel(b,t,col,calm){var sc=b.sc,px=LN==='tall'?0.7:0.74,p=P(b.x+px*sc,b.y-0.12,b.z+0.52*sc),w=(LN==='tall'?0.52:0.62)*K*sc,h=0.66*K*sc,x=p[0]-w*0.2,y=p[1]-h;
  g.save();g.translate(x,y);g.transform(1,-0.16,0,1,0,0);if(dark)g.globalCompositeOperation='lighter';
  var gr=g.createLinearGradient(0,0,0,h);gr.addColorStop(0,rgba(col,dark?0.2:0.3));gr.addColorStop(1,rgba(col,dark?0.07:0.12));g.fillStyle=gr;rr(0,0,w,h,3*sc);g.fill();
  g.strokeStyle=rgba(col,0.85);g.lineWidth=1;g.stroke();g.save();rr(1,1,w-2,h-2,3*sc);g.clip();
  var n=6,gap=h/n,off=calm?0:(t*0.9+b.seed*7)%1;g.fillStyle=rgba(col,0.9);
  for(var i=0;i<=n;i++){var k=Math.floor(t*0.9+b.seed*7)+i,lw=(0.35+0.55*hash('l'+k+b.id))*(w-8),yy=(i-off)*gap+gap*0.35;g.globalAlpha=0.35+0.5*hash('a'+k);g.fillRect(4,yy,lw,Math.max(1.2,gap*0.22))}
  g.restore();g.globalAlpha=1;
  if(!calm&&Math.floor(t*2.5)%2){g.fillStyle=rgba(col,1);g.fillRect(w-7,h-gap*0.6,3,Math.max(2,gap*0.3))}
  g.restore();
  /* the beam from the panel's foot */
  var f=P(b.x+px*sc,b.y-0.12,b.z);g.save();if(dark)g.globalCompositeOperation='lighter';var bg=g.createLinearGradient(0,f[1],0,p[1]);bg.addColorStop(0,rgba(col,0.34));bg.addColorStop(1,rgba(col,0));g.fillStyle=bg;
  g.beginPath();g.moveTo(f[0]-2,f[1]);g.lineTo(f[0]+2,f[1]);g.lineTo(x+w,p[1]-0.16*w);g.lineTo(x,p[1]);g.closePath();g.fill();
  ring(b.x+px*sc,b.y-0.12,b.z,0.16*sc,col,0.8,1.2);
  if(!calm)for(var j=0;j<4;j++){var ph=(t*0.5+j*0.25+b.seed)%1,mx=x+w*(0.15+0.7*hash('m'+j+b.id)),my=y-ph*h*0.55;g.fillStyle=rgba(col,(1-ph)*0.8);g.beginPath();g.arc(mx,my,1.3*sc,0,6.283);g.fill()}
  g.restore()}
function badge(x,y,r,col,kind){g.fillStyle=col;g.beginPath();g.arc(x,y,r,0,6.283);g.fill();g.strokeStyle=rgba(dark?'#05070c':'#ffffff',0.9);g.lineWidth=1.5;g.stroke();
  g.fillStyle=g.strokeStyle='#ffffff';g.lineWidth=Math.max(1.4,r*0.24);g.lineCap='round';
  if(kind==='need'){g.beginPath();g.moveTo(x,y-r*0.5);g.lineTo(x,y+r*0.1);g.stroke();g.beginPath();g.arc(x,y+r*0.5,r*0.13,0,6.283);g.fill()}
  else if(kind==='work'){g.beginPath();g.moveTo(x-r*0.3,y-r*0.45);g.lineTo(x+r*0.5,y);g.lineTo(x-r*0.3,y+r*0.45);g.closePath();g.fill()}
  else if(kind==='long'){g.beginPath();g.moveTo(x,y-r*0.5);g.lineTo(x,y);g.lineTo(x+r*0.38,y+r*0.2);g.stroke()}
  else if(kind==='sleep'){g.beginPath();g.moveTo(x-r*0.38,y-r*0.38);g.lineTo(x+r*0.38,y-r*0.38);g.lineTo(x-r*0.38,y+r*0.38);g.lineTo(x+r*0.38,y+r*0.38);g.stroke()}
  else{g.beginPath();g.moveTo(x-r*0.26,y-r*0.38);g.lineTo(x-r*0.26,y+r*0.38);g.moveTo(x+r*0.26,y-r*0.38);g.lineTo(x+r*0.26,y+r*0.38);g.stroke()}
  g.lineCap='butt'}
function drawBot(b,t,calm){var s=b.s,col=stateCol(s),sc=b.sc,asleep=b.room==='dock'&&b.st==='home',need=s.state==='needs-input',work=s.state==='working',home=b.st==='home';
  var cheer=b.cheer>performance.now(),name,ga,bob=0,flip=false,a=b.alpha*(s.state==='ended'?0.6:1);
  if(cheer){name='cheer';flip=false;var hh=null;Object.keys(b.h).forEach(function(k){if(b.h[k].st==='cheer')hh=b.h[k]});if(hh)flip=hh.x<b.x}
  else if(b.moving){name=(b.carry?'carry':'walk')+(calm?0:Math.floor(t*11+b.seed*8)%8);flip=b.face<0}
  else if(!home)name='stand';
  else if(need)name='wave'+(calm?1:Math.floor(t*7+b.seed*6)%6);
  else if(work)name='work'+(calm?1:Math.floor(t*7+b.seed*6)%6);
  else if(asleep)name='sleep';
  else{name='stand';bob=calm?0:Math.sin(t*1.7+b.seed*6)*0.012}
  ga=need?(calm?1:0.75+0.5*Math.sin(t*6+b.seed)):work?(calm?0.95:0.8+0.3*Math.sin(t*3.1+b.seed*6)):asleep?(s.state==='ended'?0.12:calm?0.3:0.24+0.12*Math.sin(t*1.2+b.seed*6)):0.8;
  if(asleep&&b.home.pad){var pc=s.state==='ended'?C.idle:C.work;ring(b.x,b.y,b.z,0.36,pc,calm?0.5:0.35+0.25*Math.sin(t*1.2+b.seed*6),2)}
  shadow(b.x,b.y,b.z,0.42*sc,a);
  if(need&&home){if(calm)ring(b.x,b.y,b.z,0.5*sc,col,0.8,2);else for(var i=0;i<2;i++){var ph=(t*0.7+i*0.5)%1;ring(b.x,b.y,b.z,(0.3+ph*0.55)*sc,col,(1-ph)*0.85,2)}}
  if(A.selected&&A.selected(s.project))ring(b.x,b.y,b.z,0.58*sc,C.accent,1,2,[5,4]);
  if(focusId===b.id||hoverId===b.id)ring(b.x,b.y,b.z,0.56*sc,dark?'#ffffff':C.fg,focusId===b.id?0.95:0.5,focusId===b.id?2.5:1.5);
  if(b.crates&&b.room==='workshop'&&home)for(var c=0;c<b.crates;c++)sprite('crate',b.x-(0.62+0.05*c)*sc,b.y+0.28-0.02*c,b.z+c*0.4*0.62*sc,0.62*sc,false,a,LIT.accent,0.9);
  var p=sprite(name,b.x,b.y,b.z+bob,sc,flip,a,eyeCol(s),ga,wearCol(s)),top=p[1]-1.86*K*sc;
  if(work&&home&&!cheer)panel(b,t,A.longOp(s)?(dark?LIT.warn:C.warn):(dark?LIT.accent:C.accent),calm);
  if(asleep&&!calm&&s.state!=='ended'){g.font='700 '+Math.max(8,Math.round(10*sc*K/40))+'px '+FONT;g.textAlign='center';g.textBaseline='middle';
    for(var z=0;z<3;z++){var zp=(t*0.33+z/3+b.seed)%1;g.fillStyle=rgba(dark?'#cfd8ff':C.fg2,(1-zp)*0.85);g.fillText('z',p[0]+(0.28+zp*0.3)*K*sc+Math.sin(zp*6)*2,p[1]-(1.15+zp*0.75)*K*sc)}}
  /* the state badge: always for "needs input", and for every robot on the still frame */
  var br=Math.max(5.5,Math.min(9,0.19*K*sc));
  if(need)badge(p[0]+0.36*K*sc,top+br*0.6+(calm?0:Math.sin(t*4+b.seed)*2),br,C.need,'need');
  else if(calm||(work&&A.longOp(s)))badge(p[0]+0.36*K*sc,(asleep?p[1]-1.2*K*sc:top+br*0.6),br*0.9,work?(A.longOp(s)?C.warn:C.work):C.idle,work?(A.longOp(s)?'long':'work'):asleep?'sleep':'idle');
  b.sx=p[0];b.sy=p[1];b.hw=0.46*K*sc;b.hh=(asleep?1.35:1.85)*K*sc;
  return p}
function drawHelper(b,m,t,calm){var sc=b.sc*(LN==='tall'?HSCT:HSC),col=hcol(m.d.type),stale=m.d.stale,name=m.st==='cheer'?'cheer':m.moving?(m.carry?'carry':'walk')+(calm?0:Math.floor(t*13+m.seed*8)%8):'work'+(calm?3:Math.floor(t*8+m.seed*6)%6);
  var flip=m.st==='cheer'||m.moving?m.face<0:m.x>b.x,a=m.alpha*b.alpha*(stale?0.55:1);
  shadow(m.x,m.y,b.z,0.4*sc,a);ring(m.x,m.y,b.z,0.36*sc,col,0.75*a,1.5);
  var gem=!!(A.isGem&&A.isGem(m.d.model))&&gemReady();
  var p=sprite(name,m.x,m.y,b.z,sc,flip,a,col,stale?0.4:calm?0.95:0.8+0.3*Math.sin(t*4+m.seed*6),gem?null:col,gem);
  if(gem)gemLetter(m.d.model,FR[name]||0,p,K/META.gemini.ppu*sc,flip,a,'#ffffff');
  m.sx=p[0];m.sy=p[1];m.hw=0.46*K*sc;m.hh=1.85*K*sc}

/* ---------- the owner: one more member of the workforce, at the far end of the control room ---------- */
var ME={own:true,alpha:1,st:'home',room:'control',s:{state:'owner'},sx:null,sy:null,hw:0,hh:0,tx0:null,px:0,pd:1,lt:0,ev:null,act:'idle',fr:'idle0',mode:'desk',kind:'desk',x:null,y:0,z:0,face:1,want:'control',ph:'',moving:false,cnt:0,done:0,cyc:0,vis:[],deskAt:0};
function meInfo(){var m={name:'You',colour:''};try{if(window.boardMe)m=window.boardMe()}catch(e){}return m}
function meName(){return String(meInfo().name||'You')}
function meCol(){var c=meInfo().colour;return /^#[0-9a-f]{3}([0-9a-f]{3})?$/i.test(c||'')?c:C.accent}
function waiting(){var n=0;try{A.state().sessions.forEach(function(s){if(s.state==='needs-input')n++})}catch(e){}return n}
function ownerSpot(){var rm=L.rooms.control,fx=sideOf('control')<0?rm.x+0.4+OWNW*0.5:rm.x+L.rw-0.4-OWNW*0.5;return {x:fx,y:1.2,z:rm.floor*L.fh}}
/* ---------- the boss walks the building (0.104.0) ----------
   He lives at his desk (mode 'desk'). From time to time, when nobody is waiting, he goes on a round (mode 'route', kind
   'calm'): out of the control room, by the lift, to a robot in two or three other rooms, where he stops for a few seconds
   (tablet, point or cheer, beside the robot, never on it), then back by the lift to the desk. When sessions need you he
   walks to the nearest one that needs input (kind 'wait', cycling through them), stands beside it with the alarm or point
   pose for 5 s and goes back to the desk. When is a pure function of the clock (a round starts in each BR-second slot at an
   offset hashed from the slot number). A route is a list of legs; the last leg is always the desk. Anything that changes
   the picture under him (nobody waits any more, a session needs you during a round, the layout switches, the tab was hidden)
   turns the route into "go back to the desk" or puts him on the desk at once, so he is never left off screen or in the lift.
   ?bossround=<s> sets the slot length (default 50), ?bossat=<room> makes a round include that room, ?boss=<move> pins a move at the desk. */
var BR=Math.max(2,Number(U.get('bossround'))||50),BAT=U.get('bossat'),BWALK=2.3;
function deskLeg(){var d=ownerSpot();return {room:'control',x:d.x,y:d.y,dur:0,desk:true}}
function bossReset(){ME.mode='desk';ME.kind='desk';ME.route=null;ME.i=0;ME.ph='';ME.px=0;ME.pd=1;ME.moving=false;ME.face=1;ME.want='control';ME.room='control';ME.deskAt=performance.now()/1000;
  if(L){var d=ownerSpot();ME.x=d.x;ME.y=d.y;ME.z=d.z}}
/* where he stands beside a robot: out to one side and a little in front of it, on the side that is clear of its work panel */
function standBeside(b,toward){var h=b.home,sc=h.sc||1,rm=L.rooms[b.room],dir=toward!=null?(toward<h.x?-1:1):(carX()<h.x?-1:1);
  if(b.room==='workshop')dir=h.x-1.0*sc>rm.x+0.45?-1:1;
  var x=Math.max(rm.x+0.35,Math.min(rm.x+L.rw-0.35,h.x+dir*0.95*sc));return {room:b.room,x:x,y:Math.max(0.3,h.y-0.45),fl:b.x<x,id:b.id}}
function bossStart(kind,route){ME.mode='route';ME.kind=kind;ME.route=route;ME.i=0;ME.ph='walk';ME.want=route[0].room;ME.cnt=(ME.cnt||0)+1;ME.vis=route.filter(function(l){return !l.desk}).map(function(l){return l.room})}
function planCalm(k){var by={},names,stops=[];
  Object.keys(bots).forEach(function(id){var b=bots[id];if(!b.gone&&b.st==='home'&&b.alpha>=1&&b.room!=='control'&&b.home)(by[b.room]=by[b.room]||[]).push(b)});
  names=Object.keys(by).sort(function(a,b){return hash('pr'+k+a)-hash('pr'+k+b)});
  var pin=BAT&&BAT!=='control'&&L.rooms[BAT]?BAT:null;
  if(pin)names=[pin].concat(names.filter(function(r){return r!==pin}));
  names.slice(0,hash('pn'+k)>0.5?3:2).forEach(function(r,j){
    if(!by[r]){var rm=L.rooms[r];stops.push({room:r,x:rm.x+L.rw*(sideOf(r)<0?0.7:0.3),y:1.3,fl:sideOf(r)>0,dur:3000,act:'tablet'});return}
    var a=by[r].sort(function(p,q){return hash('pb'+k+p.id)-hash('pb'+k+q.id)}),b=a[0],st=standBeside(b);
    st.act=['tablet','point','cheer','tablet'][Math.floor(hash('pa'+k+j)*4)%4];st.dur=3200+Math.floor(hash('pd'+k+j)*1500);stops.push(st)});
  if(!stops.length)return null;
  stops.sort(function(a,b){return floorOf(b.room)-floorOf(a.room)||(a.room<b.room?-1:1)});stops.push(deskLeg());return stops}
function planWait(){var d=ownerSpot(),a=[];
  Object.keys(bots).forEach(function(id){var b=bots[id];if(!b.gone&&b.st==='home'&&b.alpha>=1&&b.room==='control'&&b.s.state==='needs-input'&&b.home)a.push(b)});
  if(!a.length)return null;a.sort(function(p,q){return Math.abs(p.home.x-d.x)-Math.abs(q.home.x-d.x)||(p.id<q.id?-1:1)});
  var b=a[(ME.cyc||0)%a.length],st=standBeside(b,d.x);ME.cyc=(ME.cyc||0)+1;st.act=ME.cyc%2?'alarm':'point';st.dur=5000;return [st,deskLeg()]}
function bossBack(){if(ME.mode!=='route')return;ME.route=[deskLeg()];ME.i=0;ME.kind='back';ME.want='control';if(ME.ph==='dwell')ME.ph='walk'}
function bossDone(){var d=ownerSpot();ME.mode='desk';ME.kind='desk';ME.route=null;ME.ph='';ME.moving=false;ME.px=0;ME.pd=1;ME.room='control';ME.want='control';ME.x=d.x;ME.y=d.y;ME.z=d.z;ME.deskAt=performance.now()/1000;ME.done=(ME.done||0)+1}
/* one tick of the boss's walk; riders/waiters/flags are the lift's books (see step) */
function bossStep(now,dt,riders,waiters,flags){var c=now/1000,n=waiting(),T,ld,sp,pinned=!!U.get('boss')&&!BAT;
  if(ME.sa&&now-ME.sa>5000&&ME.mode==='route')bossReset();ME.sa=now;
  if(ME.x==null)bossReset();
  if(ME.mode==='desk'){ME.z=floorOf('control')*L.fh;
    if(still()||pinned)return;
    if(n>0){if(c-ME.deskAt>=4){var w=planWait();if(w)bossStart('wait',w)}return}
    var k=Math.floor(c/BR);if(k!==ME.pk&&c-k*BR>=BR*(0.2+0.3*hash('bo'+k))&&c-ME.deskAt>=2){ME.pk=k;var r=planCalm(k);if(r)bossStart('calm',r)}
    return}
  if(ME.kind==='calm'&&n>0)bossBack();
  T=ME.route[ME.i];if(!T){bossDone();return}
  if(ME.kind==='wait'&&!T.desk&&!(bots[T.id]&&bots[T.id].s&&bots[T.id].s.state==='needs-input'&&bots[T.id].st==='home'))bossBack();
  T=ME.route[ME.i];ME.want=T.room;
  function nextLeg(){if(T.desk){bossDone();return}ME.i++;ME.ph='walk';ME.want=ME.route[ME.i].room}
  switch(ME.ph){
  case 'walk':ME.z=floorOf(ME.room)*L.fh;if(T.room!==ME.room){ME.ph='toland';break}
    if(walk(ME,T.x,T.y,dt,BWALK)){if(T.desk)bossDone();else if(T.dur){ME.ph='dwell';ME.t1=now+T.dur}else nextLeg()}break;
  case 'dwell':ME.moving=false;if(now>=ME.t1)nextLeg();break;
  case 'toland':ME.z=floorOf(ME.room)*L.fh;ld=landing(ME.room);if(walk(ME,ld.x,ld.y,dt,BWALK))ME.ph='wait';break;
  case 'wait':ME.moving=false;waiters.push(ME);
    if(car.state==='open'&&car.floor===floorOf(ME.room)){ME.ph='board';ME.spot=flags.count}break;
  case 'board':flags.busy=true;sp=CARSPOT[(ME.spot||0)%5];if(walk(ME,carX()+sp[0],LY+sp[1],dt,BWALK))ME.ph='ride';break;
  case 'ride':ME.moving=false;ME.z=car.z;riders.push(ME);
    if(car.state==='open'&&floorOf(T.room)===car.floor){ME.ph='alight';ME.room=T.room;ME.z=car.floor*L.fh}break;
  case 'alight':ld=landing(ME.room);if(Math.abs(ME.x-carX())<L.shaft[1]-L.shaft[0])flags.busy=true;if(walk(ME,ld.x,ld.y,dt,BWALK))ME.ph='walk';break;
  default:ME.ph='walk'}}
/* what the boss does. Calm: idle, coffee, tablet, conduct, pace. Waiting on you: watch, phone, pace faster, alarm, facepalm,
   point. A session finishing is a cheer, one that needs you a point (an event lasts 1.7 s). The pick is a function of the clock
   (a new move every 4 s), so it never jitters; ?boss=<move> pins one (for looking at the sheet, and for the tests). */
var BSEG=4,LIM=0.34,PLAN={calm:['idle','coffee','tablet','conduct','pace','idle','coffee','conduct','tablet','pace'],
  need:['watch','phone','pace','alarm','watch','facepalm','point','phone','pace'],many:['alarm','pace','alarm','facepalm','phone','alarm','watch','pace']};
var SEQ={coffee:[0,0,1,2,2,2,1,0,0,0],watch:[0,1,2,2,2,1,2,2,1,0],point:[0,1,2,1,2,1,0,0],facepalm:[0,1,1,0,1,1,1,0],cheer:[0,1,2,3,2,3,2,3]};
function ownerNote(from,to){if(to==='needs-input')ME.ev={k:'point',t0:performance.now()};else if(from==='working'&&to!=='needs-input')ME.ev={k:'cheer',t0:performance.now()}}
function bossPick(t,n,now){var f=U.get('boss');if(f&&(FB[f+'0']!=null||f==='pace'))return f;
  if(ME.ev&&now-ME.ev.t0<1700)return ME.ev.k;
  var k=Math.floor(t/BSEG),L=PLAN[n>2?'many':n>0?'need':'calm'];return L[Math.floor(hash('boss'+k+n)*L.length)%L.length]}
function bossFrame(act,t,now,n){var lt=t-Math.floor(t/BSEG)*BSEG,q=SEQ[act],i;
  if(act==='pace')return 'walk'+Math.floor(t*(n?11:5.5))%8;
  if(act==='idle')return 'idle'+Math.floor(t*1.6)%3;
  if(act==='tablet')return 'tablet'+Math.floor(t*3)%4;
  if(act==='conduct')return 'conduct'+Math.floor(t*9)%8;
  if(act==='phone')return 'phone'+Math.floor(t*5)%4;
  if(act==='alarm')return 'alarm'+Math.floor(t*10)%6;
  if(act==='cheer'){var ev=ME.ev&&now-ME.ev.t0<1700;i=ev?Math.min(Math.floor((now-ME.ev.t0)/110),q.length-1):Math.floor(now/110)%q.length;return 'cheer'+q[i]}
  if(act==='point'&&ME.ev&&now-ME.ev.t0<1700)return 'point'+q[Math.floor((now-ME.ev.t0)/200)%q.length];
  return act+q[Math.floor(lt*q.length/BSEG)%q.length]}
function bsprite(name,x,y,z,sc,flip){var fi=FB[name]||0,R=META.boss,cw=R.cell[0],ch=R.cell[1],p=P(x,y,z),q=K/R.ppu*sc;
  g.save();g.translate(p[0],p[1]);if(flip)g.scale(-1,1);
  g.drawImage(IM.boss.im,(fi%R.cols)*cw,Math.floor(fi/R.cols)*ch,cw,ch,-R.anchor[0]*q,-R.anchor[1]*q,cw*q,ch*q);g.restore();return p}
/* little extras: notes from the baton, sparkles, alarm marks, steam, a ringing phone */
function bossFx(act,p,u,t,col,fl){var i,ph,x,y,s=fl?-1:1;g.save();g.textAlign='center';g.textBaseline='middle';
  if(act==='conduct')for(i=0;i<3;i++){ph=(t*0.7+i/3)%1;g.fillStyle=rgba(col,(1-ph)*0.9);g.font='700 '+Math.round(0.3*u)+'px '+FONT;g.fillText(i%2?'♫':'♪',p[0]+(0.55+0.25*Math.sin(ph*6+i*2))*u*s,p[1]-(1.5+ph*0.9)*u)}
  else if(act==='cheer')for(i=0;i<4;i++){ph=(t*2.2+i/4)%1;x=p[0]+Math.cos(i*1.57+t*2)*0.55*u;y=p[1]-(1.9+0.25*Math.sin(i*2.1+t*3))*u;g.fillStyle=rgba('#ffd35c',0.4+0.6*(1-ph));g.beginPath();var r=(0.07+0.07*(1-ph))*u;
    g.moveTo(x,y-r*1.7);g.lineTo(x+r*0.45,y-r*0.45);g.lineTo(x+r*1.7,y);g.lineTo(x+r*0.45,y+r*0.45);g.lineTo(x,y+r*1.7);g.lineTo(x-r*0.45,y+r*0.45);g.lineTo(x-r*1.7,y);g.lineTo(x-r*0.45,y-r*0.45);g.fill()}
  else if(act==='alarm'){g.font='800 '+Math.round(0.42*u)+'px '+FONT;g.fillStyle=rgba(C.need,0.55+0.45*Math.sin(t*14));g.fillText('!',p[0]-0.62*u,p[1]-2.0*u);g.fillText('!',p[0]+0.62*u,p[1]-2.0*u)}
  else if(act==='coffee')for(i=0;i<2;i++){ph=(t*0.6+i*0.5)%1;g.strokeStyle=rgba(dark?'#dfe6f5':'#667088',(1-ph)*0.55);g.lineWidth=Math.max(1,0.03*u);g.beginPath();x=p[0]+0.36*u*s;y=p[1]-(1.3+ph*0.45)*u;
    g.moveTo(x,y);g.quadraticCurveTo(x+0.07*u*Math.sin(ph*9+i),y-0.12*u,x,y-0.24*u);g.stroke()}
  else if(act==='phone'){ph=(t*2.5)%1;g.fillStyle=rgba(col,0.9);for(i=0;i<3;i++){g.globalAlpha=Math.min(1,Math.max(0.2,(ph*3-i)>0?1:0.25));g.beginPath();g.arc(p[0]+(0.55+i*0.14)*u*s,p[1]-2.0*u,0.04*u,0,6.283);g.fill()}}
  g.restore()}
function drawOwner(t,calm){var sd=ownerSpot(),sc=1.0,n=waiting(),col=meCol(),need=n>0,u=K*sc,now=performance.now(),dt=Math.min(0.1,Math.max(0,t-(ME.lt||t))),act,fr,fl;ME.lt=t;
  if(ME.x==null)bossReset();
  if(calm&&ME.mode==='route')bossReset();
  if(calm){act='idle';fr='idle0';ME.px=0;fl=false;ME.x=sd.x;ME.y=sd.y;ME.z=sd.z}
  else if(ME.mode==='route'){var T=ME.route&&ME.route[ME.i];ME.px=0;
    if(ME.moving){act='pace';fr='walk'+Math.floor(t*10)%8;fl=ME.face<0}
    else if(ME.ph==='dwell'&&T){act=T.act||'idle';fr=bossFrame(act,t,now,n);fl=!!T.fl}
    else{act='idle';fr='idle'+Math.floor(t*1.6)%3;fl=ME.face<0}}
  else{act=bossPick(t,n,now);fr=bossFrame(act,t,now,n);
    if(act==='pace'){ME.px+=ME.pd*(need?1.25:0.5)*dt;if(ME.px>LIM){ME.px=LIM;ME.pd=-1}else if(ME.px<-LIM){ME.px=-LIM;ME.pd=1}}
    fl=act==='pace'?ME.pd<0:(act==='point'||act==='cheer')?(sideOf('control')>0):(act==='tablet'||act==='watch'||act==='phone')?hash('bf'+Math.floor(t/BSEG))>0.5:false;
    ME.x=sd.x+ME.px;ME.y=sd.y;ME.z=sd.z;ME.room='control'}
  var pul=need?(calm?1:0.75+0.5*Math.sin(t*6)):0.55,ac=need?C.need:col,bx0=ME.x,by0=ME.y,bz0=ME.z,p=P(bx0,by0,bz0);
  shadow(bx0,by0,bz0,0.42*sc,1);
  if(need){if(calm)ring(bx0,by0,bz0,0.5*sc,C.need,0.8,2);else for(var i=0;i<2;i++){var ph=(t*0.7+i*0.5)%1;ring(bx0,by0,bz0,(0.3+ph*0.55)*sc,C.need,(1-ph)*0.85,2)}}
  else ring(bx0,by0,bz0,0.4*sc,col,0.55,1.6);
  /* a soft glow behind the figure in the profile colour (coral while sessions wait), added light at night */
  g.save();if(dark)g.globalCompositeOperation='lighter';var cy=p[1]-1.1*u,gl=g.createRadialGradient(p[0],cy,u*0.15,p[0],cy,u*1.5);gl.addColorStop(0,rgba(ac,(dark?0.26:0.16)*pul));gl.addColorStop(1,rgba(ac,0));g.fillStyle=gl;g.fillRect(p[0]-u*1.6,cy-u*1.6,u*3.2,u*3.2);g.restore();
  bsprite(fr,bx0,by0,bz0,sc,fl);if(!calm)bossFx(act,p,u,t,need?C.need:col,fl);
  /* "N waiting": a speech bubble over the head, it keeps its place while the boss paces */
  var bxc=ME.mode==='desk'?P(sd.x,by0,bz0)[0]:p[0];
  if(need){var fs=K>=36?11.5:K>=27?10.5:9.5,txt=n+' waiting';g.font='700 '+fs+'px '+FONT;var w=g.measureText(txt).width+14,h=fs+7,bx=bxc-w/2,by=p[1]-2.42*u-h-5-(calm?0:Math.sin(t*4)*1.5);
    g.fillStyle=C.need;rr(bx,by,w,h,h/2);g.fill();g.beginPath();g.moveTo(bxc-4,by+h-0.5);g.lineTo(bxc,by+h+5);g.lineTo(bxc+4,by+h-0.5);g.closePath();g.fill();
    g.fillStyle='#ffffff';g.textAlign='center';g.textBaseline='middle';g.fillText(txt,bxc,by+h/2+0.5);ME.bub=[bx,by,bx+w,by+h+5]}else ME.bub=null
  ME.head=[p[0]-0.45*u,p[1]-2.3*u,p[0]+0.45*u,p[1]-1.5*u];ME.sx=p[0];ME.sy=p[1];ME.hw=0.5*u;ME.hh=2.1*u;ME.n=n;ME.act=act;ME.fr=fr;return p}
function ownerHit(x,y){if(ME.sx==null)return false;if(Math.abs(x-ME.sx)<ME.hw&&y<ME.sy+3&&y>ME.sy-ME.hh)return true;
  return ME.tx0!=null&&x>=ME.tx0-2&&x<=ME.tx1+2&&y>=ME.ty0-2&&y<=ME.ty1+3}
function ownerSay(){var n=waiting();return '<b>'+A.esc(meName())+'</b><br>'+(n?'waiting on you: '+n:'nobody is waiting on you')}
/* Name tags. A robot at home has its tag on the front edge of its room's floor, like a nameplate, so the tags of one
   room share a line and never cover the robots of the room below; along that line they push each other apart, and
   when a room is too full for one line every other tag drops to a second. A robot on the move carries its tag. */
var TAGR=[],TAGL=[];
function tags(ids){var fs=K>=36?11.5:K>=27?10.5:K>=17?9.5:9,h=fs+6,rooms={},loose=[];if(K<8)return;g.font='650 '+fs+'px '+FONT;
  ids.forEach(function(id){var b=bots[id],s=b.s,idle=s.state!=='needs-input'&&s.state!=='working';b.tx0=null;var hot=s.state==='needs-input'||hoverId===id||focusId===id;if(K<17&&!hot)return;if(K<24&&idle&&!hot)return;
    var t={b:b,idle:idle,hot:hot,name:A.nm?A.nm(s):A.sl?A.sl(s):s.label};if(b.st==='home'||b.st==='walkhome')(rooms[b.room]=rooms[b.room]||[]).push(t);else loose.push(t)});
  if(ME.sx!=null&&(K>=17||waiting())){var riding=ME.mode==='route'&&(ME.ph==='board'||ME.ph==='ride'),tg={b:ME,idle:false,hot:true,name:meName()};if(riding)loose.push(tg);else (rooms[ME.room]=rooms[ME.room]||[]).push(tg)}else ME.tx0=null;
  var all=[];
  function paint(t){all.push(t)}
  /* 0.106.0: collision avoidance. Tags are placed room by room, then every tag that still overlaps another (a rider in the lift,
     a full room, the boss) steps to the nearest free spot, in a fixed order so the picture is the same every frame: down and up by
     whole tag heights first, then sideways. A tag that moved more than a few pixels keeps a short leader line to its robot. */
  function hitR(a,b,g2){return a.x<b.x+b.w+g2&&a.x+a.w+g2>b.x&&a.y<b.y+b.h+g2&&a.y+a.h+g2>b.y}
  function settle(){var st=h+2,placed=[],obst=[];if(ME.head)obst.push({x:ME.head[0],y:ME.head[1],w:ME.head[2]-ME.head[0],h:ME.head[3]-ME.head[1]});if(ME.bub)obst.push({x:ME.bub[0],y:ME.bub[1],w:ME.bub[2]-ME.bub[0],h:ME.bub[3]-ME.bub[1]});
    all.forEach(function(q,ix){q.ix=ix;q.h=h});
    all.sort(function(p,q){return (p.loose?1:0)-(q.loose?1:0)||p.y-q.y||p.x-q.x||(p.ix-q.ix)});
    all.forEach(function(q){var ox=q.x,oy=q.y,best=null,bs=1e9,ds=[[0,0]],k,sg;
      for(k=1;k<=6;k++)ds.push([0,k*st],[0,-k*st]);
      for(k=1;k<=3;k++){var dx=k*(q.w*0.5+8);for(sg=-1;sg<=1;sg+=2){ds.push([sg*dx,0],[sg*dx,st],[sg*dx,-st])}}
      for(var n=0;n<ds.length;n++){q.x=ox+ds[n][0];q.y=oy+ds[n][1];if(q.x<2||q.x+q.w>W-2||q.y<2||q.y+q.h>H-2)continue;
        var bad=0;placed.forEach(function(o){if(hitR(q,o,1))bad+=1});obst.forEach(function(o){if(!q.b.own&&hitR(q,o,0))bad+=1});
        var sc=bad*1000+Math.abs(ds[n][0])+Math.abs(ds[n][1]);if(sc<bs){bs=sc;best=ds[n]}if(!bad)break}
      best=best||[0,0];q.x=ox+best[0];q.y=oy+best[1];q.dx=best[0];q.dy=best[1];placed.push(q)});
    all.forEach(function(q){var b=q.b,col=b.own?meCol():stateCol(b.s);
      g.globalAlpha=b.alpha;
      if((Math.abs(q.dx)>3||Math.abs(q.dy)>3)&&b.sx!=null){var px=Math.max(q.x,Math.min(q.x+q.w,b.sx)),py=b.sy-(b.hh||0)*0.5,ey=py<q.y?q.y:py>q.y+q.h?q.y+q.h:py;
        g.strokeStyle=rgba(col,0.7);g.lineWidth=1;g.beginPath();g.moveTo(b.sx,py);g.lineTo(px,ey);g.stroke()}
      g.fillStyle=rgba(C.panel,dark?0.88:0.94);rr(q.x,q.y,q.w,h,h/2);g.fill();g.strokeStyle=q.idle?rgba(C.mut,0.5):rgba(col,0.85);g.lineWidth=1;g.stroke();
      g.fillStyle=col;g.beginPath();g.arc(q.x+7.5,q.y+h/2,2.8,0,6.283);g.fill();g.fillStyle=q.idle?C.fg2:C.fg;g.textAlign='left';g.textBaseline='middle';g.fillText(q.txt,q.x+13,q.y+h/2+0.5);g.globalAlpha=1;
      b.tx0=q.x;b.ty0=q.y;b.tx1=q.x+q.w;b.ty1=q.y+h;TAGR.push([q.x,q.y,q.x+q.w,q.y+h]);TAGL.push({id:b.own?'owner':b.s.id,x0:q.x,y0:q.y,x1:q.x+q.w,y1:q.y+h,txt:q.txt,moved:Math.abs(q.dx)>3||Math.abs(q.dy)>3})})}
  Object.keys(rooms).forEach(function(r){var T=rooms[r],rm=L.rooms[r],z=rm.floor*L.fh-L.fh+L.rh+(L.fh-L.rh)/2,a=P(rm.x,0,z),c=P(rm.x+L.rw,0,z),x0=a[0]+2,x1=c[0]-2,two=(x1-x0)/T.length<64,lines=two?[[],[]]:[[]];
    T.sort(function(p,q){return p.b.sx-q.b.sx});T.forEach(function(t,i){lines[two?i%2:0].push(t)});
    lines.forEach(function(Ln,li){if(!Ln.length)return;var max=Math.max(40,Math.min(170,(x1-x0)/Ln.length-3)),i,sl=(c[1]-a[1])/(c[0]-a[0]);
      Ln.forEach(function(t){t.txt=fit(t.name,(t.hot?Math.max(max,Math.min(170,x1-x0-6)):max)-17,t.hot);t.w=g.measureText(t.txt).width+17;t.x=Math.max(x0,Math.min(x1-t.w,t.b.sx-t.w/2))});
      for(i=1;i<Ln.length;i++)Ln[i].x=Math.max(Ln[i].x,Ln[i-1].x+Ln[i-1].w+3);
      var over=Ln[Ln.length-1].x+Ln[Ln.length-1].w-x1;if(over>0){Ln[Ln.length-1].x-=over;for(i=Ln.length-2;i>=0;i--)Ln[i].x=Math.min(Ln[i].x,Ln[i+1].x-Ln[i].w-3)}
      /* tall building, two lines: both lines are level (on the sloping edge a tag of the second line could touch one of the first and
       be pushed into the room below, over a robot there) */
    Ln.forEach(function(t){t.y=two&&LN==='tall'?a[1]+((x0+x1)/2-a[0])*sl-h/2+(li-0.5)*(h+1):a[1]+(t.x+t.w/2-a[0])*sl-h/2+(two?(li-0.62)*(h+1):0);paint(t)})})});
  loose.forEach(function(t){t.txt=fit(t.name,110,t.hot);t.w=g.measureText(t.txt).width+17;t.x=t.b.sx-t.w/2;t.y=t.b.sy+4;t.loose=1;paint(t)});
  settle()}
function roomSign(r,n){var rm=L.rooms[r],p=P(rm.x+0.12,0,rm.floor*L.fh+L.rh-0.05),fs=K>=30?10:9,txt=ROOMS[r].toUpperCase()+(n?'  '+n:'');if(K<15)return;
  g.font='700 '+fs+'px '+FONT;var w=g.measureText(txt).width+12,h=fs+6,sy=p[1]+9;
  /* tall building: the control room's label sits on the roof deck, off the screens it used to cover */
  if(LN==='tall'&&r==='control'){p=[OX+176*SC,OY+232*SC];sy=p[1]}
  /* the owner's "N waiting" bubble (else the boss's head) keeps its place: the control room's sign steps aside to the right of it */
  var bb=ME.bub||ME.head;if(bb&&p[0]<bb[2]&&p[0]+w>bb[0]&&sy<bb[3]+2&&sy+h>bb[1]-2)p[0]=bb[2]+4;
  /* a name tag that sits on the sign pushes the sign down below it, so both stay readable (tall layouts) */
  for(var i=0;i<3;i++)TAGR.forEach(function(q){if(p[0]<q[2]&&p[0]+w>q[0]&&sy<q[3]&&sy+h>q[1])sy=q[3]+1});
  g.fillStyle=rgba(dark?'#0b0f1b':'#ffffff',0.78);rr(p[0],sy,w,h,4);g.fill();
  g.fillStyle=n?(r==='control'?C.need:r==='workshop'?C.work:C.fg2):C.mut;g.textAlign='left';g.textBaseline='middle';g.fillText(txt,p[0]+6,sy+h/2+0.5)}
/* The tall building's picture has its roof sign cut to "CONTROL" (the render's camera clips "CLAUDE"). A plaque over it says
   the whole name in two lines. Box in picture pixels: it covers the baked letters (x 230-475, y 155-210) and their rail. */
function roofSign(x){if(LN!=='tall'||K<8)return;var X0=212,Y0=96,X1=492,Y1=220,x0=OX+X0*SC,y0=OY+Y0*SC,w=(X1-X0)*SC,h=(Y1-Y0)*SC,fs=Math.max(6,Math.min(h*0.34,w*0.19));
  x.save();x.fillStyle=dark?'#0d1224':'#1d2640';rr2(x,x0,y0,w,h,Math.max(2,6*SC));x.fill();x.strokeStyle=dark?'rgba(255,236,170,0.55)':'rgba(255,236,170,0.8)';x.lineWidth=Math.max(1,2*SC);x.stroke();
  x.font='800 '+fs+'px '+FONT;x.textAlign='center';x.textBaseline='middle';x.fillStyle='#fff0b8';if(dark){x.shadowColor='rgba(255,220,130,0.7)';x.shadowBlur=Math.max(2,6*SC)}
  x.fillText('CLAUDE',x0+w/2,y0+h*0.29);x.fillText('CONTROL',x0+w/2,y0+h*0.69);x.restore()}
function rr2(x,a,b,w,h,r){x.beginPath();x.moveTo(a+r,b);x.arcTo(a+w,b,a+w,b+h,r);x.arcTo(a+w,b+h,a,b+h,r);x.arcTo(a,b+h,a,b,r);x.arcTo(a,b,a+w,b,r);x.closePath()}
var bgC=null,bgKey='';
function draw(ms){var t=ms/1000,calm=still(),now=performance.now();g.setTransform(DPR,0,0,DPR,0,0);g.clearRect(0,0,W,H);hits=[];
  if(!ready()){g.fillStyle=C.mut||'#888';g.font='13px '+FONT;g.textAlign='center';g.textBaseline='middle';g.fillText(failed?'The Tower picture could not be loaded. Orbits and Office still work.':'Opening the tower…',W/2,H/2);return}
  /* the building is scaled once per size and theme and kept at device pixels, so a frame starts with a plain copy
     (scaling a 2000 px picture thirty times a second is what costs on a phone without canvas acceleration) */
  var bk=bgName()+'/'+W+'/'+H+'/'+DPR+'/'+SC;if(bgKey!==bk){bgKey=bk;bgC=bgC||document.createElement('canvas');bgC.width=Math.max(1,Math.round(W*DPR));bgC.height=Math.max(1,Math.round(H*DPR));
    var bx=bgC.getContext('2d');bx.setTransform(DPR,0,0,DPR,0,0);bx.imageSmoothingQuality='high';bx.drawImage(IM[bgName()].im,OX,OY,L.w*SC,L.h*SC);roofSign(bx)}
  g.setTransform(1,0,0,1,0,0);g.drawImage(bgC,0,0);g.setTransform(DPR,0,0,DPR,0,0);g.imageSmoothingQuality='high';
  var ids=Object.keys(bots),count={},alarm=0,items=[],x0=L.shaft[0],x1=L.shaft[1];
  ids.forEach(function(id){var b=bots[id];if(b.st==='home'){count[b.room]=(count[b.room]||0)+1;if(b.s.state==='needs-input')alarm++}});
  /* the control room glows while someone is waiting on you */
  if(alarm&&L.rooms.control){var rm=L.rooms.control,c0=P(rm.x+L.rw*0.5,L.rd*0.6,rm.floor*L.fh+1.2),rad=L.rw*0.62*K,pa=calm?0.16:0.11+0.09*Math.sin(t*3.2);
    var c1=P(rm.x,0,rm.floor*L.fh),c2=P(rm.x+L.rw,L.rd,rm.floor*L.fh+L.rh);g.save();g.beginPath();g.rect(c1[0],c2[1],c2[0]-c1[0],c1[1]-c2[1]);g.clip();if(dark)g.globalCompositeOperation='lighter';
    var ag=g.createRadialGradient(c0[0],c0[1],rad*0.05,c0[0],c0[1],rad);ag.addColorStop(0,rgba(C.need,pa*(dark?1.5:1)));ag.addColorStop(1,rgba(C.need,0));g.fillStyle=ag;g.fillRect(c0[0]-rad,c0[1]-rad,rad*2,rad*2);g.restore()}
  /* far to near: left of the shaft, the lift and whoever is in it, right of the shaft */
  ids.forEach(function(id){var b=bots[id],side=b.x<x0?0:b.x>x1?2:1;items.push({side:side,y:b.y,b:b});
    Object.keys(b.h).forEach(function(aid){var m=b.h[aid];items.push({side:m.x<x0?0:m.x>x1?2:1,y:m.y,b:b,m:m})})});
  if(L.rooms.control){var os=ME.x==null?ownerSpot():ME;items.push({side:os.x<x0?0:os.x>x1?2:1,y:os.y,own:true})}
  items.sort(function(p,q){return p.side-q.side||q.y-p.y});
  var carDone=false;function drawCar(){carDone=true;var lf=META.lift,p=P(x0,0,car.z),q=SC,tp=P(carX(),(L.car[0]+L.car[1])/2,car.z+L.rh-0.36),hd=P(carX(),(L.car[0]+L.car[1])/2,L.floors*L.fh-0.3);
    g.strokeStyle=rgba(dark?'#8fa3d6':'#5b6784',0.8);g.lineWidth=Math.max(1,0.03*K);g.beginPath();g.moveTo(tp[0],tp[1]);g.lineTo(hd[0],Math.min(hd[1],tp[1]));g.stroke();
    g.drawImage(IM.lift.im,p[0]-lf.anchor[0]*q,p[1]-lf.anchor[1]*q,lf.w*q,lf.h*q)}
  items.forEach(function(it){if(it.side>=1&&!carDone)drawCar();if(it.own)drawOwner(t,calm);else if(it.m)drawHelper(it.b,it.m,t,calm);else drawBot(it.b,t,calm)});
  if(!carDone)drawCar();
  /* sparks when a helper finishes */
  sparks.forEach(function(q){var ph=(now-q.t0)/900,p=P(q.x+q.vx*ph*0.5,q.y,q.z+q.vz*ph-1.6*ph*ph);g.fillStyle=rgba(q.col,1-ph);g.beginPath();g.arc(p[0],p[1],Math.max(1,0.045*K*(1-ph*0.5)),0,6.283);g.fill()});
  TAGR=[];TAGL=[];tags(ids);
  Object.keys(L.rooms).forEach(function(r){roomSign(r,count[r]||0)});
  items.forEach(function(it){if(!it.own)hits.push(it)})}

/* ---------- size, loop ---------- */
function size(){var w=box.clientWidth,h=box.clientHeight;if(w<40||h<40)return false;var d=Math.min(window.devicePixelRatio||1,window.__dprCap||(COARSE?1.5:2));
  if(w!==W||h!==H||d!==DPR){W=w;H=h;DPR=d;cv.width=Math.round(W*d);cv.height=Math.round(H*d);cv.style.width=W+'px';cv.style.height=H+'px'}
  if(!META)return true;
  var best=null;['wide','tall'].forEach(function(n){var m=META[n],s=Math.min((W-8)/m.w,(H-8)/m.h);if(!best||s>best.s)best={n:n,s:s}});
  var changed=best.n!==LN;LN=best.n;L=META[LN];SC=best.s;K=SC*L.ppu;OX=(W-L.w*SC)/2;OY=(H-L.h*SC)/2;
  if(changed){car.floor=0;car.z=0;car.state='open';synced=false;bossReset()}
  return true}
var COARSE=!!(window.matchMedia&&matchMedia('(pointer:coarse)').matches);  /* a phone: fewer pixels and frames, same picture */
function active(){return on&&vis&&!document.hidden&&!still()&&!failed}
function loop(ms){raf=0;if(!active()||!ready())return;
  if(ms-last>=(COARSE?40:30)){var dt=Math.min(0.1,(ms-(prev||ms))/1000);prev=ms;last=ms;step(performance.now(),dt);draw(ms);frames++}
  kick()}
function kick(){if(raf||!active())return;raf=1;setTimeout(function(){requestAnimationFrame(loop)},14)}
/* called by the page whenever its state, size, theme or map style changes */
function render(){on=box.classList.contains('tower');if(!on){hoverId=null;return}
  readColours();loadMeta();if(!size())return;
  if(META){img(bgName());img('robots');img('boss');img('robots-glow');img('robots-wear');img('lift')}
  if(!ready()){draw(0);return}
  if(still()&&ME.mode==='route')bossReset();
  sync();if(still()){step(performance.now(),0);draw(0)}else{prev=0;kick()}}

/* ---------- the same thing in words ---------- */
var listSig='';
function listSync(S){var nw=waiting(),o='<li>'+A.esc(meName())+': at the desk in the control room, '+(nw?nw+' waiting on you':'nobody is waiting on you')+'</li>',sig='me'+meName()+nw+'|';S.sessions.forEach(function(s){var r=ROOMS[roomOf(s)],n=(s.helpers||[]).length,st=(A.STATE[s.state]||A.STATE.idle).t,
    txt=s.label+': '+st+', in the '+r.toLowerCase()+(n?', '+n+' helper'+(n>1?'s':''):'');sig+=s.id+txt+'|';
    o+='<li><a href="'+A.esc(A.link({p:[s.project]}))+'" data-id="'+A.esc(s.id)+'">'+A.esc(txt)+'</a></li>'});
  if(sig!==listSig){listSig=sig;var keep=document.activeElement&&document.activeElement.parentNode&&document.activeElement.parentNode.parentNode===list?document.activeElement.dataset.id:null;
    list.innerHTML=o;if(keep){var el=list.querySelector('a[data-id="'+keep.replace(/"/g,'')+'"]');if(el)el.focus()}}}
list.addEventListener('focusin',function(ev){var a=ev.target.closest&&ev.target.closest('a[data-id]');focusId=a?a.dataset.id:null;if(still())draw(0)});
list.addEventListener('focusout',function(){focusId=null;if(still())draw(0)});

/* ---------- pointer ---------- */
function hit(ev){var r=cv.getBoundingClientRect(),x=ev.clientX-r.left,y=ev.clientY-r.top,best=null,i;
  for(i=hits.length-1;i>=0&&!best;i--){var it=hits[i],e=it.m||it.b;if(e.sx!=null&&Math.abs(x-e.sx)<e.hw&&y<e.sy+3&&y>e.sy-e.hh)best=it}
  if(!best)for(i=hits.length-1;i>=0&&!best;i--){var b=hits[i].b;if(!hits[i].m&&b.tx0!=null&&x>=b.tx0-2&&x<=b.tx1+2&&y>=b.ty0-2&&y<=b.ty1+3)best=hits[i]}
  if(!best&&L){/* an empty spot in a room with one robot is that robot */
    Object.keys(L.rooms).forEach(function(rn){var rm=L.rooms[rn],a=P(rm.x,0,rm.floor*L.fh),c=P(rm.x+L.rw,0,rm.floor*L.fh+L.rh);if(x>a[0]&&x<c[0]&&y<a[1]&&y>c[1]){var inRoom=hits.filter(function(q){return !q.m&&q.b.room===rn&&q.b.st==='home'});if(inRoom.length===1)best=inRoom[0]}})}
  return best}
function atOwner(ev){var r=cv.getBoundingClientRect();return ownerHit(ev.clientX-r.left,ev.clientY-r.top)}
function tip(ev){if(atOwner(ev)){cv.style.cursor='default';if(hoverId){hoverId=null;if(still())draw(0)}if(A.ownerTip)A.ownerTip(ev,ownerSay());return}
  var h=hit(ev),id=h&&!h.m?h.b.id:null;cv.style.cursor=h?'pointer':'default';if(id!==hoverId){hoverId=id;if(still())draw(0)}
  if(!h){if(A.hideTip)A.hideTip();return}
  if(h.m&&A.helperTip)A.helperTip(ev,h.b.s,h.m.d);else if(A.mapTip)A.mapTip(ev,h.b.s)}
cv.addEventListener('mousemove',tip);
cv.addEventListener('mouseleave',function(){if(A.hideTip)A.hideTip();if(hoverId){hoverId=null;if(still())draw(0)}});
cv.addEventListener('click',function(ev){if(atOwner(ev))return;var h=hit(ev);if(!h)return;if(A.mapOpen)A.mapOpen(ev,h.b.s);else A.go({p:[h.b.s.project]})});

if(window.IntersectionObserver)new IntersectionObserver(function(en){vis=en[0].isIntersecting;if(vis)kick()}).observe(cv);
if(window.ResizeObserver)new ResizeObserver(function(){if(on&&(box.clientWidth!==W||box.clientHeight!==H))render()}).observe(box);
document.addEventListener('visibilitychange',function(){if(!document.hidden){prev=0;if(on)render()}});
if(RMQ&&RMQ.addEventListener)RMQ.addEventListener('change',render);
document.addEventListener('board:me',function(){listSig='';render()});
/* the dock fills as sessions go quiet, without waiting for the next push */
setInterval(function(){if(on&&!document.hidden&&ready())sync()},20000);

window.boardTower={render:render,roomOf:roomOf,ROOMS:ROOMS,
  ready:function(){return on&&ready()&&synced},layout:function(){return LN},theme:function(){return dark?'night':'day'},frames:function(){return frames},
  running:function(){return !!raf&&active()},still:still,
  /* where each robot is, for tests and for anything that wants to point at one */
  bots:function(){var o={},r=cv.getBoundingClientRect();Object.keys(bots).forEach(function(id){var b=bots[id];o[id]={room:b.room,want:b.want,st:b.st,x:b.x,y:b.y,z:b.z,helpers:Object.keys(b.h).length,cx:b.sx==null?null:r.left+b.sx,cy:b.sy==null?null:r.top+b.sy-b.hh*0.5}});return o},
  owner:function(){var r=cv.getBoundingClientRect();return {name:meName(),room:ME.room,mode:ME.mode,kind:ME.kind,phase:ME.ph,moving:!!ME.moving,rounds:ME.cnt,returns:ME.done,visits:ME.vis.slice(),wx:ME.x,wy:ME.y,wz:ME.z,waiting:waiting(),colour:meCol(),act:ME.act,frame:ME.fr,boss:!!(META&&META.boss),cx:ME.sx==null?null:r.left+ME.sx,cy:ME.sy==null?null:r.top+ME.sy-ME.hh*0.5,tagx:ME.tx0==null?null:r.left+(ME.tx0+ME.tx1)/2,tagy:ME.tx0==null?null:r.top+(ME.ty0+ME.ty1)/2}},
  /* every name tag as last drawn, in canvas pixels (for tests: none may overlap another) */
  tagRects:function(){return TAGL.map(function(q){return {id:q.id,x0:q.x0,y0:q.y0,x1:q.x1,y1:q.y1,txt:q.txt,moved:q.moved}})},
  scale:function(){return {K:K,SC:SC,ox:OX,oy:OY,layout:LN}},
  car:function(){return {floor:car.floor,state:car.state,z:car.z}}};
render();
}
if(window.boardApp)boot();else document.addEventListener('board:ready',boot);
})();
