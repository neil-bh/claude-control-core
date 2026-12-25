#!/usr/bin/env node
// Proves the clean-state guarantee behind shared browsers: one Chromium, two successive contexts; the first is dirtied
// (cookie, localStorage, sessionStorage, IndexedDB, a service worker, the HTTP cache), the second sees none of it. Also
// that a context a client leaks is gone once it disconnects. Run alone it uses its own browser; under
// tools/selftest-board it goes through the worker's shared one (PW_WS_ENDPOINT).
const fs=require('fs'),path=require('path'),os=require('os'),http=require('http');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP pw-shared: no playwright');process.exit(0)}
if(!findChromium()){console.log('  SKIP pw-shared: no Chromium');process.exit(0)}
const shared=require('./lib/pw-shared');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+x+')':''));if(!c)fails++};
let hits=0;
const srv=http.createServer((q,r)=>{
  if(q.url==='/sw.js'){r.writeHead(200,{'content-type':'text/javascript'});return r.end('self.addEventListener("fetch",()=>{})')}
  if(q.url==='/cached'){hits++;r.writeHead(200,{'content-type':'text/plain','cache-control':'max-age=3600'});return r.end('x')}
  r.writeHead(200,{'content-type':'text/html'});r.end('<!doctype html><title>t</title>');
});
(async()=>{
  await new Promise(r=>srv.listen(0,'127.0.0.1',r));
  const base='http://127.0.0.1:'+srv.address().port;
  const probe=async ctx=>{
    const p=await ctx.newPage();await p.goto(base+'/');
    const s=await p.evaluate(()=>({ck:document.cookie,ls:localStorage.getItem('k'),ss:sessionStorage.getItem('k')}));
    s.dbs=await p.evaluate(async()=>(await indexedDB.databases()).length);
    s.sw=await p.evaluate(async()=>(await navigator.serviceWorker.getRegistrations()).length);
    const before=hits;await p.evaluate(()=>fetch('/cached').then(r=>r.text()));s.refetched=hits>before;
    return {p,s};
  };
  const b1=await shared.launch(chromium,findChromium);
  const mode=process.env.PW_WS_ENDPOINT?'shared':'own';
  const c1=await b1.newContext();
  let {p,s}=await probe(c1);
  check('a fresh context starts empty ('+mode+' browser)',!s.ck&&s.ls===null&&s.ss===null&&s.dbs===0&&s.sw===0&&s.refetched,JSON.stringify(s));
  await p.evaluate(async()=>{document.cookie='k=1';localStorage.setItem('k','1');sessionStorage.setItem('k','1');
    await new Promise(r=>{const q=indexedDB.open('d');q.onupgradeneeded=()=>q.result.createObjectStore('s');q.onsuccess=()=>{q.result.close();r()}});
    await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;});
  const dirty=await p.evaluate(async()=>({ck:document.cookie,ls:localStorage.getItem('k'),dbs:(await indexedDB.databases()).length,sw:(await navigator.serviceWorker.getRegistrations()).length}));
  const before=hits;await p.evaluate(()=>fetch('/cached').then(r=>r.text()));
  check('the first context really was dirtied (cookie, storage, IndexedDB, service worker, HTTP cache)',dirty.ck==='k=1'&&dirty.ls==='1'&&dirty.dbs===1&&dirty.sw===1&&hits===before,JSON.stringify(dirty));
  await c1.close();
  const c2=await b1.newContext();
  ({p,s}=await probe(c2));
  check('the next context sees no cookie',!s.ck);
  check('...no localStorage or sessionStorage',s.ls===null&&s.ss===null);
  check('...no IndexedDB database',s.dbs===0);
  check('...no service worker',s.sw===0);
  check('...and an empty HTTP cache (the cached URL is fetched again)',s.refetched);
  const leak=await b1.newContext();await (await leak.newPage()).goto(base+'/');
  await b1.close();
  const b2=await shared.launch(chromium,findChromium);
  check('after a client disconnects, a leaked context is gone',b2.contexts().length===0,String(b2.contexts().length));
  await b2.close();srv.close();
  console.log(fails?'FAIL: '+fails+' check(s)':'OK');process.exit(fails?1:0);
})().catch(e=>{console.log('  FAIL crashed: '+e.message);process.exit(1)});
