// app.js (упрощённая версия)
const http = require('http');
const fs = require('fs');
const path = require('path');

const PORT = process.env.PORT || 3000;

const server = http.createServer((req, res) => {
    // Простая логика раздачи статических файлов
    let filePath = path.join(__dirname, 'public', req.url === '/' ? 'index.html' : req.url);
    // ... проверка безопасности пути (защита от path traversal) ...
    fs.readFile(filePath, (err, content) => {
        if (err) {
            res.writeHead(404);
            res.end('Not Found');
        } else {
            res.writeHead(200);
            res.end(content, 'utf-8');
        }
    });
});

server.listen(PORT, '0.0.0.0', () => {
    console.log(`✅ Сервер запущен на порту ${PORT}`);
});