"""board_mic: ONE owner of the browser's microphone (19 Nov 2026).

Dictation (terminal panel, board_control.py), the Ask bar (board_ask_client.js) and Conversation (board_flow.py) each opened
their own getUserMedia stream. On an Android phone a second capture opened while another was still held (or one that was
never released after an error) fails with NotReadableError, which the board showed as "No microphone: Could not start audio
source". Now every capture goes through `boardMic.open(owner, {onLost})`:
  - requests are serialised (a second waits for the first to settle, then takes over from it)
  - at most one live capture: before a new one opens, the previous owner's tracks are stopped and its onLost() is called
  - on NotReadableError / AbortError / TrackStartError everything is released, the page waits a moment and retries ONCE
  - `boardMic.msg(e)` words the failure: busy ("another app or Android Auto may be using it"), blocked, or none
  - `boardMic.release(stream)` stops a stream; `boardMic.live()` counts live audio tracks it issued (the test reads it)
"""

MIC_JS = r"""<script>
(function(){
var w=window,cur=null,issued=[],chain=Promise.resolve();
var AUDIO={audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}};
function liveOf(st){try{return st.getAudioTracks().filter(function(t){return t.readyState==='live'}).length}catch(e){return 0}}
function stop(st){try{st.getTracks().forEach(function(t){try{t.stop()}catch(e){}})}catch(e){}}
function drop(){issued=issued.filter(function(s){return liveOf(s)>0});
  if(cur&&liveOf(cur.stream)===0)cur=null}
function freeAll(why){drop();var c=cur;cur=null;issued.forEach(stop);issued=[];if(c&&c.onLost){try{c.onLost(why)}catch(e){}}}
function sleep(ms){return new Promise(function(r){setTimeout(r,ms)})}
function gum(){var md=navigator.mediaDevices;if(!md||!md.getUserMedia)return Promise.reject(new Error('this browser cannot use the microphone here (it needs Claude Control over HTTPS)'));return md.getUserMedia(AUDIO)}
function busy(e){return !!e&&(e.name==='NotReadableError'||e.name==='AbortError'||e.name==='TrackStartError')}
w.boardMic={
  open:function(owner,opt){
    /* serialised: a second request waits for the first to settle, then takes over from it, so two captures started in the
       same instant (double tap, Conversation re-listen over a tap) can never both be live */
    var run=function(){
      freeAll('taken');  /* one capture at a time: whoever held it lets go before the next asks */
      var want=function(st){drop();cur={owner:owner,stream:st,onLost:opt&&opt.onLost};issued.push(st);return st};
      return gum().then(want,function(e){
        if(!busy(e))throw e;freeAll('retry');return sleep(350).then(gum).then(want)})};
    var p=chain.then(run,run);
    chain=p.then(function(){},function(){});
    return p},
  reset:function(){freeAll('reset')},  /* every error path: nothing stays held */
  release:function(st){if(st)stop(st);drop()},
  live:function(){drop();return issued.reduce(function(n,s){return n+liveOf(s)},0)},
  owner:function(){drop();return cur&&cur.owner||null},
  msg:function(e){if(e&&(e.name==='NotAllowedError'||e.name==='SecurityError'))return 'Microphone blocked: allow it in site settings';
    if(busy(e))return 'Microphone busy: close the other app, then retry';
    if(e&&e.name==='NotFoundError')return 'No microphone found on this device';
    return 'No microphone: '+(e&&(e.message||e.name)||e)}
};
})();
</script>"""
