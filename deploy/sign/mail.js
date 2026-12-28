// Mail for the signing service. DigitalOcean blocks SMTP to the outside, so Documenso speaks SMTP to this small server on the
// private container network, and it hands every message unchanged to the Gmail API over HTTPS: the same service account and
// sender as every other mail of ours. Node only, no packages.
//   node mail.js            the server on :2525
//   node mail.js --check    can we get a Gmail token? Sends nothing.
//   node mail.js --alert    stdin -> one mail to our own mailbox
'use strict';
const net = require('net');
const crypto = require('crypto');

const SENDER = process.env.GMAIL_SENDER || '';
const TOKEN_URL = process.env.TOKEN_URL || 'https://oauth2.googleapis.com/token';
const SEND_URL = process.env.SEND_URL || 'https://gmail.googleapis.com/upload/gmail/v1/users/' +
  encodeURIComponent(SENDER) + '/messages/send?uploadType=media';
const MAX = 35 * 1024 * 1024;                 // Gmail's own limit for one message
const b64u = (x) => Buffer.from(x).toString('base64url');
let cached = { token: '', until: 0 };

async function token() {
  if (cached.token && Date.now() < cached.until) return cached.token;
  const sa = JSON.parse(Buffer.from(process.env.GMAIL_SA_B64 || '', 'base64').toString('utf8'));
  const now = Math.floor(Date.now() / 1000);
  const head = b64u(JSON.stringify({ alg: 'RS256', typ: 'JWT' })) + '.' + b64u(JSON.stringify({
    iss: sa.client_email, sub: SENDER, scope: 'https://www.googleapis.com/auth/gmail.send',
    aud: TOKEN_URL, iat: now, exp: now + 3600 }));
  const jwt = head + '.' + crypto.sign('RSA-SHA256', Buffer.from(head), sa.private_key).toString('base64url');
  const r = await fetch(TOKEN_URL, { method: 'POST', signal: AbortSignal.timeout(20000),
    body: new URLSearchParams({ grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer', assertion: jwt }) });
  const d = await r.json().catch(() => ({}));
  if (!d.access_token) throw new Error('Google refused the token: ' + r.status + ' ' + (d.error || ''));
  cached = { token: d.access_token, until: Date.now() + 50 * 60 * 1000 };
  return cached.token;
}

async function send(raw) {
  const r = await fetch(SEND_URL, { method: 'POST', body: raw, signal: AbortSignal.timeout(120000),
    headers: { Authorization: 'Bearer ' + await token(), 'Content-Type': 'message/rfc822' } });
  if (!r.ok) throw new Error('Gmail answered ' + r.status + ' ' + (await r.text()).slice(0, 200).replace(/\s+/g, ' '));
}

// Gmail reads the recipients from the headers. One that is only in the envelope (a blind copy) gets a Bcc header, which
// Gmail removes again before delivery.
function withBcc(raw, rcpt) {
  const end = raw.indexOf('\r\n\r\n');
  const seen = raw.subarray(0, end < 0 ? raw.length : end).toString('latin1').replace(/\r\n[ \t]+/g, ' ').split('\r\n')
    .filter((l) => /^(to|cc|bcc):/i.test(l)).join(' ').toLowerCase();
  const missing = rcpt.filter((a) => !seen.includes(a.toLowerCase()));
  return missing.length ? Buffer.concat([Buffer.from('Bcc: ' + missing.join(', ') + '\r\n'), raw]) : raw;
}

function serve(sock) {
  let buf = Buffer.alloc(0), rcpt = [], data = false, busy = false;
  const say = (s) => sock.writable && sock.write(s + '\r\n');
  sock.setTimeout(180000, () => sock.destroy());
  sock.on('error', () => sock.destroy());
  say('220 sign-mail');

  async function pump() {
    if (busy) return;
    busy = true;
    try {
      for (;;) {
        if (data) {
          const end = buf.subarray(0, 3).equals(Buffer.from('.\r\n')) ? 0 : buf.indexOf('\r\n.\r\n');
          if (end < 0) {
            if (buf.length > MAX) { say('552 message too large'); sock.destroy(); }
            return;
          }
          const body = end === 0 ? Buffer.alloc(0) : buf.subarray(0, end + 2);
          buf = buf.subarray(end === 0 ? 3 : end + 5);
          data = false;
          // latin1 maps every byte to one character and back, so attachments survive the un-stuffing of the dots.
          const raw = withBcc(Buffer.from(body.toString('latin1').replace(/(^|\r\n)\.\./g, '$1.'), 'latin1'), rcpt);
          try {
            await send(raw);
            console.log('sent: %d recipient(s), %d bytes', rcpt.length, raw.length);
            say('250 sent');
          } catch (e) {
            console.log('NOT sent: ' + e.message);
            say('451 ' + e.message.replace(/[\r\n]+/g, ' ').slice(0, 200));       // Documenso tries the job again
          }
          rcpt = [];
          continue;
        }
        const nl = buf.indexOf('\r\n');
        if (nl < 0) {
          if (buf.length > 4096) sock.destroy();
          return;
        }
        const line = buf.subarray(0, nl).toString('latin1');
        buf = buf.subarray(nl + 2);
        const verb = line.slice(0, 4).toUpperCase();
        if (verb === 'EHLO') say('250-sign-mail\r\n250-SIZE ' + MAX + '\r\n250 8BITMIME');
        else if (verb === 'HELO') say('250 sign-mail');
        else if (verb === 'MAIL') { rcpt = []; say('250 ok'); }
        else if (verb === 'RCPT') {
          const m = /<([^<>\s,]+@[^<>\s,]+)>/.exec(line);
          if (m) rcpt.push(m[1]);
          say(m ? '250 ok' : '501 address?');
        } else if (verb === 'DATA') { data = rcpt.length > 0; say(data ? '354 go' : '503 no recipient'); }
        else if (verb === 'RSET') { rcpt = []; say('250 ok'); }
        else if (verb === 'NOOP') say('250 ok');
        else if (verb === 'QUIT') { say('221 bye'); sock.end(); return; }
        else say('502 not here');
      }
    } finally { busy = false; }
  }
  sock.on('data', (d) => { buf = Buffer.concat([buf, d]); pump(); });
}

const fail = (e) => { console.error(e.message); process.exit(1); };
if (process.argv.includes('--check')) token().then(() => console.log('Gmail token: ok'), fail);
else if (process.argv.includes('--alert')) {
  const text = require('fs').readFileSync(0, 'utf8');
  send(Buffer.from('From: ' + SENDER + '\r\nTo: ' + SENDER + '\r\nSubject: Herkos Sign needs a look\r\nMIME-Version: 1.0\r\n' +
    'Content-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\n' +
    Buffer.from(text).toString('base64').replace(/.{76}/g, '$&\r\n') + '\r\n')).then(() => console.log('alert sent'), fail);
} else net.createServer(serve).listen(Number(process.env.PORT_SMTP || 2525), '0.0.0.0', () => console.log('mail: ready'));
