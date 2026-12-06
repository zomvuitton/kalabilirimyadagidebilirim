const createSection = document.getElementById('create-section');
const visualizerSection = document.getElementById('visualizer-section');
const memoryForm = document.getElementById('memory-form');
const memoryList = document.getElementById('memory-list');
const memoryCount = document.getElementById('memory-count');
const intensityInput = document.getElementById('intensity');
const intensityVal = document.getElementById('intensity-val');
const scentChips = document.querySelectorAll('.chip');
const customScentInput = document.getElementById('custom-scent');
const photoInput = document.getElementById('photo');
const newMemoryBtn = document.getElementById('new-memory-btn');
const toggleAudioBtn = document.getElementById('toggle-audio-btn');
const audioIndicator = document.getElementById('audio-indicator');

const canvas = document.getElementById('memory-canvas');
const ctx = canvas.getContext('2d');
const visTitle = document.getElementById('vis-title');
const visStory = document.getElementById('vis-story');
const visLocation = document.getElementById('vis-location');
const visDate = document.getElementById('vis-date');
const visMood = document.getElementById('vis-mood');
const visScents = document.getElementById('vis-scents');

let selectedScents = new Set();
let animationFrameId = null;
let currentBgImage = null;

let audioCtx = null;
let isAudioPlaying = false;
let activeNodes = [];
let chordInterval = null;

intensityInput.addEventListener('input', () => {
  intensityVal.textContent = intensityInput.value;
});

scentChips.forEach(chip => {
  chip.addEventListener('click', () => {
    const scent = chip.dataset.scent;
    if (selectedScents.has(scent)) {
      selectedScents.delete(scent);
      chip.classList.remove('active');
    } else {
      selectedScents.add(scent);
      chip.classList.add('active');
    }
  });
});

function readFileAsDataURL(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

memoryForm.addEventListener('submit', async (e) => {
  e.preventDefault();

  const customScents = customScentInput.value
    .split(',')
    .map(s => s.trim())
    .filter(Boolean);

  const allScents = Array.from(new Set([...selectedScents, ...customScents]));

  let imageData = null;
  if (photoInput.files && photoInput.files[0]) {
    imageData = await readFileAsDataURL(photoInput.files[0]);
  }

  const payload = {
    title: document.getElementById('title').value,
    story: document.getElementById('story').value,
    location: document.getElementById('location').value,
    date: document.getElementById('date').value,
    mood: document.getElementById('mood').value,
    intensity: intensityInput.value,
    sound: document.getElementById('sound').value,
    scents: allScents,
    imageData
  };

  const res = await fetch('/api/memories', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });

  if (res.ok) {
    const createdMemory = await res.json();
    memoryForm.reset();
    selectedScents.clear();
    scentChips.forEach(c => c.classList.remove('active'));
    intensityVal.textContent = '4';

    await loadMemories();
    openVisualizer(createdMemory);
  }
});

newMemoryBtn.addEventListener('click', () => {
  stopAudio();
  if (animationFrameId) cancelAnimationFrame(animationFrameId);
  visualizerSection.classList.add('hidden');
  createSection.classList.remove('hidden');
  window.scrollTo({ top: 0, behavior: 'smooth' });
});

toggleAudioBtn.addEventListener('click', () => {
  if (isAudioPlaying) {
    stopAudio();
  } else if (window.currentMemory) {
    startAudio(window.currentMemory);
  }
});

