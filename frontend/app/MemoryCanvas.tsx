"use client";

// Sensory Memories'teki parçacıklı sahne: duygu paleti + ortam parçacıkları (yağmur, dalga, buhar, ateş böceği, yıldız).
// Video üretilirken bekleme sahnesi, video hazır olunca arka plan olarak kullanılır.

import { useEffect, useRef } from "react";

export type VisualTheme = { palette: string[]; particleType: string; tempo: string };

type Props = { theme: VisualTheme; intensity: number; backgroundUrl?: string | null };

type Particle = { x: number; y: number; vx: number; vy: number; size: number; alpha: number; phase: number };

export default function MemoryCanvas({ theme: themeProp, intensity, backgroundUrl }: Props) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  // Durum sorgusu her seferinde yeni nesne getirir; animasyon yalnızca tema gerçekten değişince yeniden başlar.
  const themeKey = JSON.stringify(themeProp);

  useEffect(() => {
    const theme = JSON.parse(themeKey) as VisualTheme;
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const resize = () => {
      const rect = canvas.parentElement?.getBoundingClientRect();
      canvas.width = rect?.width || 900;
      canvas.height = rect?.height || 560;
    };
    resize();
    window.addEventListener("resize", resize);

    let bg: HTMLImageElement | null = null;
    if (backgroundUrl) {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => (bg = img);
      img.src = backgroundUrl;
    }

    const type = theme.particleType;
    const make = (): Particle => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      vx: type === "rain" ? -1.5 : (Math.random() - 0.5) * 0.8,
      vy: type === "rain" ? 6 + Math.random() * 5 : type === "steam" ? -(0.5 + Math.random()) : (Math.random() - 0.5) * 0.6,
      size: type === "rain" ? 12 + Math.random() * 10 : 2 + Math.random() * 4,
      alpha: 0.2 + Math.random() * 0.7,
      phase: Math.random() * Math.PI * 2,
    });
    const particles = Array.from({ length: 40 + intensity * 20 }, make);
    let time = 0;
    let frame = 0;

    const render = () => {
      time += theme.tempo === "fast" ? 0.03 : 0.015;
      const [c0, c1, c2] = theme.palette;
      const grad = ctx.createLinearGradient(0, 0, canvas.width, canvas.height);
      grad.addColorStop(0, c0);
      grad.addColorStop(0.5, c1);
      grad.addColorStop(1, c2);
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      if (bg) {
        ctx.save();
        const scale = 1.05 + Math.sin(time * 0.5) * 0.04;
        const ratio = Math.max(canvas.width / bg.width, canvas.height / bg.height) * scale;
        const w = bg.width * ratio;
        const h = bg.height * ratio;
        ctx.globalAlpha = 0.45;
        ctx.drawImage(bg, (canvas.width - w) / 2, (canvas.height - h) / 2, w, h);
        ctx.restore();
      }

      const orbX = canvas.width * 0.5 + Math.sin(time * 0.7) * 80;
      const orbY = canvas.height * 0.45 + Math.cos(time * 0.5) * 40;
      const orb = ctx.createRadialGradient(orbX, orbY, 10, orbX, orbY, 260);
      orb.addColorStop(0, "rgba(255,255,255,0.16)");
      orb.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = orb;
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        if (p.y > canvas.height + 20) p.y = -20;
        if (p.y < -20) p.y = canvas.height + 20;
        if (p.x > canvas.width + 20) p.x = -20;
        if (p.x < -20) p.x = canvas.width + 20;

        if (type === "rain") {
          ctx.strokeStyle = `rgba(200,225,255,${p.alpha * 0.7})`;
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(p.x - 3, p.y + p.size);
          ctx.stroke();
        } else if (type === "waves") {
          ctx.fillStyle = `rgba(180,245,255,${p.alpha * 0.6})`;
          ctx.beginPath();
          ctx.arc(p.x, p.y + Math.sin(time * 2 + p.phase) * 8, p.size * 0.9, 0, Math.PI * 2);
          ctx.fill();
        } else if (type === "steam") {
          ctx.fillStyle = `rgba(255,235,205,${p.alpha * 0.35})`;
          ctx.beginPath();
          ctx.arc(p.x + Math.sin(time + p.phase) * 10, p.y, p.size * 2.5, 0, Math.PI * 2);
          ctx.fill();
        } else {
          const pulse = 0.4 + 0.6 * Math.abs(Math.sin(time * 1.5 + p.phase));
          ctx.fillStyle = `rgba(255,240,180,${p.alpha * pulse})`;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      frame = requestAnimationFrame(render);
    };
    render();

    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", resize);
    };
  }, [themeKey, intensity, backgroundUrl]);

  return <canvas ref={ref} className="memory-canvas" />;
}
