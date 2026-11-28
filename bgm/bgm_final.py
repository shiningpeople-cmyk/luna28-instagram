"""LUNA28 リール用BGM 採用版（2026-11-28）
A: 波とピアノ（通常リール用） / F: 波と木の音＝やわらかく叩いた木の板の低音（満月・新月リール用） / C: 自然音だけ（不採用・参考）
すべて自前の合成。外部の音源・楽曲・AI音楽生成は使っていない。
試聴版からの仕上げ: ザーッという高域の成分を除く／音のない所の底鳴りを下げる／残響をなめらかに／
リミッターを使わず一定の音量にそろえる／ピアノの高い音をまるく。
使い方: python3 bgm_final.py A|F 入力.mp4 出力.mp4
"""
import sys, wave, subprocess, os
import numpy as np
from scipy.signal import butter, sosfilt, sosfiltfilt, fftconvolve

SR = 44100
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
TARGET = {"A": -14.0, "C": -16.0, "F": -14.0}      # LUFS。自然音だけの C は同じ数値だと大きく聞こえるので 2 下げる
WAVE_GAP_F = -12.0                     # F の波は木の音の 12dB 下（試聴F の釣り合い）
PEAK_MAX = -1.5                        # dBFS

def hz(name):
    n, o = name[:-1], int(name[-1])
    semi = NOTE[n[0]] + (1 if "#" in n else 0) - (1 if "b" in n else 0)
    return 440.0 * 2 ** ((semi - 9) / 12 + (o - 4))

def lp(x, fc, order=4): return sosfiltfilt(butter(order, fc, "low", fs=SR, output="sos"), x, axis=0)
def hp(x, fc, order=2): return sosfiltfilt(butter(order, fc, "high", fs=SR, output="sos"), x, axis=0)
def bp(x, lo, hi, order=3): return sosfiltfilt(butter(order, [lo, hi], "band", fs=SR, output="sos"), x, axis=0)

def waves(dur, rng, period=7.6, foam=0.10, trains=((0.0, 1.0),)):
    """寄せては返す波。高域のザーッを抑え、波の合間は静かにする。
    trains=(位相のずれ, 大きさ) を重ねると、波と波の間が途切れない。"""
    n = int(dur * SR); t = np.arange(n) / SR; st = np.zeros((n, 2))
    common = [rng.normal(0, 1, n), rng.normal(0, 1, n)]            # 左右共通の成分（スマホの片側スピーカーでも痩せない）
    for ch in range(2):
        nz = 0.75 * common[0] + 0.66 * rng.normal(0, 1, n)
        nz2 = 0.75 * common[1] + 0.66 * rng.normal(0, 1, n)
        low = lp(nz, 380) * 2.6                          # うねり
        mid = bp(nz, 420, 1900) * 0.95                   # 波が崩れる音
        hi = bp(nz2, 1900, 3800) * foam                  # 砂をなでる泡（ごく少し）
        for off, lvl in trains:
            x = ((t + 2.6 + ch * 0.12) / period + off) % 1.0
            tail = np.clip((1 - x) / 0.3, 0, 1) ** 1.5
            swell = np.where(x < 0.42, (x / 0.42) ** 2.2, np.exp(-(x - 0.42) * 4.2) * tail)
            slow = 0.5 + 0.5 * np.sin(2 * np.pi * t / (period * 2.7) + 1.0 + ch + off * 6)
            wash = np.where(x < 0.42, 0.0, np.exp(-(x - 0.42) * 2.6) * (1 - np.exp(-(x - 0.42) * 30)) * tail)
            st[:, ch] += lvl * (low * (0.10 + 0.55 * swell) + mid * (0.03 + 0.9 * swell) * (0.75 + 0.25 * slow) + hi * wash)
    st = lp(st, 4200)
    return st / (np.max(np.abs(st)) + 1e-9)

def wind(dur, rng):
    n = int(dur * SR); t = np.arange(n) / SR; st = np.zeros((n, 2))
    for ch in range(2):
        env = 0.5 + 0.5 * np.sin(2 * np.pi * t / 11.0 + ch * 0.8 + 2.0) * np.sin(2 * np.pi * t / 4.3 + ch)
        st[:, ch] = bp(rng.normal(0, 1, n), 160, 650) * np.clip(env, 0.05, 1)
    return st / (np.max(np.abs(st)) + 1e-9)

