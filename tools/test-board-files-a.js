#!/usr/bin/env node
// Files pass A (0.66.0), in a real browser: search that covers both tabs and both directions (the stamp-prefixed bridge
// name, an alias, a pasted old link), old bridge links landing on the Files item, and the viewer's code highlighting for
// every type (PowerShell, shell, batch, cmd, Python, JavaScript, JSON beautified, YAML, TOML, INI, CSS, HTML source),
// light and dark with readable contrast, Markdown that never runs a script, the View source chip on a page, and a .url
// link. Throwaway board (fake HOME, BOARD_NO_PUSH, no events), files put with the real claude-control CLI and the bridge
// importer on fake bridge folders. Needs remote-browser's playwright (RB=); SKIP without it.
// OUT=<dir> saves screenshots (viewer for .ps1 .sh .bat .md .json at 1440 and 390 px, light and dark).
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP files pass A UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP files pass A UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
if(OUT)fs.mkdirSync(OUT,{recursive:true});
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+String(extra).slice(0,300)+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const SAMPLES={
'deploy.ps1':`# Deploy the app to the test PC
param([string]$Target = "C:\\Apps\\Demo", [switch]$Force)
$ErrorActionPreference = 'Stop'
function Copy-Build {
    Get-ChildItem -Path "$env:USERPROFILE\\build" -Recurse | Where-Object { $_.Length -gt 1KB } | ForEach-Object {
        Copy-Item $_.FullName -Destination $Target -Force:$Force
    }
}
<# block
   comment #>
if (-not (Test-Path $Target)) { New-Item -ItemType Directory -Path $Target | Out-Null }
[string]$name = 'Demo'
Write-Host "Deployed $name to $Target at $(Get-Date)" -ForegroundColor Green
`,
'backup.sh':`#!/usr/bin/env bash
# Nightly backup
set -euo pipefail
SRC="\${HOME}/projects"
DEST=/data/backup/$(date +%F)
backup() {
  if [ -d "$SRC" ]; then
    rsync -a --delete "$SRC/" "$DEST/" && echo "done: $DEST"
  else
    echo 'missing source' >&2; exit 1
  fi
}
backup # run it
`,
'setup.bat':`@echo off
REM Set up the demo
setlocal enabledelayedexpansion
set TARGET=%USERPROFILE%\\Demo
:retry
if not exist "%TARGET%" mkdir "%TARGET%"
for %%i in (*.txt) do copy "%%i" "%TARGET%" >nul
if errorlevel 1 goto retry
echo Done: !TARGET!
`,
'tidy.cmd':`@echo off
:: tidy up
del /q "%TEMP%\\*.tmp"
exit /b 0
`,
'notes.md':`# Release notes

Some *formatted* words, a [link](https://example.com) and \`code\`.

| a | b |
|---|---|
| 1 | 2 |

- one
- two

\`\`\`sh
echo hi
\`\`\`

<script>window.parent.__pwn=1;window.top.__pwn=1;alert('md script ran')</script>

<img src=x onerror="window.top.__pwn=1;alert('md handler ran')">
`,
'config.json':'{"name":"demo","version":"1.2.3","tags":["a","b"],"nested":{"ok":true,"n":null,"count":42}}',
'app.yaml':'# settings\nname: demo\nenabled: true\nitems:\n  - id: 1\n    label: "first"\n  - id: 2\n    label: second # note\n',
'app.toml':'# config\n[server]\nhost = "localhost"\nport = 8080\n[[items]]\nname = "x"\n',
'app.ini':'; settings\n[main]\nname=demo\nport=8080\n',
'style.css':'/* theme */\n:root{--a:#ff8800}\n.card:hover{color:#333;margin:0 4px;background:url("x.png")}\n@media (max-width:600px){.card{display:none!important}}\n',
'tool.py':'#!/usr/bin/env python3\n"""Docstring."""\nimport os\n\n@cache\ndef run(path, n=3):\n    # count\n    return f"{path}: {n}"\n',
'tool.js':'// helper\nconst x = async (a) => { return `v${a}` + "s"; };\nfunction go(n){ if (n > 3.5) return null; }\n',
'page.html':'<!doctype html><title>Demo page</title><h1 id="h">Hi</h1><script>document.getElementById("h").textContent="ran"</script><p class="a">x &amp; y</p>',
};
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-files-a-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'.local/state/claude-board/shares');
  const OB=path.join(home,'bridge/outbox'),IB=path.join(home,'bridge/inbox');fs.mkdirSync(OB,{recursive:true});fs.mkdirSync(IB,{recursive:true});
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:STORE,BOARD_BRIDGE_OUTBOX:OB,BOARD_BRIDGE_INBOX:IB});
  const SRC=path.join(home,'src');fs.mkdirSync(SRC,{recursive:true});
  const CC=path.join(BIN,'claude-control');
  const put=(f,caption)=>cp.execFileSync(CC,['put',f,caption||'','--project','demo-view','--notify','none'],{env,encoding:'utf8'}).trim().split('/').pop();
  const ids={};
  for(const [n,b] of Object.entries(SAMPLES)){const f=path.join(SRC,n);fs.writeFileSync(f,b);ids[n]=put(f,'Sample '+n)}
  // the bridge: a logo Nell sent, a picture and a byte-identical twin with another name, a link pin
  const t=new Date('2026-06-10T16:07:42Z').getTime()/1000;
  const w=(d,n,data,side)=>{const f=path.join(d,n);fs.writeFileSync(f,data);if(side)fs.writeFileSync(f+'.json',JSON.stringify(side));fs.utimesSync(f,t,t);return f};
  w(IB,'20260610T160742Z_N1_Logo_NoText_2026.png',Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000201a5f645400000000049454e44ae426082','hex'),{caption:'The logo',from:'telegram',received_at:'2026-06-10T16:07:42+00:00'});
  w(OB,'20260701T080000Z_05-dae-front.jpg','JPEG same bytes',{caption:'front'});
  w(OB,'20260702T080000Z_after-hud-and-overlay.jpg','JPEG same bytes',{caption:'TASK-098 after'});
  w(OB,'.pins.json',JSON.stringify([{id:'b2e1d4c3f6',kind:'link',label:'HA Test Report',url:'https://hass-lab.example.test/local/test-report/ha-build-test-report.html'}]));
  cp.execFileSync(CC,['import-bridge'],{env});
  const list=JSON.parse(cp.execFileSync('python3',['-c','import sys,json;sys.path.insert(0,sys.argv[1]);import board_store as b;print(json.dumps([{"id":m["id"],"name":m["name"],"dir":m.get("dir")} for m in b._all()]))',BIN],{env,encoding:'utf8'}));
  const idOf=n=>(list.find(x=>x.name===n)||{}).id;
  ids.logo=idOf('N1_Logo_NoText_2026.png');ids.front=idOf('05-dae-front.jpg');ids.pin=list.find(x=>/\.url$/.test(x.name)).id;
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const mk=async(opts,scheme)=>{const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:OWNER,colorScheme:scheme||'light'},opts));
    await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
    const page=await ctx.newPage();page.errs=[];page.dialogs=[];page.on('pageerror',e=>page.errs.push(e.message));page.on('dialog',d=>{page.dialogs.push(d.message());d.dismiss().catch(()=>{})});return {ctx,page}};
  const openItem=async(page,id)=>{await page.goto(base+'/files/i/'+id);await until(page,()=>!!window.boardFilesPage);return until(page,()=>!!document.getElementById('shview'),null,10000)};
  const lum=c=>{const m=c.match(/[\d.]+/g).map(Number).slice(0,3).map(v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)});return .2126*m[0]+.7152*m[1]+.0722*m[2]};
  const contrast=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
  try{
    // ---------- search and old links (desktop, light) ----------
    {const {ctx,page}=await mk({viewport:{width:1440,height:900}});
      await page.goto(base+'/files/');await until(page,()=>!!window.boardFilesPage);
      check('Files opens on From Claude (the logo was sent BY Nell, so it is on the other tab)',await page.evaluate(()=>window.boardFilesPage.state().tab==='claude'));
      const search=async q=>{await page.fill('#fq','');await page.fill('#fq',q);await page.press('#fq','Enter');await until(page,()=>{const s=window.boardFilesPage.state();return !!s.results},null,6000);await sleep(250)};
      const rows=()=>page.evaluate(()=>[...document.querySelectorAll('#flist [data-id]')].map(e=>e.dataset.id));
      await search('N1_Logo');
      check('1a searching on From Claude also finds what Nell sent (From you)',(await rows()).includes(ids.logo),JSON.stringify(await rows()));
      const st=await page.evaluate(()=>document.querySelector('#flist .status').textContent);
      check('…and says how many are from each side',/from you/.test(st)&&/from Claude/.test(st),st);
      const meta=await page.evaluate(id=>document.querySelector('#flist [data-id="'+id+'"] .m').textContent,ids.logo);
      check('…each result says which side it is on',/From (you|Owner|Nell)/.test(meta),meta);
      await search('20260610T160742Z');
      check('1b the bridge name\'s date stamp finds it',(await rows()).includes(ids.logo));
      await search('/in/20260610T160742Z_N1_Logo_NoText_2026.png');
      check('1b a pasted old bridge link finds it',(await rows()).includes(ids.logo));
      await search('TASK-098');
      check('1e the second caption of a byte-duplicate finds the item it was folded into',(await rows()).includes(ids.front),JSON.stringify(await rows()));
      await search('after-hud-and-overlay');
      check('1e …and its second name',(await rows()).includes(ids.front));
      await search('HA Test');
      check('1g the carried-over link pin is found',(await rows()).includes(ids.pin));
      await page.click('#flist .status .btn');await sleep(300);
      check('clearing the search goes back to the open tab\'s list',await page.evaluate(()=>window.boardFilesPage.state().q===''&&!window.boardFilesPage.state().results));
      // old links
      await page.goto(base+'/in/20260610T160742Z_N1_Logo_NoText_2026.png');await until(page,()=>!!window.boardFilesPage);
      check('1c /in/<old bridge name> opens that item in Files (viewer open, address /files/i/<id>)',await until(page,()=>!!document.getElementById('shview'))&&page.url().endsWith('/files/i/'+ids.logo),page.url());
      await page.goto(base+'/files/bridge/any/05-dae-front.jpg');await until(page,()=>!!window.boardFilesPage);
      check('1c /files/bridge/any/<name> too',await until(page,()=>!!document.getElementById('shview'))&&page.url().endsWith('/files/i/'+ids.front),page.url());
      await page.goto(base+'/in/no-such-file.png');await until(page,()=>!!window.boardFilesPage);
      const miss=await page.evaluate(()=>({q:document.getElementById('fq').value,s:window.boardFilesPage.state().q}));
      check('1c a bridge link nothing matches opens Files already searching for the name',miss.q==='no-such-file.png'&&miss.s==='no-such-file.png',JSON.stringify(miss));
      await page.goto(base+'/#05-dae-front.jpg');
      check('1c the root page forwards an old /#name link to Files',await until(page,()=>!!window.boardFilesPage&&!!document.getElementById('shview')).then(x=>x&&page.url().endsWith('/files/i/'+ids.front)),page.url());
      check('no page errors in search',page.errs.length===0,page.errs.join('|'));
      await ctx.close()}
    // ---------- highlighting (desktop, light and dark) ----------
    const want={
      'deploy.ps1':{lang:'ps1',has:{hf:/Get-ChildItem/,hv:/\$Target|\$Force/,hc:/# Deploy|<# block/,hs:/"C:\\Apps/,ha:/-Path/,hk:/function/,ht:/\[string\]/}},
      'backup.sh':{lang:'sh',has:{hk:/^if$/,hv:/\$\(|\$\{HOME\}|\$SRC/,hc:/# Nightly|#!\/usr/,hs:/"/,ha:/-a|--delete/}},
      'setup.bat':{lang:'bat',has:{hc:/REM Set up/,hf:/:retry/,hv:/%USERPROFILE%|%%i|!TARGET!/,hk:/^(set|if|for|goto)$/,hs:/"/}},
      'tidy.cmd':{lang:'bat',has:{hc:/:: tidy up/,hk:/del|exit/}},
      'config.json':{lang:'json',has:{ha:/"name"/,hs:/"demo"/,hn:/42/,hk:/true|null/},beautified:true},
      'app.yaml':{lang:'yaml',has:{ha:/^name$|^items$|^enabled$/,hc:/# settings/,hk:/true/,hn:/^[12]$/,hs:/first/}},
      'app.toml':{lang:'toml',has:{ht:/\[server\]/,ha:/host|port/,hs:/localhost/,hn:/8080/,hc:/# config/}},
      'app.ini':{lang:'ini',has:{ht:/\[main\]/,ha:/name|port/,hc:/; settings/}},
      'style.css':{lang:'css',has:{hc:/theme/,ha:/color|margin|display/,hn:/#333|4px/,hf:/\.card/,hk:/@media|!important/}},
      'tool.py':{lang:'py',has:{hk:/^(import|def|return)$/,hs:/Docstring|f"/,hc:/# count/,hf:/@cache/}},
      'tool.js':{lang:'js',has:{hc:/\/\/ helper/,hk:/^(const|async|function|if|return|null)$/,hs:/`v\$\{a\}`|"s"/,hn:/3\.5/}}
    };
    const sampleOk={};
    for(const [scheme,bgWant] of [['light',false],['dark',true]]){
      const {ctx,page}=await mk({viewport:{width:1440,height:900}},scheme);
      for(const [name,w] of Object.entries(want)){
        const tag=scheme+' '+name+': ';
        const ok=await openItem(page,ids[name]);
        await until(page,()=>{const p=document.querySelector('#shview pre.vpre');return p&&p.dataset.lang},null,6000);
        const got=await page.evaluate(()=>{const p=document.querySelector('#shview pre.vpre');const o={lang:p&&p.dataset.lang,text:p&&p.textContent,spans:{}};if(p)for(const c of ['hk','hs','hc','hn','hf','ha','hv','ht']){o.spans[c]=[...p.querySelectorAll('span.'+c)].map(s=>s.textContent)}return o});
        check(tag+'opens in the viewer as '+w.lang,ok&&got.lang===w.lang,JSON.stringify([ok,got.lang]));
        for(const [c,re] of Object.entries(w.has)){const hit=(got.spans[c]||[]).some(s=>re.test(s.trim()));check(tag+'has a '+c+' token like '+re,hit,JSON.stringify((got.spans[c]||[]).slice(0,8)));if(!hit)sampleOk[name]=false}
        const src=SAMPLES[name];
        check(tag+'the highlighted text is exactly the file'+(w.beautified?' beautified (JSON)':''),w.beautified?(got.text.indexOf('{\n  "name": "demo"')===0&&JSON.stringify(JSON.parse(got.text))===JSON.stringify(JSON.parse(src))):got.text===src,JSON.stringify(got.text).slice(0,160));
        if(scheme==='light'||name==='deploy.ps1'){
          const cols=await page.evaluate(()=>{const p=document.querySelector('#shview pre.vpre'),bg=getComputedStyle(p).backgroundColor,o={bg,c:{}};for(const c of ['hk','hs','hc','hn','hf','ha','hv','ht']){const s=p.querySelector('span.'+c);if(s)o.c[c]=getComputedStyle(s).color}return o});
          const low=Object.entries(cols.c).filter(([c,col])=>contrast(col,cols.bg)<4.5);
          check(tag+'every colour reads on the '+scheme+' background (contrast >= 4.5)',low.length===0&&Object.keys(cols.c).length>=3,JSON.stringify([cols,low]));
          check(tag+'the page is the '+scheme+' theme',(lum(cols.bg)<.2)===bgWant,cols.bg)}
      }
      check(scheme+': no page errors, no dialogs while highlighting',page.errs.length===0&&page.dialogs.length===0,page.errs.join('|')+page.dialogs.join('|'));
      await ctx.close()}
    // ---------- markdown that must not run, HTML source, .url ----------
    {const {ctx,page}=await mk({viewport:{width:1440,height:900}});
      const ok=await openItem(page,ids['notes.md']);
      let mf=null;for(let i=0;i<50&&!mf;i++){mf=page.frames().find(f=>/view=frame/.test(f.url()));if(mf){try{if(!(await mf.evaluate(()=>document.body&&document.body.textContent.length>20)))mf=null}catch(e){mf=null}}if(!mf)await sleep(120)}
      await sleep(800);
      const md=await page.evaluate(()=>{const f=document.querySelector('#shview iframe');return {src:f.getAttribute('src'),sb:f.getAttribute('sandbox'),pwn:window.__pwn||null}});
      if(mf)Object.assign(md,await mf.evaluate(()=>({scripts:document.querySelectorAll('script').length,imgs:document.querySelectorAll('img').length,h1:document.querySelector('h1')?document.querySelector('h1').textContent:'',table:document.querySelectorAll('table').length,code:document.querySelectorAll('pre').length,pwn2:window.__pwn||null})));
      check('2 a Markdown file opens formatted (heading, table, code)',ok&&md.h1==='Release notes'&&md.table===1&&md.code>=1,JSON.stringify(md));
      check('2 …a <script> or an onerror handler inside it never runs: no dialog, nothing set on the page, no script or img in the rendered document',page.dialogs.length===0&&md.pwn===null&&md.pwn2==null&&md.scripts===0&&md.imgs===0,JSON.stringify([page.dialogs,md]));
      check('2 …and the frame has no scripts allowed',md.sb==null||!/allow-scripts/.test(md.sb));
      // .md "as written" shows the source as text
      await page.click('#shview .vmode');await sleep(600);
      check('2 …"Show as written" still never runs it',page.dialogs.length===0&&await page.evaluate(()=>!window.__pwn));
      // HTML: sandboxed page, View source chip
      await openItem(page,ids['page.html']);
      const pg=await page.evaluate(()=>{const f=document.querySelector('#shview iframe');return {sb:f&&f.getAttribute('sandbox'),chip:(document.querySelector('#shview .vmode')||{}).textContent}});
      check('2 a web page still runs in its sandboxed frame, with a "View source" chip',/allow-scripts/.test(pg.sb||'')&&!/same-origin/.test(pg.sb||'')&&pg.chip==='View source',JSON.stringify(pg));
      await page.click('#shview .vmode');
      const sv=await until(page,()=>{const p=document.querySelector('#shview pre.vpre');return p&&p.dataset.lang==='html'},null,6000);
      const src=await page.evaluate(()=>{const p=document.querySelector('#shview pre.vpre');return {frames:document.querySelectorAll('#shview iframe').length,text:p?p.textContent:'',tags:p?[...p.querySelectorAll('span.hk')].map(s=>s.textContent):[],attrs:p?[...p.querySelectorAll('span.ha')].map(s=>s.textContent):[],chip:document.querySelector('#shview .vmode').textContent}});
      check('2 View source shows the page as highlighted text (tags, attributes), not executed: no frame, the script text is shown',sv&&src.frames===0&&src.text===SAMPLES['page.html']&&src.tags.includes('<script')&&src.tags.includes('<h1')&&src.attrs.includes('id')&&src.chip==='View page',JSON.stringify(src));
      await page.click('#shview .vmode');
      check('2 …and View page goes back to the frame',await until(page,()=>!!document.querySelector('#shview iframe')&&!document.querySelector('#shview pre.vpre')));
      // .url
      await openItem(page,ids.pin);
      await until(page,()=>!!document.querySelector('#shview .vopen'),null,6000);
      const link=await page.evaluate(()=>{const a=document.querySelector('#shview .vopen');return a&&{href:a.href,rel:a.rel,target:a.target}});
      check('a link pin (.url) has an Open link button that opens the address in a new tab, no opener',link&&link.href==='https://hass-lab.example.test/local/test-report/ha-build-test-report.html'&&/noopener/.test(link.rel)&&link.target==='_blank',JSON.stringify(link));
      check('no page errors or dialogs',page.errs.length===0&&page.dialogs.length===0,page.errs.join('|')+page.dialogs.join('|'));
      await ctx.close()}
    // ---------- screenshots: desktop and phone, light and dark ----------
    if(OUT){
      const shots=[['deploy.ps1','ps1'],['backup.sh','sh'],['setup.bat','bat'],['notes.md','md'],['config.json','json']];
      for(const [vp,opts] of [['1440',{viewport:{width:1440,height:900}}],['390',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}]])
        for(const scheme of ['light','dark']){
          const {ctx,page}=await mk(opts,scheme);
          for(const [name,tag] of shots){await openItem(page,ids[name]);
            await until(page,()=>{const p=document.querySelector('#shview pre.vpre');const f=document.querySelector('#shview iframe');return (p&&p.dataset.lang)||(f&&f.contentDocument&&f.contentDocument.body&&f.contentDocument.body.textContent.length>20)},null,6000);await sleep(500);
            await page.screenshot({path:path.join(OUT,tag+'-'+vp+'-'+scheme+'.png')})}
          await ctx.close()}
    }
    // ---------- phone: nothing sideways in the viewer or the search ----------
    {const {ctx,page}=await mk({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2});
      await openItem(page,ids['deploy.ps1']);await until(page,()=>{const p=document.querySelector('#shview pre.vpre');return p&&p.dataset.lang},null,6000);
      const fit=await page.evaluate(()=>{const v=document.getElementById('shview');return {doc:document.documentElement.scrollWidth<=innerWidth+1,vw:v.scrollWidth<=v.clientWidth+1}});
      check('phone: the viewer with highlighted code fits the screen',fit.doc&&fit.vw,JSON.stringify(fit));
      await page.goto(base+'/files/?q=N1_Logo');await until(page,()=>!!window.boardFilesPage);await until(page,()=>{const s=window.boardFilesPage.state();return s.results&&s.results.n>0});
      const f2=await page.evaluate(()=>({doc:document.documentElement.scrollWidth<=innerWidth+1,n:document.querySelectorAll('#flist [data-id]').length}));
      check('phone: the search link opens with the result, nothing sideways',f2.doc&&f2.n===1,JSON.stringify(f2));
      check('phone: no page errors',page.errs.length===0,page.errs.join('|'));
      await ctx.close()}
  }finally{await browser.close();try{srv.kill('SIGKILL')}catch(e){}fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' Files pass A UI check(s)':'OK: all Files pass A UI checks passed');process.exit(fails?1:0);
})().catch(e=>{console.log('  FAIL crashed: '+(e&&e.stack||e));console.log('FAIL: crashed');process.exit(1)});
