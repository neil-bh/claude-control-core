#!/usr/bin/env node
/* boardApi (server/bin/board_api_client.js): the lenient and throwing error modes, the options, and boardEsc/boardSafeToast.
   Pure node: a stub fetch, no browser, no board. */
const fs = require('fs'), path = require('path'), vm = require('vm')
const src = fs.readFileSync(path.join(__dirname, '..', 'server', 'bin', 'board_api_client.js'), 'utf8')
let bad = 0, calls = []
const check = (n, ok, d) => { console.log((ok ? 'ok   ' : 'FAIL ') + n + (ok ? '' : '  ' + (d || ''))); if (!ok) bad++ }
let next
const win = {}
const ctx = { window: win, fetch: (p, init) => { calls.push([p, init]); return Promise.resolve(next) }, String, JSON, Object, Promise }
vm.runInNewContext(src, ctx)
const json = (status, body) => ({ status, json: () => Promise.resolve(body) })
const text = status => ({ status, json: () => Promise.reject(new SyntaxError('Unexpected token <')) })
;(async () => {
  next = json(200, { ok: true, n: 1 })
  let j = await win.boardApi('/api/x', { a: 1 })
  check('json reply: parsed and .status set', j.ok === true && j.n === 1 && j.status === 200, JSON.stringify(j))
  const [p, init] = calls[0]
  check('POST with X-Board and a JSON body, no cache option by default', p === '/api/x' && init.method === 'POST' && init.headers['X-Board'] === '1' && init.body === '{"a":1}' && !('cache' in init))
  next = json(409, { ok: false, error: 'busy' })
  j = await win.boardApi('/api/x')
  check('a JSON error reply is passed through with its status', j.error === 'busy' && j.status === 409)
  check('no body sends {}', calls[calls.length - 1][1].body === '{}')
  next = text(502)
  j = await win.boardApi('/api/x', {})
  check('lenient mode: a non-JSON reply resolves {ok:false,status,error}', j.ok === false && j.status === 502 && /answered 502$/.test(j.error), JSON.stringify(j))
  j = await win.boardApi('/api/x', {}, { err: 'HTTP ' })
  check('lenient mode: err option changes the text prefix', j.error === 'HTTP 502', JSON.stringify(j))
  let thrown = null
  try { await win.boardApi('/api/x', {}, { throw: true }) } catch (e) { thrown = e }
  check('throw mode: a non-JSON reply rejects with the parse error', thrown instanceof SyntaxError, String(thrown))
  next = json(200, { ok: true })
  await win.boardApi('/api/x', {}, { cache: true })
  check('cache option sends cache:no-store', calls[calls.length - 1][1].cache === 'no-store')
  next = json(200, { ok: true })
  j = await win.boardApi('/api/x', {}, { plain: true })
  check('plain mode: the reply untouched (no .status)', j.ok === true && !('status' in j), JSON.stringify(j))
  thrown = null; next = text(500)
  try { await win.boardApi('/api/x', {}, { plain: true }) } catch (e) { thrown = e }
  check('plain mode: a non-JSON reply rejects', thrown instanceof SyntaxError)
  check('boardEsc escapes the five characters and null', win.boardEsc('<a href="x">&\'') === '&lt;a href=&quot;x&quot;&gt;&amp;&#39;' && win.boardEsc(null) === '')
  check('boardSafeToast is null when no toast exists', win.boardSafeToast('hi') === null)
  win.boardToast = (t, o) => t + ':' + (o && o.kind)
  check('boardSafeToast passes through to window.boardToast, resolved at call time', win.boardSafeToast('hi', { kind: 'warn' }) === 'hi:warn')
  console.log(bad ? bad + ' FAILED' : 'all passed')
  process.exit(bad ? 1 : 0)
})()