async function loadMemories() {
  const res = await fetch('/api/memories');
  const memories = await res.json();
  memoryCount.textContent = `${memories.length} Anı`;
  memoryList.innerHTML = '';

  memories.forEach(mem => {
    const card = document.createElement('div');
    card.className = 'memory-card';
    card.innerHTML = `
      <h3>${escapeHtml(mem.title)}</h3>
      <p>${escapeHtml(mem.story)}</p>
      <div class="memory-card-footer">
        <span>📍 ${escapeHtml(mem.location)}</span>
        <span>${escapeHtml(mem.mood)}</span>
      </div>
    `;
    card.addEventListener('click', () => openVisualizer(mem));
    memoryList.appendChild(card);
  });
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function openVisualizer(memory) {
  window.currentMemory = memory;
  createSection.classList.add('hidden');
  visualizerSection.classList.remove('hidden');

  visTitle.textContent = memory.title;
  visStory.textContent = memory.story;
  visLocation.textContent = `📍 ${memory.location}`;
  visDate.textContent = `📅 ${memory.date}`; visMood.textContent = `${memory.mood} (${memory.intensity}/5)`;  visScents.innerHTML = ''; if (memory.scents && memory.scents.length > 0) { memory.scents.forEach(scent => { const span = document.createElement('span'); span.className = 'scent-badge'; span.textContent = `🌿 ${scent}`;
      visScents.appendChild(span);
    });
  } else {
    visScents.innerHTML = '<span class="scent-badge">🌿 Doğal Atmosfer</span>';
  }

  currentBgImage = null;
  if (memory.imageData) {
    const img = new Image();
    img.onload = () => { currentBgImage = img; };
    img.src = memory.imageData;
  }

  startCanvasAnimation(memory);
  startAudio(memory);
  visualizerSection.scrollIntoView({ behavior: 'smooth' });
}

function startCanvasAnimation(memory) {
  if (animationFrameId) cancelAnimationFrame(animationFrameId);

  const rect = canvas.parentElement.getBoundingClientRect();
  canvas.width = rect.width || 900;
  canvas.height = rect.height || 500;

  const theme = memory.visualTheme || {
    palette: ['#1f1c2c', '#928dab', '#f6d365'],
    particleType: 'stars',
    tempo: 'slow'
  };

  const count = 40 + (memory.intensity || 3) * 20;
  const particles = Array.from({ length: count }, () => createParticle(theme.particleType));
  let time = 0;

  function createParticle(type) {
    return {
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      vx: type === 'rain' ? -1.5 : (Math.random() - 0.5) * 0.8,
      vy: type === 'rain' ? 6 + Math.random() * 5 : type === 'steam' ? -(0.5 + Math.random()) : (Math.random() - 0.5) * 0.6,
      size: type === 'rain' ? 12 + Math.random() * 10 : 2 + Math.random() * 4,
      alpha: 0.2 + Math.random() * 0.7,
      phase: Math.random() * Math.PI * 2
    };
  }

  function render() {
    time += theme.tempo === 'fast' ? 0.03 : 0.015;

    const grad = ctx.createLinearGradient(0, 0, canvas.width, canvas.height);
    grad.addColorStop(0, theme.palette[0]);
    grad.addColorStop(0.5, theme.palette[1]);
    grad.addColorStop(1, theme.palette[2]);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    if (currentBgImage) {
      ctx.save();
      const scale = 1.05 + Math.sin(time * 0.5) * 0.04;
      const w = canvas.width * scale;
      const h = canvas.height * scale;
      const x = (canvas.width - w) / 2;
      const y = (canvas.height - h) / 2;
      ctx.globalAlpha = 0.55;
      ctx.drawImage(currentBgImage, x, y, w, h);
      ctx.restore();
    }

    const orbX = canvas.width * 0.5 + Math.sin(time * 0.7) * 80;
    const orbY = canvas.height * 0.45 + Math.cos(time * 0.5) * 40;
    const orbGrad = ctx.createRadialGradient(orbX, orbY, 10, orbX, orbY, 260);
    orbGrad.addColorStop(0, 'rgba(255, 255, 255, 0.16)');
    orbGrad.addColorStop(1, 'rgba(255, 255, 255, 0)');
    ctx.fillStyle = orbGrad;
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    particles.forEach(p => {
      p.x += p.vx;
      p.y += p.vy;

      if (p.y > canvas.height + 20) p.y = -20;
      if (p.y < -20) p.y = canvas.height + 20;
      if (p.x > canvas.width + 20) p.x = -20;
      if (p.x < -20) p.x = canvas.width + 20;

      ctx.save();
      if (theme.particleType === 'rain') {
        ctx.strokeStyle = `rgba(200, 225, 255, ${p.alpha * 0.7})`; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(p.x - 3, p.y + p.size); ctx.stroke(); } else if (theme.particleType === 'waves') { const waveY = p.y + Math.sin(time * 2 + p.phase) * 8; ctx.fillStyle = `rgba(180, 245, 255, ${p.alpha * 0.6})`;
        ctx.beginPath();
        ctx.arc(p.x, waveY, p.size * 0.9, 0, Math.PI * 2);
        ctx.fill();
      } else if (theme.particleType === 'steam') {
        ctx.fillStyle = `rgba(255, 235, 205, ${p.alpha * 0.35})`; ctx.beginPath(); ctx.arc(p.x + Math.sin(time + p.phase) * 10, p.y, p.size * 2.5, 0, Math.PI * 2); ctx.fill(); } else { const pulse = 0.4 + 0.6 * Math.abs(Math.sin(time * 1.5 + p.phase)); ctx.fillStyle = `rgba(255, 240, 180, ${p.alpha * pulse})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    });

    animationFrameId = requestAnimationFrame(render);
  }

  render();
}

function startAudio(memory) {
  stopAudio();

  const AudioContext = window.AudioContext || window.webkitAudioContext;
  if (!AudioContext) return;

  audioCtx = new AudioContext();
  isAudioPlaying = true;
  toggleAudioBtn.textContent = '🔇 Sesi Durdur';
  audioIndicator.classList.remove('paused');

  const bufferSize = 2 * audioCtx.sampleRate;
  const noiseBuffer = audioCtx.createBuffer(1, bufferSize, audioCtx.sampleRate);
  const output = noiseBuffer.getChannelData(0);
  let lastOut = 0;
  for (let i = 0; i < bufferSize; i++) {
    const white = Math.random() * 2 - 1;
    output[i] = (lastOut + 0.02 * white) / 1.02;
    lastOut = output[i];
    output[i] *= 3.0;
  }

  const noise = audioCtx.createBufferSource();
  noise.buffer = noiseBuffer;
  noise.loop = true;

  const filter = audioCtx.createBiquadFilter();
  filter.type = 'lowpass';
  filter.frequency.value = memory.sound === 'yagmur' ? 1200 : memory.sound === 'dalga' ? 450 : 700;

  const noiseGain = audioCtx.createGain();
  noiseGain.gain.value = memory.sound === 'gece' ? 0.04 : 0.14;

  noise.connect(filter);
  filter.connect(noiseGain);
  noiseGain.connect(audioCtx.destination);
  noise.start();
  activeNodes.push(noise);

  const scales = {
    nostaljik: [261.63, 329.63, 392.0, 493.88],
    huzurlu: [220.0, 261.63, 329.63, 392.0],
    heyecanli: [293.66, 369.99, 440.0, 587.33],
    melankolik: [196.0, 233.08, 293.66, 349.23],
    neseli: [261.63, 329.63, 392.0, 523.25]
  };

  const notes = scales[memory.mood] || scales.nostaljik;
  let step = 0;

  const playNote = () => {
    if (!audioCtx || !isAudioPlaying) return;
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = 'sine';
    osc.frequency.value = notes[step % notes.length];
    step++;

    const now = audioCtx.currentTime;
    gain.gain.setValueAtTime(0, now);
    gain.gain.linearRampToValueAtTime(0.06, now + 0.8);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 3.5);

    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start(now);
    osc.stop(now + 3.6);
  };

  playNote();
  chordInterval = setInterval(playNote, 2400);
}

function stopAudio() {
  isAudioPlaying = false;
  toggleAudioBtn.textContent = '🔊 Sesi Başlat';
  audioIndicator.classList.add('paused');

  if (chordInterval) {
    clearInterval(chordInterval);
    chordInterval = null;
  }

  activeNodes.forEach(node => {
    try { node.stop(); } catch {}
  });
  activeNodes = [];

  if (audioCtx) {
    audioCtx.close().catch(() => {});
    audioCtx = null;
  }
}

loadMemories();