// Minimal ttyd websocket probe: connects through the Caddy edge with the
// Odysseus session cookie, types a command, and prints the PTY output.
// Usage: node ws-test.mjs <url> <cookie>
import http from 'node:http';
import crypto from 'node:crypto';

const url = process.argv[2] || 'http://100.117.143.55:7117/terminal/ws';
const cookie = process.argv[3] || '';
const u = new URL(url);
const key = crypto.randomBytes(16).toString('base64');

function frame(text, op = 0x81) {
  const p = Buffer.from(text, 'utf8');
  let head;
  if (p.length < 126) {
    head = Buffer.from([op, 0x80 | p.length]);
  } else {
    head = Buffer.alloc(4);
    head[0] = op; head[1] = 0x80 | 126; head.writeUInt16BE(p.length, 2);
  }
  const mask = crypto.randomBytes(4);
  const body = Buffer.alloc(p.length);
  for (let i = 0; i < p.length; i++) body[i] = p[i] ^ mask[i % 4];
  return Buffer.concat([head, mask, body]);
}

function decode(buf) {
  // returns [messages[], rest]; handles text frames + ping/pong
  const out = [];
  let off = 0;
  while (off + 2 <= buf.length) {
    const b0 = buf[off], b1 = buf[off + 1];
    const op = b0 & 0x0f;
    let len = b1 & 0x7f, off2 = off + 2;
    if (len === 126) { len = buf.readUInt16BE(off2); off2 += 2; }
    else if (len === 127) { len = Number(buf.readBigUInt64BE(off2)); off2 += 8; }
    if (off2 + len > buf.length) break; // wait for more
    const payload = buf.subarray(off2, off2 + len);
    if (op === 1 || op === 2) out.push(payload.toString('utf8'));
    if (op === 8) { out.push('__CLOSE__'); }
    off = off2 + len;
  }
  return [out, buf.subarray(off)];
}

const req = http.request(u, {
  headers: {
    Connection: 'Upgrade',
    Upgrade: 'websocket',
    'Sec-WebSocket-Version': '13',
    'Sec-WebSocket-Key': key,
    'Sec-WebSocket-Protocol': 'tty',
    Origin: u.origin,
    Cookie: cookie,
  },
});
req.on('response', (res) => {
  console.log('RESPONSE', res.statusCode, res.headers['content-type'] || '');
  let b = '';
  res.on('data', (d) => (b += d));
  res.on('end', () => console.log('BODY', b.slice(0, 120)));
  process.exit(res.statusCode === 101 ? 0 : 1);
});
req.on('upgrade', (res, socket) => {
  console.log('UPGRADE', res.statusCode, 'accept-ok=', res.headers['sec-websocket-accept'] !== undefined);
  let acc = '';
  let buf = Buffer.alloc(0);
  const t0 = Date.now();
  socket.on('close', () => console.log('SOCKET CLOSE'));
  socket.on('error', (e) => console.log('SOCKET ERR', e.message));
  socket.on('data', (d) => {
    if (process.env.DBG) console.log('RAW', d.length, d.subarray(0,16).toString('hex'));
    buf = Buffer.concat([buf, d]);
    const [msgs, rest] = decode(buf);
    buf = rest;
    for (const m of msgs) {
      if (process.env.DBG) console.log('MSG', JSON.stringify(m.slice(0,80)));
      if (m === '__CLOSE__') continue;
      if (m[0] === '0') acc += m.slice(1);
      else if (m[0] === '1') acc += '';
      else acc += m;
    }
  });
  const OP = Number(process.env.OP || 0x81);
  socket.write(frame(JSON.stringify({ AuthToken: '', columns: 120, rows: 30 }), OP));
  setTimeout(() => socket.write(frame('0' + process.env.CMD + '\n', OP)), 500);
  if (process.env.RS) setTimeout(() => socket.write(frame('1' + JSON.stringify({columns:120,rows:30}), OP)), 300);
  setTimeout(() => {
    const clean = acc.replace(/\x1b\[[0-9;?]*[a-zA-Z]/g, '').replace(/[^\x20-\x7e\n]/g, '');
    const lines = clean.split('\n').filter((l) => l.trim()).slice(-12);
    console.log('--- PTY output tail ---');
    console.log(lines.join('\n'));
    console.log('--- matched:', acc.includes(process.env.EXPECT || 'MARKER_OK'), '---');
    socket.end();
    process.exit(0);
  }, Number(process.env.WAIT || 4000));
});
req.end();
setTimeout(() => { console.log('TIMEOUT'); process.exit(2); }, 12000);