def reverb(st, rng, secs=2.6, wet=0.26):
    """なめらかなホールの響き。高域を落とした残響だけを足す。"""
    n = int(secs * SR); t = np.arange(n) / SR; out = np.zeros_like(st)
    for ch in range(2):
        ir = rng.normal(0, 1, n) * np.exp(-t * 3.0)
        ir[: int(0.015 * SR)] = 0
        ir = lp(hp(ir, 220), 3000)
        ir *= np.clip((secs - t) / 0.4, 0, 1)
        ir /= np.sqrt(np.sum(ir ** 2)) + 1e-9
        out[:, ch] = fftconvolve(st[:, ch], ir)[: len(st)]
    return st + out * wet

def piano(freq, dur, vel=1.0):
    """やわらかいピアノ。高い音ほど倍音を減らし、立ち上がりを丸くする。"""
    n = int(dur * SR); t = np.arange(n) / SR; x = np.zeros(n)
    high = np.clip((freq - 500) / 500, 0, 1)             # 500Hz から上を少しずつ丸める
    for k in range(1, 11):
        fk = freq * k * np.sqrt(1 + 0.00035 * k * k)
        if fk > 5200: break
        amp = (1.0 / k ** (1.7 + 0.7 * high)) * (0.35 + 0.65 * vel if k > 2 else 1.0)
        x += amp * np.exp(-t * (0.9 + 0.55 * k + freq / 900.0)) * np.sin(2 * np.pi * fk * t + 0.3 * k)
    x *= 1 - np.exp(-t / (0.012 + 0.010 * high))
    x = lp(x, 2400 + 1200 * vel - 700 * high, 2)
    x *= np.clip((dur - t) / 0.3, 0, 1) ** 2
    return x * vel * (1 - 0.22 * high)

def place(mix, x, t0, pan=0.5):
    i0 = int(t0 * SR)
    if i0 >= len(mix): return
    x = x[: len(mix) - i0]
    mix[i0:i0 + len(x), 0] += x * np.cos(pan * np.pi / 2); mix[i0:i0 + len(x), 1] += x * np.sin(pan * np.pi / 2)

PROG = [("E2", ["E3", "B3", "E4", "G#4", "B4"], ["G#4", "B4"]), ("C#2", ["C#3", "G#3", "C#4", "E4", "G#4"], ["E5", "C#5"]),
        ("A2", ["A2", "E3", "A3", "C#4", "E4"], ["C#5", "B4"]), ("B2", ["B2", "F#3", "B3", "E4", "F#4"], ["F#4", "E4"])]

def piano_part(dur, rng):
    """試聴A と同じ譜面（E→C#m→A→B、分散和音と短い旋律）。"""
    mix = np.zeros((int((dur + 5) * SR), 2)); beat = 1.05; t0 = 0.06; b = 0
    up = lambda nm: hz(nm) * 2 if nm[-1] == "4" else hz(nm)
    while t0 < dur - 1.0:
        bass, arp, mel = PROG[b % 4]; hum = lambda: rng.uniform(-0.018, 0.018)
        place(mix, piano(hz(bass) * 2, 5.0, 0.55), t0 + hum(), 0.45)
        for i, k in enumerate([0, 1, 2, 3, 2, 4, 3, 1]):
            v = 0.42 + 0.12 * rng.random() + (0.08 if i in (0, 4) else 0)
            place(mix, piano(hz(arp[k]), 4.0, v), t0 + i * beat / 2 + hum(), 0.4 + 0.05 * k)
        place(mix, piano(up(mel[0]), 4.5, 0.62), t0 + beat * 1.0 + hum(), 0.62)
        place(mix, piano(up(mel[1]), 4.5, 0.5), t0 + beat * 2.5 + hum(), 0.66)
        t0 += beat * 4; b += 1
    mix = mix[: int(dur * SR)]
    return mix / (np.max(np.abs(mix)) + 1e-9)

def chimes(dur, rng):
    """遠くで鳴る小さな鈴。2本をわずかにずらして重ね、電子音っぽさを消す。"""
    mix = np.zeros((int(dur * SR), 2))
    for frac, nm, v in [(0.13, "B5", 0.5), (0.38, "E6", 0.30), (0.55, "G#5", 0.45), (0.78, "B5", 0.4)]:
        n = int(4.0 * SR); t = np.arange(n) / SR; f = hz(nm)
        x = np.exp(-t * 1.5) * (np.sin(2 * np.pi * f * t) + 0.8 * np.sin(2 * np.pi * f * 1.0035 * t + 1.0))
        x += 0.10 * np.exp(-t * 4.5) * np.sin(2 * np.pi * f * 2.0 * t)
        x *= 1 - np.exp(-t / 0.020)
        place(mix, x * v, frac * dur, rng.uniform(0.35, 0.65))
    return mix

