// pw-shared: launch() for the UI suites. Under tools/selftest-board a Chromium per worker is already running
// (PW_WS_ENDPOINT); connect to it instead of starting one. Standalone, or when the suite needs its own flags (fake media
// devices, autoplay policy), it launches normally.
//
// Clean state: every suite makes a fresh BrowserContext per scenario (cookies, localStorage, IndexedDB, service workers
// and cache are per context, so none survives into the next), and contexts a suite leaks are closed by the server when
// its connection drops. browser.close() on a connected browser only disconnects; the worker's Chromium lives on.
// Proven by tools/test-board-pw-shared.js.
exports.launch=async function(chromium,findChromium,args){
  const ws=process.env.PW_WS_ENDPOINT;
  if(ws&&!args){try{return await chromium.connect(ws,{timeout:10000})}catch(e){}}
  return chromium.launch({executablePath:findChromium(),args:['--no-sandbox'].concat(args||[])});
};
