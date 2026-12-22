// Static server, no dependencies.  node tools/serve.mjs [port] [--mount /prefix=dir]
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const mounts = [];
let port = 8080;
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--mount') { const [p, d] = args[++i].split('='); mounts.push([p.replace(/\/$/, '') + '/', path.resolve(d)]); }
  else port = Number(args[i]);
}
const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json',
  '.glb': 'model/gltf-binary', '.hdr': 'application/octet-stream', '.png': 'image/png', '.jpg': 'image/jpeg', '.webp': 'image/webp' };

http.createServer((req, res) => {
  let url;
  try { url = decodeURIComponent(req.url.split('?')[0]); } catch { res.writeHead(400).end(); return; }
  if (url === '/') url = '/index.html';
  let base = root, rel = url;
  for (const [p, d] of mounts) if (url.startsWith(p)) { base = d; rel = url.slice(p.length - 1); }
  const file = path.join(base, path.normalize(rel));
  if (file !== base && !file.startsWith(base + path.sep)) { res.writeHead(403).end(); return; }
  fs.stat(file, (err, st) => {
    if (err || !st.isFile()) { res.writeHead(404).end('not found'); return; }
    res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream', 'Content-Length': st.size, 'Cache-Control': 'no-cache' });
    fs.createReadStream(file).pipe(res);
  });
}).listen(port, '127.0.0.1', () => console.log(`Survivor: http://127.0.0.1:${port}/`));
