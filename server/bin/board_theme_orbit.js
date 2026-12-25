/* board_theme_orbit.js (26 Nov 2026): the "Tactile" style's one script. It adds NO element and nothing that floats: it writes the status
   line of the Overview's display, as attributes on the count strip (.kpis) that the stylesheet prints with attr():
     data-msg    what is going on, in words ("! 1 needs you · 4 working", "4 working · 3 idle", "All quiet · 3 idle"), from the board:kpi event
     data-clk    the time, HH:MM (local)
     data-alarm  present while a session needs you (the line inverts; the word and the "!" carry it, not the colour)
   Loaded only while the style is chosen (it shares the stylesheet's hash); the attributes are removed when the style changes. */
(function(){
  var d=document.documentElement,kpi=null,timer=0;
  function on(){return d.dataset.style==='orbit'}
  function two(n){return (n<10?'0':'')+n}
  function words(){
    if(!kpi)return 'Standby';
    var a=kpi.needs|0,w=kpi.working|0,i=kpi.idle|0;
    if(a)return '! '+a+(a===1?' needs you':' need you')+(w?' / '+w+' working':'');
    if(w)return w+' working'+(i?' / '+i+' idle':'');
    if(i)return 'All quiet / '+i+' idle';
    return 'No live sessions'}
  function paint(){
    var k=document.querySelector('.kpis');if(!k)return;
    if(!on()){k.removeAttribute('data-msg');k.removeAttribute('data-clk');k.removeAttribute('data-alarm');return}
    var n=new Date(),m=words(),c=two(n.getHours())+':'+two(n.getMinutes());
    if(k.getAttribute('data-msg')!==m)k.setAttribute('data-msg',m);
    if(k.getAttribute('data-clk')!==c)k.setAttribute('data-clk',c);
    if(kpi&&(kpi.needs|0)>0)k.setAttribute('data-alarm','1');else k.removeAttribute('data-alarm')}
  function sync(){
    if(on()&&!timer)timer=setInterval(paint,15000);
    if(!on()&&timer){clearInterval(timer);timer=0}
    paint()}
  document.addEventListener('board:kpi',function(ev){kpi=ev.detail;paint()});
  document.addEventListener('board:style',function(){setTimeout(sync,0)});/* the event can fire a moment before the attribute is set: read it after */
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',sync);else sync();
})();
