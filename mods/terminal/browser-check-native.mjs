// Native terminal panel verification.
// Usage: node browser-check-native.mjs <cdpBase> <cookieValue> [command]
const CDP = process.argv[2] || 'http://127.0.0.1:9223';
const COOKIE = process.argv[3];
const COMMAND = process.argv[4] || '';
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
await send('Network.setCookie', {
  name: 'odysseus_session', value: COOKIE, domain: '100.117.143.55', path: '/', httpOnly: true, secure: false,
});
await send('Page.navigate', { url: 'http://100.117.143.55:7117/' });
await wait(7000);

console.log('url                :', await evalJs('location.href'));
console.log('rail button        :', await evalJs("!!document.getElementById('rail-terminal')"));
console.log('rail button class  :', await evalJs("document.getElementById('rail-terminal')?.className"));
console.log('legacy fab absent  :', await evalJs("!document.getElementById('ody-term-btn')"));
console.log('native class chain :', await evalJs("window.odyTerminal && !!window.odyTerminal.open"));
console.log('modal hidden first :', await evalJs("document.getElementById('ody-term-modal') ? document.getElementById('ody-term-modal').classList.contains('hidden') : 'not-built'"));
// Same call the chat ui-action handler makes.
console.log('open via API       :', await evalJs(`window.odyTerminal.open(${JSON.stringify({ host: 'omarchy-3', command: COMMAND, title: COMMAND ? 'Terminal · omarchy-3' : 'Terminal' })}); 'ok'`));
await wait(1200);
console.log('modal visible      :', await evalJs("(()=>{const m=document.getElementById('ody-term-modal');return m && !m.classList.contains('hidden')})()"));
console.log('has modal-header   :', await evalJs("!!document.querySelector('#ody-term-modal .modal-header h4')"));
console.log('has close btn      :', await evalJs("!!document.querySelector('#ody-term-modal .close-btn')"));
console.log('has minimize btn   :', await evalJs("!!document.querySelector('#ody-term-modal .modal-minimize-btn')"));
console.log('draggable header   :', await evalJs("getComputedStyle(document.querySelector('#ody-term-modal .modal-header')).cursor"));
console.log('iframe src         :', await evalJs("document.getElementById('ody-term-frame').getAttribute('src')"));
console.log('title text         :', await evalJs("document.getElementById('ody-term-title')?.textContent"));
await wait(14000);
console.log('xterm rendered     :', await evalJs("(()=>{try{return !!document.getElementById('ody-term-frame').contentDocument.querySelector('.xterm')}catch(e){return 'ERR '+e.message}})()"));
console.log('csp violations     :', JSON.stringify(logs.filter((l) => /csp|content security|refused/i.test(l.text || '')).slice(0, 5)));
console.log('console errors     :', JSON.stringify(logs.filter((l) => l.source === 'console').slice(0, 5)));
ws.close();
process.exit(0);
