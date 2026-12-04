const http = require('http');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const PORT = process.env.PORT || 3000;
const BOT_API_URL = process.env.BOT_API_URL || 'http://127.0.0.1:18080';
const API_SECRET = process.env.API_SECRET || 'blub_internal_secret_change_me';

const mimeTypes = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.webp': 'image/webp'
};

function sign(bodyStr) {
  return crypto.createHmac('sha256', API_SECRET).update(bodyStr).digest('hex');
}

function proxyToBot(method, urlPath, query, bodyObj, telegramInitData) {
  return new Promise((resolve, reject) => {
    const bodyStr = bodyObj ? JSON.stringify(bodyObj) : '';
    const url = new URL(BOT_API_URL + urlPath + (query ? '?' + query : ''));
    const options = {
      method,
      hostname: url.hostname,
      port: url.port,
      path: url.pathname + url.search,
      headers: { 'Content-Type': 'application/json', 'X-Telegram-Init-Data': telegramInitData || '' }
    };
    if (bodyStr) {
      options.headers['X-Signature'] = sign(bodyStr);
      options.headers['Content-Length'] = Buffer.byteLength(bodyStr);
    }
    const req = http.request(options, (res) => {
      let chunks = '';
      const responseChunks = [];
      res.on('data', (chunk) => responseChunks.push(Buffer.from(chunk)));
      res.on('end', () => resolve({
        status: res.statusCode,
        body: Buffer.concat(responseChunks),
        contentType: res.headers['content-type'] || 'application/json; charset=utf-8',
        cacheControl: res.headers['cache-control']
      }));
    });
    req.on('error', reject);
    if (bodyStr) req.write(bodyStr);
    req.end();
  });
}

const server = http.createServer(async (req, res) => {
  const urlObj = new URL(req.url || '/', `http://${req.headers.host}`);
  const pathname = urlObj.pathname;
  const query = urlObj.searchParams.toString();

  // --- API прокси ---
  if (pathname.startsWith('/api/')) {
    try {
      let bodyObj = null;
      if (req.method === 'POST') {
        const raw = await new Promise((resolve) => {
          let chunks = '';
          req.on('data', (c) => { chunks += c; });
          req.on('end', () => resolve(chunks));
        });
        try {
          bodyObj = raw ? JSON.parse(raw) : {};
        } catch {
          bodyObj = {};
        }
      }
      const r = await proxyToBot(req.method, pathname, query, bodyObj, req.headers['x-telegram-init-data']);
      const responseHeaders = { 'Content-Type': r.contentType };
      if (r.cacheControl) responseHeaders['Cache-Control'] = r.cacheControl;
      res.writeHead(r.status, responseHeaders);
      res.end(r.body);
    } catch (e) {
      res.writeHead(502, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: 'bot unreachable', detail: String(e) }));
    }
    return;
  }

  // --- статика ---
  let url = (req.url || '/').split('?')[0].replace(/^\/+/, '') || 'index.html';
  const publicDir = path.join(__dirname, 'public');
  const filePath = path.join(publicDir, path.normalize(url));
  const resolvedPath = path.resolve(filePath);
  const resolvedPublic = path.resolve(publicDir);
  if (!resolvedPath.startsWith(resolvedPublic + path.sep) && resolvedPath !== resolvedPublic) {
    res.writeHead(403);
    res.end('Доступ запрещён');
    return;
  }
  const extname = path.extname(resolvedPath).toLowerCase();
  const contentType = mimeTypes[extname] || 'application/octet-stream';

  fs.readFile(resolvedPath, (error, content) => {
    if (error) {
      if (error.code === 'ENOENT') {
        res.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end('Файл не найден', 'utf-8');
      } else {
        res.writeHead(500);
        res.end('Ошибка сервера: ' + error.code);
      }
    } else {
      res.writeHead(200, { 'Content-Type': contentType });
      res.end(content);
    }
  });
});

// Bothost's generated Dockerfile starts `node app.js` directly. Install
// Python requirements first because the platform currently installs only npm deps.
let botProcess = null;
let stopping = false;

function startPythonBot() {
  // Alpine marks its system Python as externally managed (PEP 668).
  // Keep all third-party packages inside an application-local venv.
  const venvPython = path.join(__dirname, '.venv', 'bin', 'python');
  console.log('[boot] Creating Python virtual environment and installing requirements');
  const installer = spawn('python3', [
    '-m', 'venv', path.join(__dirname, '.venv')
  ], { cwd: __dirname, env: process.env, stdio: 'inherit' });

  installer.on('error', (error) => {
    console.error('[boot] Could not create Python virtual environment:', error);
  });
  installer.on('exit', (code, signal) => {
    if (stopping) return;
    if (code !== 0) {
      console.error(`[boot] Python venv creation failed (code=${code}, signal=${signal || 'none'}).`);
      return;
    }
    const pip = spawn(venvPython, [
      '-m', 'pip', 'install', '--disable-pip-version-check',
      '-r', path.join(__dirname, 'requirements.txt')
    ], { cwd: __dirname, env: process.env, stdio: 'inherit' });
    pip.on('error', (error) => {
      console.error('[boot] Could not install Python requirements:', error);
    });
    pip.on('exit', (pipCode, pipSignal) => {
      if (stopping) return;
      if (pipCode !== 0) {
        console.error(`[boot] Python dependency installation failed (code=${pipCode}, signal=${pipSignal || 'none'}).`);
        return;
      }
      console.log('[boot] Python dependencies installed in .venv; starting Telegram bot/API');
      botProcess = spawn(venvPython, [path.join(__dirname, 'bot.py')], {
        cwd: __dirname,
        env: process.env,
        stdio: 'inherit'
      });
      botProcess.on('error', (error) => {
        console.error('[boot] Failed to start Python bot:', error);
      });
      botProcess.on('exit', (botCode, botSignal) => {
        console.error(`[boot] Python bot exited (code=${botCode}, signal=${botSignal || 'none'}). Web server remains available.`);
      });
    });
  });
}

function stopChildren() {
  stopping = true;
  if (botProcess && !botProcess.killed) botProcess.kill('SIGTERM');
}
process.on('SIGTERM', stopChildren);
process.on('SIGINT', stopChildren);

server.listen(PORT, '0.0.0.0', () => {
  console.log(`✅ Сервер запущен на порту ${PORT}`);
  console.log(`🔗 Bot API: ${BOT_API_URL}`);
  startPythonBot();
});
