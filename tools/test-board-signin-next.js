#!/usr/bin/env node
// safeNext() in server/bin/board_signin.js (0.80.0, finding 5 of the sign-in review): the ?next= redirect target must stay on this
// origin. Pure function test: the function's source is cut out of the page script and run with an explicit search string and origin.
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'server', 'bin', 'board_signin.js'), 'utf8');
const m = /function safeNext\(search,origin\)\{[\s\S]*?\n(?=var NEXT=)/.exec(src);
if (!m) { console.log('FAIL: safeNext not found'); process.exit(1); }
const safeNext = new Function(m[0] + '; return safeNext;')();
const O = 'https://box.tail1.ts.net';
let fails = 0;
function t(name, search, want) {
  const got = safeNext(search, O);
  const ok = got === want;
  console.log((ok ? '  PASS ' : '  FAIL ') + name + (ok ? '' : `  (got ${JSON.stringify(got)})`));
  if (!ok) fails++;
}
const q = v => '?next=' + encodeURIComponent(v);
t('no next -> /', '', '/');
t('a plain path is kept', q('/term/'), '/term/');
t('path with query and hash is kept', q('/a/b?x=1#h'), '/a/b?x=1#h');
t('TAB then slash (the review case) -> /', q('/\t/evil.example'), '/');
t('raw %09 -> /', '?next=/%09/evil.example', '/');
t('raw %0a -> /', '?next=/%0a/evil.example', '/');
t('%0d%0a -> /', '?next=/%0d%0a/evil.example', '/');
t('space inside -> /', q('/ /evil.example'), '/');
t('// scheme-relative -> /', q('//evil.example'), '/');
t('/\\ -> /', q('/\\evil.example'), '/');
t('backslash later -> /', q('/a\\b'), '/');
t('https://evil -> /', q('https://evil.example/'), '/');
t('scheme-relative with tabs -> /', q('/\t\t/evil.example'), '/');
t('javascript: -> /', q('javascript:alert(1)'), '/');
t('/javascript: stays a harmless path', q('/javascript:alert(1)'), '/javascript:alert(1)');
t('data: -> /', q('data:text/html,x'), '/');
t('relative no slash -> /', q('evil.example'), '/');
t('NUL byte -> /', '?next=/%00/evil', '/');
t('unicode line separator -> /', q('/ /evil'), '/');
console.log(fails ? `FAIL: ${fails} check(s) failed` : 'OK: all checks passed');
process.exit(fails ? 1 : 0);