def wood(freq, dur, vel=1.0):
    """やわらかいマレットで叩いた木の板（試聴F と同じ音）。"""
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.exp(-t * 3.2) * np.sin(2 * np.pi * freq * t)
    x += 0.22 * np.exp(-t * 11) * np.sin(2 * np.pi * freq * 3.93 * t)
    x += 0.05 * np.exp(-t * 26) * np.sin(2 * np.pi * freq * 9.2 * t)
    x += 0.125 * np.exp(-t * 0.9) * np.sin(2 * np.pi * freq * t + 0.5)      # 共鳴管の余韻
    x *= 1 - np.exp(-t / 0.006)
    return lp(x, 2000, 1) * np.clip((dur - t) / 0.2, 0, 1) ** 2 * vel

LOW = [("E2", ["E3", "B3", "E4", "G#4"]), ("C#2", ["C#3", "G#3", "C#4", "E4"]), ("A1", ["A2", "E3", "A3", "C#4"]), ("B1", ["B2", "F#3", "B3", "D#4"])]

def wood_part(dur, rng):
    """試聴F と同じ譜面（低い音域だけ、最高音は G#4）。"""
    mix = np.zeros((int((dur + 5) * SR), 2)); beat = 1.1; t0 = 0.06; b = 0
    while t0 < dur - 1.0:
        bass, ch = LOW[b % 4]; hum = lambda: rng.uniform(-0.02, 0.02)
        place(mix, wood(hz(bass) * 2, 3.0, 0.85), t0 + hum(), 0.45)
        for k, off in [(1, 0.5), (2, 1.0), (3, 1.5), (1, 2.0), (2, 2.75), (3, 3.25)]:
            place(mix, wood(hz(ch[k]), 2.6, 0.5 + 0.15 * rng.random()), t0 + off * beat + hum(), 0.38 + 0.08 * k)
        t0 += beat * 4; b += 1
    mix = mix[: int(dur * SR)]
    return mix / (np.max(np.abs(mix)) + 1e-9)

def rms(x): return np.sqrt(np.mean(x ** 2)) + 1e-12

def build(kind, dur, seed=28):
    rng = np.random.default_rng(seed)
    if kind == "A":
        m = reverb(piano_part(dur, rng), rng)
        w = waves(dur, rng)
        out = m + w * (rms(m) / rms(w)) * 10 ** (-13.0 / 20)        # 波はピアノの 13dB 下
    elif kind == "F":
        m = reverb(wood_part(dur, rng), rng, wet=0.30)
        w = lp(waves(dur, rng, period=8.2, foam=0.0), 2400)           # 低くまるい波
        out = lp(m + w * (rms(m) / rms(w)) * 10 ** (WAVE_GAP_F / 20), 3800, 1)
    else:
        w = waves(dur, rng, period=8.4, foam=0.16, trains=((0.0, 1.0), (0.47, 0.55)))
        wd = wind(dur, rng); ch = reverb(chimes(dur, rng), rng, wet=0.45)
        out = w + wd * (rms(w) / rms(wd)) * 10 ** (-22 / 20) + ch * (rms(w) / rms(ch)) * 10 ** (-9 / 20)
    t = np.arange(len(out)) / SR
    out *= (np.clip(t / 0.15, 0, 1) ** 1.5 * np.clip((dur - t) / 1.8, 0, 1) ** 1.6)[:, None]
    return hp(out, 40)

def write_wav(path, data, rng):
    d = (rng.random(data.shape) - rng.random(data.shape)) / 32768.0     # 16bit化のディザ
    pcm = np.round(np.clip(data + d, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as f:
        f.setnchannels(2); f.setsampwidth(2); f.setframerate(SR); f.writeframes(pcm.tobytes())

def measure(path):
    err = subprocess.run(["ffmpeg", "-i", path, "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    L = err.splitlines()
    return float([l for l in L if " I:" in l][-1].split()[1]), float([l for l in L if "Peak:" in l][-1].split()[1])

def make(kind, src, out):
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src]).decode().strip())
    x = build(kind, dur); x = x / np.max(np.abs(x)) * 0.5
    wav = out.rsplit(".", 1)[0] + ".wav"; rng = np.random.default_rng(1)
    write_wav(wav, x, rng); I, P = measure(wav)
    g = min(TARGET[kind] - I, PEAK_MAX - P)                           # 音量は単純なゲインだけで合わせる
    write_wav(wav, x * 10 ** (g / 20), rng)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-i", wav, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                    "-ar", "44100", "-map_metadata", "-1", "-movflags", "+faststart", out], check=True)
    return dur, measure(out), wav

if __name__ == "__main__":
    print(make(sys.argv[1], sys.argv[2], sys.argv[3]))
