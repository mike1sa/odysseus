// Browser-level verification: loads the Odysseus SPA with a real session
// cookie in headless Chromium, checks the injected terminal overlay, opens the
// drawer, and confirms the ttyd iframe actually renders an xterm.
// Usage: node browser-check.mjs <cdpBase> <cookieValue>
const CDP = process.argv[2] || 'http://127.0.0.1:9223';
const COOKIE = process.argv[3];
const EXTRA = process.argv[4]; // optional: comma-separated cookies name=value

const j = (u, o) => fetch(u, o).then((r) => r.json());
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const targets = await j(CDP + '/json/list');
const page = targets.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
const logs = [];
ws.addEventListener('message', (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === 'Log.entryAdded') logs.push(m.params.entry);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
    logs.push({ source: 'console', text: (m.params.args || []).map((a) => a.value || a.description).join(' ') });
  }
});
await new Promise((r) => ws.addEventListener('open', r));
const send = (method, params = {}) => new Promise((res) => {
  const mid = ++id;
  pending.set(mid, res);
  ws.send(JSON.stringify({ id: mid, method, params }));
});
const evalJs = async (expr) => (await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true })).result?.result?.value;

await send('Page.enable');
await send('Runtime.enable');
await send('Log.enable');
await send('Network.enable');

const cookies = [['odysseus_session', COOKIE], ...(EXTRA ? EXTRA.split(',').map((p) => p.split('=')) : [])];
for (const [name, value] of cookies) {
  const r = await send('Network.setCookie', {
    name, value, domain: '100.117.143.55', path: '/', httpOnly: true, secure: false,
  });
  if (r.result?.success === false) console.log('setCookie failed for', name);
}

await send('Page.navigate', { url: 'http://100.117.143.55:7117/' });
await wait(6000);

console.log('url              :', await evalJs('location.href'));
console.log('button present   :', await evalJs("!!document.getElementById('ody-term-btn')"));
console.log('drawer hidden    :', await evalJs("document.getElementById('ody-term-drawer')?.hidden"));
console.log('csp meta/script  :', await evalJs("!!document.querySelector('script[src=\"/static/js/terminalPane.js\"]')"));
console.log('clicking button  :', await evalJs("document.getElementById('ody-term-btn').click(); 'clicked'"));
await wait(500);
console.log('drawer open      :', await evalJs("!document.getElementById('ody-term-drawer').hidden"));
console.log('iframe src       :', await evalJs("document.getElementById('ody-term-frame').getAttribute('src')"));
await wait(5000);
console.log('iframe body len  :', await evalJs("(()=>{try{return document.getElementById('ody-term-frame').contentDocument.body.innerHTML.length}catch(e){return 'ERR '+e.message}})()"));
console.log('xterm rendered   :', await evalJs("(()=>{try{return !!document.getElementById('ody-term-frame').contentDocument.querySelector('.xterm')}catch(e){return 'ERR '+e.message}})()"));
console.log('keydown shortcut :', await evalJs("document.getElementById('ody-term-drawer').hidden=true; document.dispatchEvent(new KeyboardEvent('keydown',{key:'`',ctrlKey:true,shiftKey:true,bubbles:true})); !document.getElementById('ody-term-drawer').hidden"));
console.log('csp/console logs :', JSON.stringify(logs.filter((l) => /csp|content security|refused/i.test(l.text || '')).slice(0, 3)));
console.log('all log entries  :', logs.length);
ws.close();
process.exit(0);
