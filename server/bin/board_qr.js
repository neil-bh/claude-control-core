/* board_qr.js: a small QR Code encoder for the sign-in page's authenticator setup (0.78.0). No library, no network.
   Byte mode, error correction level M, versions 1 to 10 (up to 213 bytes: an otpauth link is about 120). window.boardQR.encode(text)
   returns {size, get(x,y)} (true = dark module) or null when the text is too long; window.boardQR.svg(text, px) is an inline
   <svg> string with a 4-module quiet zone, dark modules in currentColor-free fixed colours so a scanner always sees black on white.
   Checked against `qrencode -l M` module for module in tools/test-board-auth-ui.js. The same file is require()-able in node. */
(function(root){
  'use strict';
  var EXP=new Array(512),LOG=new Array(256),i,x=1;
  for(i=0;i<255;i++){EXP[i]=x;LOG[x]=i;x<<=1;if(x&256)x^=0x11d}
  for(i=255;i<512;i++)EXP[i]=EXP[i-255];
  function mul(a,b){return a&&b?EXP[LOG[a]+LOG[b]]:0}
  function gen(n){var g=[1],j,k;for(j=0;j<n;j++){var ng=new Array(g.length+1).fill(0);for(k=0;k<g.length;k++){ng[k]^=g[k];ng[k+1]^=mul(g[k],EXP[j])}g=ng}return g}
  function rs(data,n){var g=gen(n),r=new Array(n).fill(0),j,k;
    for(j=0;j<data.length;j++){var f=data[j]^r[0];r.shift();r.push(0);if(f)for(k=0;k<n;k++)r[k]^=mul(g[k+1],f)}return r}
  /* level M: [ec codewords per block, blocks of the first size, data codewords of the first size, blocks of the second size, data codewords of the second size] */
  var M=[null,[10,1,16,0,0],[16,1,28,0,0],[26,1,44,0,0],[18,2,32,0,0],[24,2,43,0,0],[16,4,27,0,0],[18,4,31,0,0],[22,2,38,2,39],[22,3,36,2,37],[26,4,43,1,44]];
  var ALIGN=[null,[],[6,18],[6,22],[6,26],[6,30],[6,34],[6,22,38],[6,24,42],[6,26,46],[6,28,50]];
  function dataCap(v){var m=M[v];return m[1]*m[2]+m[3]*m[4]}
  function bch(v,poly,hb){var d=v<<hb,pl=0,t=poly;while(t){pl++;t>>=1}pl--;
    for(var b=31;b>=0;b--){if(d>>>b&1&&b>=pl)d^=poly<<(b-pl)}return v<<hb|d}
  function bytesOf(s){var o=[],j,c;s=unescape(encodeURIComponent(s));for(j=0;j<s.length;j++){c=s.charCodeAt(j);o.push(c)}return o}
  function build(text,mask,v,words){
    var n=17+4*v,mod=[],fn=[],r,c;
    for(r=0;r<n;r++){mod.push(new Array(n).fill(false));fn.push(new Array(n).fill(false))}
    function set(r,c,d){if(r<0||c<0||r>=n||c>=n)return;mod[r][c]=!!d;fn[r][c]=true}
    function finder(r0,c0){for(var dr=-1;dr<=7;dr++)for(var dc=-1;dc<=7;dc++){
      var on=dr>=0&&dr<=6&&dc>=0&&dc<=6&&(dr===0||dr===6||dc===0||dc===6||(dr>=2&&dr<=4&&dc>=2&&dc<=4));set(r0+dr,c0+dc,on)}}
    finder(0,0);finder(0,n-7);finder(n-7,0);
    var al=ALIGN[v],a,b;
    for(a=0;a<al.length;a++)for(b=0;b<al.length;b++){
      if((a===0&&b===0)||(a===0&&b===al.length-1)||(a===al.length-1&&b===0))continue;
      for(var dr=-2;dr<=2;dr++)for(var dc=-2;dc<=2;dc++)set(al[a]+dr,al[b]+dc,Math.max(Math.abs(dr),Math.abs(dc))!==1)}
    for(c=8;c<n-8;c++){set(6,c,c%2===0)}
    for(r=8;r<n-8;r++){set(r,6,r%2===0)}
    set(n-8,8,true);
    /* reserve the format areas; filled below */
    for(c=0;c<9;c++)fn[8][c]=true;for(r=0;r<9;r++)fn[r][8]=true;
    for(c=n-8;c<n;c++)fn[8][c]=true;for(r=n-8;r<n;r++)fn[r][8]=true;
    if(v>=7){var vi=bch(v,0x1f25,12);
      for(i=0;i<18;i++){var bit=vi>>i&1,rr=Math.floor(i/3),cc=i%3+n-11;set(rr,cc,bit);set(cc,rr,bit)}}
    /* data placement */
    var bits=[],j,k;for(j=0;j<words.length;j++)for(k=7;k>=0;k--)bits.push(words[j]>>k&1);
    var rem=v===1?0:v<=6?7:0;for(j=0;j<rem;j++)bits.push(0);
    var bi=0,up=true;
    for(c=n-1;c>0;c-=2){if(c===6)c=5;
      for(j=0;j<n;j++){r=up?n-1-j:j;
        for(k=0;k<2;k++){var cc2=c-k;if(fn[r][cc2])continue;
          var d=bi<bits.length?bits[bi]===1:false;bi++;
          var m=false;switch(mask){case 0:m=(r+cc2)%2===0;break;case 1:m=r%2===0;break;case 2:m=cc2%3===0;break;case 3:m=(r+cc2)%3===0;break;
            case 4:m=(Math.floor(r/2)+Math.floor(cc2/3))%2===0;break;case 5:m=(r*cc2)%2+(r*cc2)%3===0;break;case 6:m=((r*cc2)%2+(r*cc2)%3)%2===0;break;default:m=((r+cc2)%2+(r*cc2)%3)%2===0}
          mod[r][cc2]=d!==m}}
      up=!up}
    /* format information: level M = 00, then the mask */
    var f=(bch(0<<3|mask,0x537,10))^0x5412;
    for(i=0;i<15;i++){var bt=f>>i&1;
      if(i<6)mod[i][8]=!!bt;else if(i<8)mod[i+1][8]=!!bt;else mod[n-15+i][8]=!!bt;
      if(i<8)mod[8][n-1-i]=!!bt;else if(i<9)mod[8][15-i]=!!bt;else mod[8][15-i-1]=!!bt}
    mod[n-8][8]=true;
    return mod}
  function penalty(mod){var n=mod.length,p=0,r,c,run,col;
    for(r=0;r<n;r++){run=1;for(c=1;c<n;c++){if(mod[r][c]===mod[r][c-1]){run++;if(run===5)p+=3;else if(run>5)p++}else run=1}}
    for(c=0;c<n;c++){run=1;for(r=1;r<n;r++){if(mod[r][c]===mod[r-1][c]){run++;if(run===5)p+=3;else if(run>5)p++}else run=1}}
    for(r=0;r<n-1;r++)for(c=0;c<n-1;c++){col=mod[r][c];if(col===mod[r][c+1]&&col===mod[r+1][c]&&col===mod[r+1][c+1])p+=3}
    var A=[1,0,1,1,1,0,1,0,0,0,0],B=[0,0,0,0,1,0,1,1,1,0,1],q;
    for(r=0;r<n;r++)for(c=0;c<=n-11;c++){var a1=true,b1=true,a2=true,b2=true;
      for(q=0;q<11;q++){var x1=mod[r][c+q]?1:0,y1=mod[c+q][r]?1:0;
        if(x1!==A[q])a1=false;if(x1!==B[q])b1=false;if(y1!==A[q])a2=false;if(y1!==B[q])b2=false}
      if(a1)p+=40;if(b1)p+=40;if(a2)p+=40;if(b2)p+=40}
    var dark=0;for(r=0;r<n;r++)for(c=0;c<n;c++)if(mod[r][c])dark++;
    p+=Math.floor(Math.abs(dark*20-n*n*10)/(n*n))*10;
    return p}
  function encode(text,force){
    var data=bytesOf(String(text)),v;
    for(v=1;v<=10;v++){var cc=v<10?8:16;if(4+cc+data.length*8<=dataCap(v)*8)break}
    if(v>10)return null;
    var cc2=v<10?8:16,bits=[];
    function put(val,len){for(var k=len-1;k>=0;k--)bits.push(val>>k&1)}
    put(4,4);put(data.length,cc2);data.forEach(function(b){put(b,8)});
    var cap=dataCap(v)*8;put(0,Math.min(4,cap-bits.length));while(bits.length%8)bits.push(0);
    var words=[],j;for(j=0;j<bits.length;j+=8){var w=0;for(var k=0;k<8;k++)w=w<<1|bits[j+k];words.push(w)}
    for(var pad=0;words.length<dataCap(v);pad++)words.push(pad%2?0x11:0xec);
    var m=M[v],blocks=[],pos=0,b;
    for(b=0;b<m[1]+m[3];b++){var len=b<m[1]?m[2]:m[4];blocks.push({d:words.slice(pos,pos+len)});pos+=len}
    blocks.forEach(function(bl){bl.e=rs(bl.d,m[0])});
    var out=[],maxd=Math.max(m[2],m[4]);
    for(j=0;j<maxd;j++)blocks.forEach(function(bl){if(j<bl.d.length)out.push(bl.d[j])});
    for(j=0;j<m[0];j++)blocks.forEach(function(bl){out.push(bl.e[j])});
    var best=null,bp=1e9,mk;
    for(mk=0;mk<8;mk++){if(force!=null&&mk!==force)continue;var mod=build(text,mk,v,out),pn=penalty(mod);if(pn<bp){bp=pn;best=mod}}
    return {size:best.length,version:v,get:function(x,y){return !!(best[y]&&best[y][x])}}}
  function svg(text,px){var q=encode(text);if(!q)return '';var n=q.size,z=4,s=n+2*z,d='',x,y;
    for(y=0;y<n;y++){var run=0;for(x=0;x<=n;x++){if(x<n&&q.get(x,y))run++;else{if(run)d+='M'+(x-run+z)+' '+(y+z)+'h'+run+'v1h-'+run+'z';run=0}}}
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+s+' '+s+'" width="'+(px||200)+'" height="'+(px||200)+'" shape-rendering="crispEdges" role="img" aria-label="QR code for your authenticator app">'+
      '<rect width="'+s+'" height="'+s+'" fill="#fff"/><path d="'+d+'" fill="#000"/></svg>'}
  var api={encode:encode,svg:svg};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.boardQR=api;
})(typeof window!=='undefined'?window:this);
