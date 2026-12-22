const CDP = process.argv[2] || 'http://127.0.0.1:9223';
const COOKIE = process.argv[3];
const j = (u) => fetch(u).then((r) => r.json());
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const targets = await j(CDP + '/json/list');
const page = targets.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
let id = 0; const pending = new Map(); const logs = [];
ws.addEventListener('message', (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === 'Log.entryAdded') logs.push(m.params.entry);
});
await new Promise((r) => ws.addEventListener('open', r));
const send = (method, params = {}) => new Promise((res) => {
  const mid = ++id; pending.set(mid, res);
  ws.send(JSON.stringify({ id: mid, method, params }));
});
const ev = async (expr) => (await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true })).result?.result?.value;
await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable'); await send('Network.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Network.setCookie', { name: 'odysseus_session', value: COOKIE, domain: '100.117.143.55', path: '/', httpOnly: true, secure: false });
await send('Page.navigate', { url: 'http://100.117.143.55:7117/' });
await wait(7000);
console.log('rail button      :', await ev("!!document.getElementById('rail-terminal')"));
console.log('open panel       :', await ev("window.odyTerminal.open({host:'omarchy-3',command:'ssh -t omarchy-3 herdr',title:'~/ssh'}); 'ok'"));
await wait(16000);
console.log('xterm theme bg   :', await ev("(()=>{try{return document.getElementById('ody-term-frame').contentWindow.term.options.theme.background}catch(e){return 'ERR '+e.message}})()"));
console.log('xterm font       :', await ev("(()=>{try{return document.getElementById('ody-term-frame').contentWindow.term.options.fontFamily}catch(e){return 'ERR'}})()"), );
console.log('scanline css     :', await ev("(()=>{try{return !!document.getElementById('ody-term-frame').contentDocument.getElementById('ody-rice-style')}catch(e){return 'ERR'}})()"));
console.log('chrome accent    :', await ev("getComputedStyle(document.querySelector('#ody-term-modal .ody-term-content')).getPropertyValue('--ody-term-accent')"));
console.log('toggle -> amber  :', await ev("document.getElementById('ody-term-theme').click(); 'ok'"));
await wait(700);
console.log('amber bg         :', await ev("(()=>{try{return document.getElementById('ody-term-frame').contentWindow.term.options.theme.background}catch(e){return 'ERR'}})()"));
console.log('amber chrome     :', await ev("getComputedStyle(document.querySelector('#ody-term-modal .ody-term-content')).getPropertyValue('--ody-term-accent')"));
console.log('stored skin      :', await ev("localStorage.getItem('ody.terminal.theme')"));
const shot = await send('Page.captureScreenshot', { format: 'png' });
if (shot.result?.data) {
  const fs = await import('node:fs');
  fs.writeFileSync('/home/game/intel/reports/native-terminal-panel.png', Buffer.from(shot.result.data, 'base64'));
  console.log('screenshot       : /home/game/intel/reports/native-terminal-panel.png');
}
console.log('csp violations   :', JSON.stringify(logs.filter((l) => /csp|content security|refused/i.test(l.text || '')).slice(0, 5)));
ws.close(); process.exit(0);
