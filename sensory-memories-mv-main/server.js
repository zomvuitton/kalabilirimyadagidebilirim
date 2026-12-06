const http = require('http');
const fs = require('fs');
const path = require('path');

const PORT = process.env.PORT || 3000;
const PUBLIC_DIR = path.join(__dirname, 'public');
const DATA_DIR = path.join(__dirname, 'data');
const DATA_FILE = path.join(DATA_DIR, 'memories.json');

if (!fs.existsSync(DATA_DIR)) {
  fs.mkdirSync(DATA_DIR, { recursive: true });
}

if (!fs.existsSync(DATA_FILE)) {
  const initialMemories = [
    {
      id: 'demo-1',
      title: "Bozcaada'da Gün Batımı",
      story: "Akşamüstü rüzgarı hafifçe eserken sahilde oturduk. Tuzlu deniz kokusu ve uzaktan gelen dalga sesleri arasında zaman durmuş gibiydi.",
      location: 'Bozcaada, Çanakkale',
      date: '2024-08-18',
      mood: 'huzurlu',
      intensity: 4,
      scents: ['Deniz Tuzu', 'Güneş Kremi'],
      sound: 'dalga',
      imageData: null,
      visualTheme: {
        palette: ['#0f2027', '#203a43', '#f7971e'],
        particleType: 'waves',
        tempo: 'slow'
      },
      createdAt: new Date().toISOString()
    }
  ];
  fs.writeFileSync(DATA_FILE, JSON.stringify(initialMemories, null, 2), 'utf8');
}

function generateVisualTheme({ story = '', mood = 'nostaljik', scents = [], sound = 'yagmur' }) {
  const moodPalettes = {
    nostaljik: ['#1f1c2c', '#928dab', '#f6d365'],
    huzurlu: ['#0f2027', '#2c5364', '#74ebd5'],
    heyecanli: ['#2b1055', '#7597de', '#ff6a88'],
    melankolik: ['#141e30', '#243b55', '#89a7c2'],
    neseli: ['#1d2b64', '#f8cdda', '#ffd200']
  };

  let particleType = 'fireflies';
  const text = (story + ' ' + scents.join(' ')).toLowerCase();

  if (sound === 'yagmur' || text.includes('yağmur') || text.includes('toprak')) {
    particleType = 'rain';
  } else if (sound === 'dalga' || text.includes('deniz') || text.includes('sahil')) {
    particleType = 'waves';
  } else if (sound === 'kafe' || text.includes('kahve') || text.includes('çay')) {
    particleType = 'steam';
  } else if (sound === 'orman' || text.includes('çam') || text.includes('orman')) {
    particleType = 'fireflies';
  } else {
    particleType = 'stars';
  }

  const tempo = mood === 'heyecanli' || mood === 'neseli' ? 'fast' : 'slow';

  return {
    palette: moodPalettes[mood] || moodPalettes.nostaljik,
    particleType,
    tempo
  };
}

function readMemories() {
  try {
    const raw = fs.readFileSync(DATA_FILE, 'utf8');
    return JSON.parse(raw);
  } catch {
    return [];
  }
}

function writeMemories(memories) {
  fs.writeFileSync(DATA_FILE, JSON.stringify(memories, null, 2), 'utf8');
}

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml'
};

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/api/memories') {
    const memories = readMemories();
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(memories));
    return;
  }

  if (req.method === 'POST' && req.url === '/api/memories') {
    let body = '';
    req.on('data', chunk => {
      body += chunk.toString();
      if (body.length > 10 * 1024 * 1024) {
        res.writeHead(413, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Dosya boyutu çok büyük.' }));
        req.destroy();
      }
    });

    req.on('end', () => {
      try {
        const data = JSON.parse(body);
        if (!data.title || !data.story) {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ error: 'Başlık ve anı metni zorunludur.' }));
          return;
        }

        const newMemory = {
          id: 'mem-' + Date.now(),
          title: data.title.trim(),
          story: data.story.trim(),
          location: (data.location || 'Bilinmeyen Mekân').trim(),
          date: data.date || new Date().toISOString().split('T')[0],
          mood: data.mood || 'nostaljik',
          intensity: Number(data.intensity) || 3,
          scents: Array.isArray(data.scents) ? data.scents : [],
          sound: data.sound || 'yagmur',
          imageData: data.imageData || null,
          visualTheme: generateVisualTheme(data),
          createdAt: new Date().toISOString()
        };

        const memories = readMemories();
        memories.unshift(newMemory);
        writeMemories(memories);

        res.writeHead(201, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify(newMemory));
      } catch {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Geçersiz JSON verisi.' }));
      }
    });
    return;
  }

  if (req.method === 'DELETE' && req.url.startsWith('/api/memories/')) {
    const id = req.url.replace('/api/memories/', '');
    const memories = readMemories().filter(m => m.id !== id);
    writeMemories(memories);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ deleted: true }));
    return;
  }

  let filePath = req.url === '/' ? '/index.html' : req.url;
  filePath = path.join(PUBLIC_DIR, filePath.split('?')[0]);

  if (!filePath.startsWith(PUBLIC_DIR)) {
    res.writeHead(403);
    res.end('Erişim reddedildi');
    return;
  }

  fs.readFile(filePath, (err, content) => {
    if (err) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Sayfa bulunamadı');
      return;
    }
    const ext = path.extname(filePath);
    res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
    res.end(content);
  });
});

server.listen(PORT, () => {
  console.log(`Sensory Memories MVP çalışıyor: http://localhost:${PORT}`);
});