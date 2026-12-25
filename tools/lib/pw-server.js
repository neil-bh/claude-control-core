#!/usr/bin/env node
// pw-server: one Chromium for a whole selftest worker. Prints its ws:// endpoint on stdout, then runs until stdin closes
// (the runner, tools/selftest-board, closes it at the end). Suites reach it through tools/lib/pw-shared.js.
const fs=require('fs'),path=require('path'),os=require('os');
const RB=process.env.RB||path.join(os.homedir(),'projects/remote-browser-core/server');
(async()=>{
  try{
    const chromium=require(path.join(RB,'node_modules/playwright-core')).chromium,findChromium=require(path.join(RB,'lib/_chromium')).findChromium;
    const srv=await chromium.launchServer({executablePath:findChromium(),args:['--no-sandbox'],handleSIGINT:false,handleSIGTERM:false});
    console.log(srv.wsEndpoint());
    const stop=()=>srv.close().catch(()=>{}).then(()=>process.exit(0));
    process.stdin.on('end',stop);process.stdin.on('close',stop);process.stdin.resume();
  }catch(e){console.log('none: '+e.message);process.exit(1)}
})();
