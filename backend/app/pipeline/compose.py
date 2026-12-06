"""Kurgu: Ken Burns sahne klipleri + altyazı + seslendirme + müzik → 9:16 MP4 (FFmpeg)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from .util import load_font, media_duration, run_ffmpeg

W, H, FPS = 1080, 1920, 30
ZOOM = 0.15
MIN_SCENE_S = 3.0
TAIL_PAD_S = 0.6
MUSIC_VOLUME = 0.18

# Ortam sesi katmanı (Sensory Memories'teki WebAudio gürültü katmanının FFmpeg karşılığı). Kredi harcamaz.
AMBIENT = {
    "dalga": "anoisesrc=color=brown:amplitude=0.6,lowpass=f=450,tremolo=f=0.12:d=0.7,volume=0.35",
    "yagmur": "anoisesrc=color=white:amplitude=0.25,lowpass=f=1200,highpass=f=300,volume=0.50",
    "kafe": "anoisesrc=color=pink:amplitude=0.35,bandpass=f=700:width_type=o:w=2,volume=0.45",
    "orman": "anoisesrc=color=pink:amplitude=0.35,lowpass=f=900,tremolo=f=0.2:d=0.5,volume=0.25",
    "gece": "anoisesrc=color=brown:amplitude=0.2,lowpass=f=300,volume=0.10",
}


@dataclass
class SceneAssets:
    image: Path
    narration: Path
    camera: str
    caption: str | None = None
    clip: Path | None = None  # varsa AI klip, yoksa görselden Ken Burns


def caption_png(text: str, dest: Path) -> Path:
    """Alt kısma yarı saydam kutulu altyazı çizilmiş, şeffaf 1080x1920 PNG."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = load_font(54)
    max_w = W - 160
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > max_w and line:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    lines = lines[:4]
    line_h = 70
    box_h = line_h * len(lines) + 48
    y0 = H - 260 - box_h
    draw.rounded_rectangle([56, y0, W - 56, y0 + box_h], radius=28, fill=(0, 0, 0, 150))
    for i, ln in enumerate(lines):
        tw = draw.textlength(ln, font=font)
        draw.text(((W - tw) / 2, y0 + 24 + i * line_h), ln, font=font, fill=(255, 255, 255, 255))
    img.save(dest)
    return dest


def _zoompan(camera: str, frames: int) -> str:
    center_x, center_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if camera == "zoom_out":
        z, x, y = f"{1 + ZOOM}-{ZOOM}*on/{frames}", center_x, center_y
    elif camera == "pan_left":
        z, x, y = f"{1 + ZOOM}", f"(iw-iw/zoom)*(1-on/{frames})", center_y
    elif camera == "pan_right":
        z, x, y = f"{1 + ZOOM}", f"(iw-iw/zoom)*on/{frames}", center_y
    else:  # zoom_in
        z, x, y = f"1+{ZOOM}*on/{frames}", center_x, center_y
    return f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS}"


def scene_clip(image: Path, frames: int, camera: str, caption: Path | None, dest: Path) -> Path:
    # Önce 2x büyütüp kırpıyoruz: zoompan küçük görselde titrer.
    base = (f"[0:v]scale={2 * W}:{2 * H}:force_original_aspect_ratio=increase,"
            f"crop={2 * W}:{2 * H},setsar=1,{_zoompan(camera, frames)}")
    args = ["-i", str(image)]
    if caption:
        args += ["-i", str(caption)]
        graph = f"{base}[v];[v][1:v]overlay=0:0,format=yuv420p[out]"
    else:
        graph = f"{base},format=yuv420p[out]"
    run_ffmpeg([*args, "-filter_complex", graph, "-map", "[out]", "-frames:v", str(frames),
                "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(dest)])
    return dest


def ai_clip(clip: Path, frames: int, caption: Path | None, dest: Path) -> Path:
    """AI klibi 9:16'ya oturtur; anlatım klipten uzunsa son kare dondurulur. Klibin kendi sesi atılır."""
    base = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
            f"fps={FPS},tpad=stop_mode=clone:stop_duration=30")
    args = ["-i", str(clip)]
    if caption:
        args += ["-i", str(caption)]
        graph = f"{base}[v];[v][1:v]overlay=0:0,format=yuv420p[out]"
    else:
        graph = f"{base},format=yuv420p[out]"
    run_ffmpeg([*args, "-filter_complex", graph, "-map", "[out]", "-frames:v", str(frames),
                "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(dest)])
    return dest


def scene_frames(narration: Path, clip: Path | None = None) -> int:
    seconds = max(MIN_SCENE_S, media_duration(narration) + TAIL_PAD_S)
    if clip is not None:
        seconds = max(seconds, media_duration(clip))  # klibin tamamı oynasın
    return round(seconds * FPS)


def compose_video(scenes: list[SceneAssets], music: Path | None, work_dir: Path, dest: Path,
                  ambient: str | None = None) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    frames = [scene_frames(s.narration, s.clip) for s in scenes]
    durations = [f / FPS for f in frames]
    total = sum(durations)

    clips = []
    for i, (scene, n) in enumerate(zip(scenes, frames)):
        cap = caption_png(scene.caption, work_dir / f"caption_{i:02d}.png") if scene.caption else None
        dest = work_dir / f"scene_{i:02d}.mp4"
        if scene.clip is not None:
            clips.append(ai_clip(scene.clip, n, cap, dest))
        else:
            clips.append(scene_clip(scene.image, n, scene.camera, cap, dest))

    concat_list = work_dir / "clips.txt"
    concat_list.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    video_only = work_dir / "video_only.mp4"
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(video_only)])

    inputs = ["-i", str(video_only)]
    parts = []
    for i, (scene, d) in enumerate(zip(scenes, durations)):
        inputs += ["-i", str(scene.narration)]
        parts.append(f"[{i + 1}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                     f"apad=whole_dur={d:.3f},atrim=end={d:.3f}[a{i}]")
    labels = "".join(f"[a{i}]" for i in range(len(scenes)))
    parts.append(f"{labels}concat=n={len(scenes)}:v=0:a=1[narr]")
    out_label = "[narr]"
    if music:
        m = len(scenes) + 1
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        fade_start = max(0.0, total - 2)
        parts.append(f"[{m}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                     f"atrim=end={total:.3f},volume={MUSIC_VOLUME},afade=t=out:st={fade_start:.3f}:d=2[mus]")
        parts.append("[narr][mus]amix=inputs=2:duration=first:normalize=0[aout]")
        out_label = "[aout]"
    if ambient in AMBIENT:
        a = len(scenes) + 1 + (1 if music else 0)
        inputs += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", f"{AMBIENT[ambient]},aformat=channel_layouts=stereo"]
        fade_start = max(0.0, total - 2)
        parts.append(f"[{a}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                     f"afade=t=in:d=1.5,afade=t=out:st={fade_start:.3f}:d=2[amb]")
        parts.append(f"{out_label}[amb]amix=inputs=2:duration=first:normalize=0[afinal]")
        out_label = "[afinal]"

    dest.parent.mkdir(parents=True, exist_ok=True)
    # Önce geçici dosyaya yaz, sonra tek adımda değiştir: oynatılan eski video yarıda bozulmasın.
    tmp = dest.with_name(f".{dest.stem}.tmp{dest.suffix}")
    run_ffmpeg([*inputs, "-filter_complex", ";".join(parts), "-map", "0:v", "-map", out_label,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}",
                "-movflags", "+faststart", str(tmp)])
    tmp.replace(dest)
    return dest
