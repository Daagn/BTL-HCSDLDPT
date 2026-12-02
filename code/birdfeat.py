"""
birdfeat.py - Trích xuất vector 66 chiều + vector so sánh 62 chiều (BTLD23 - Nhóm 16, Phần II).
Được viết lại từ MÔ TẢ trong báo cáo (mục 2.2-2.6), chỉ dùng NumPy/SciPy.
Phiên bản 1.1: bỏ dòng thừa trong frame_features, thêm ROLLOFF_BASIS, ghi chú LOG_DIMS.
Các điểm báo cáo KHÔNG nêu rõ được đánh dấu  # ASSUMPTION  để đối chiếu với code gốc.
"""
import hashlib, math, os, subprocess, shutil
import numpy as np
from scipy import signal
from scipy.fft import dct
from scipy.io import wavfile

# ---------------- Cấu hình (Bảng 2.2) ----------------
SR = 48000
N_FFT = 2048
HOP = 512
FMAX = 10000.0
N_MELS = 128
N_MFCC = 20
EPS = 1e-10
TOP_DB = 80.0
ROLLOFF_PCT = 0.85
ROLLOFF_BASIS = "power"     # "power" (mặc định, như bản gốc) hoặc "magnitude" (như librosa)  # ASSUMPTION: đối chiếu báo cáo
__version__ = "birdfeat-1.1"
CONTRAST_EDGES = [0, 200, 400, 800, 1600, 3200, 6400, 10000]   # 7 dải
CONTRAST_QUANTILE = 0.2
CLIP = 5.0
IQR_MIN = 1e-12
LOG_DIMS = ["RMS_mean", "RMS_std", "ZCR_std", "Centroid_std"]      # mục 2.6.1 (RMS_* có log nhưng bị loại khỏi vector 62)
DROP_FOR_COMPARE = ["RMS_mean", "RMS_std", "MFCC_C0_mean", "MFCC_C0_std"]  # mục 2.6.2

# ---------------- Tên & thứ tự 66 chiều (Bảng 2.3) ----------------
def feature_names():
    names = []
    for f in ["RMS", "ZCR", "Centroid", "Bandwidth", "Rolloff", "Flatness"]:
        names += [f"{f}_mean", f"{f}_std"]
    for b in range(7):                                  # Contrast_B0..B6
        names += [f"Contrast_B{b}_mean", f"Contrast_B{b}_std"]
    for c in range(N_MFCC):                             # MFCC_C0..C19
        names += [f"MFCC_C{c}_mean", f"MFCC_C{c}_std"]
    return names                                        # xen kẽ mean,std  # ASSUMPTION (suy ra từ Bảng 2.3)

NAMES = feature_names()
assert len(NAMES) == 66
COMPARE_NAMES = [n for n in NAMES if n not in DROP_FOR_COMPARE]
assert len(COMPARE_NAMES) == 62
COMPARE_IDX = [NAMES.index(n) for n in COMPARE_NAMES]
# nhóm cho khoảng cách (mục 2.6.2): G1=ZCR(2), G2=phổ(22), G3=MFCC C1-C19(38)
GROUP_OF = {}
for n in COMPARE_NAMES:
    GROUP_OF[n] = 1 if n.startswith("ZCR") else (3 if n.startswith("MFCC") else 2)

# ---------------- Đọc file ----------------
def sniff_format(path):
    with open(path, "rb") as f:
        h = f.read(12)
    if h[:4] == b"RIFF" and h[8:12] == b"WAVE":
        return "wav"
    if h[:3] == b"ID3" or (len(h) > 1 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0):
        return "mp3"
    raise ValueError("Không nhận diện được định dạng (không phải WAV/MP3)")

def _decode_mp3(path):
    """Báo cáo dùng Windows Media Foundation. Ở đây dùng ffmpeg nếu có, nếu không thì soundfile/librosa.
    Có thể lệch số học nhỏ so với bản gốc."""
    if shutil.which("ffmpeg"):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-acodec", "pcm_f32le", "-"],
                             capture_output=True, check=True).stdout
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                                "stream=sample_rate,channels", "-of", "csv=p=0", path],
                               capture_output=True, check=True).stdout.decode().strip().split(",")
        sr, ch = int(probe[0]), int(probe[1])
        x = np.frombuffer(raw, dtype="<f4").reshape(-1, ch).astype(np.float64)
        return x, sr
    try:
        import soundfile as sf
        x, sr = sf.read(path, always_2d=True, dtype="float64")
        return x, sr
    except Exception:
        import librosa
        x, sr = librosa.load(path, sr=None, mono=False)
        return np.atleast_2d(x).T.astype(np.float64), sr

def read_audio(path):
    fmt = sniff_format(path)
    if fmt == "wav":
        sr, x = wavfile.read(path)
        if x.dtype.kind == "i":      x = x.astype(np.float64) / np.iinfo(x.dtype).max   # ASSUMPTION: về [-1,1]
        elif x.dtype.kind == "u":    x = (x.astype(np.float64) - 128) / 128
        else:                        x = x.astype(np.float64)
        x = x.reshape(len(x), -1)
    else:
        x, sr = _decode_mp3(path)
    return x, int(sr), fmt

def preprocess(x, sr):
    """Mono (trung bình kênh) -> 48 kHz (resample_poly, Kaiser 5.0) -> trừ trung bình (bỏ DC)."""
    m = x.mean(axis=1)
    if sr != SR:
        g = math.gcd(SR, sr)
        m = signal.resample_poly(m, SR // g, sr // g, window=("kaiser", 5.0))
    return m - m.mean()

# ---------------- Mel Slaney (tương đương librosa.filters.mel, htk=False, norm='slaney') ----------------
def _hz2mel(f):
    f = np.asarray(f, float); f_sp = 200.0 / 3
    m = f / f_sp; log_t = 1000.0; min_log_mel = log_t / f_sp; step = math.log(6.4) / 27.0
    return np.where(f >= log_t, min_log_mel + np.log(np.maximum(f, 1e-12) / log_t) / step, m)

def _mel2hz(m):
    m = np.asarray(m, float); f_sp = 200.0 / 3
    f = f_sp * m; log_t = 1000.0; min_log_mel = log_t / f_sp; step = math.log(6.4) / 27.0
    return np.where(m >= min_log_mel, log_t * np.exp(step * (m - min_log_mel)), f)

def mel_filterbank():
    fft_f = np.linspace(0, SR / 2, N_FFT // 2 + 1)
    mel_f = _mel2hz(np.linspace(_hz2mel(0.0), _hz2mel(FMAX), N_MELS + 2))
    fdiff = np.diff(mel_f)
    ramps = mel_f[:, None] - fft_f[None, :]
    lower = -ramps[:-2] / fdiff[:-1, None]
    upper = ramps[2:] / fdiff[1:, None]
    w = np.maximum(0, np.minimum(lower, upper))
    w *= (2.0 / (mel_f[2:N_MELS + 2] - mel_f[:N_MELS]))[:, None]
    return w

_FREQ = np.arange(N_FFT // 2 + 1) * SR / N_FFT
K = int(np.sum(_FREQ <= FMAX))                      # = 427 bin (tâm không vượt fmax)
_F = _FREQ[:K]
_WIN = signal.get_window("hann", N_FFT, fftbins=True)   # Hann tuần hoàn
_MEL = mel_filterbank()
_BANDS = []
for i in range(7):
    lo, hi = CONTRAST_EDGES[i], CONTRAST_EDGES[i + 1]
    idx = np.where((_F >= lo) & ((_F < hi) if i < 6 else (_F <= hi)))[0]
    _BANDS.append((idx[0], idx[-1] + 1, int(math.ceil(CONTRAST_QUANTILE * len(idx)))))

# ---------------- Trích xuất ----------------
def frame_features(x, chunk=1024):
    """Trả về dict các mảng theo khung. ASSUMPTION: không padding/center; T = 1 + (N-L)//hop."""
    if len(x) < N_FFT:
        x = np.pad(x, (0, N_FFT - len(x)))
    frames = np.lib.stride_tricks.sliding_window_view(x, N_FFT)[::HOP]
    T = len(frames)
    out = {k: [] for k in ["rms", "zcr", "cen", "bw", "roll", "flat"]}
    out["con"] = []; mel_db_all = []
    for s in range(0, T, chunk):
        fr = frames[s:s + chunk]
        out["rms"].append(np.sqrt((fr ** 2).mean(axis=1)))                     # chưa nhân cửa sổ
        sg = np.where(fr >= 0, 1, -1)                                         # sgn(0)=+1
        out["zcr"].append((sg[:, 1:] != sg[:, :-1]).sum(axis=1) / (N_FFT - 1))
        S = np.fft.rfft(fr * _WIN, axis=1)
        A_full = np.abs(S)                                                    # ASSUMPTION: |rfft| thô, không chuẩn hóa
        A = A_full[:, :K]; P = A ** 2
        sA = A.sum(axis=1); sA_safe = np.maximum(sA, EPS)
        C = (A * _F).sum(axis=1) / sA_safe
        out["cen"].append(C)
        out["bw"].append(np.sqrt((A * (_F[None, :] - C[:, None]) ** 2).sum(axis=1) / sA_safe))
        Rb = P if ROLLOFF_BASIS == "power" else A
        cs = np.cumsum(Rb, axis=1); thr = ROLLOFF_PCT * cs[:, -1]
        out["roll"].append(_F[(cs >= thr[:, None]).argmax(axis=1)])
        Pe = np.maximum(P, EPS)
        out["flat"].append(np.exp(np.log(Pe).mean(axis=1)) / Pe.mean(axis=1))
        con = np.empty((len(fr), 7))
        for b, (a, z, q) in enumerate(_BANDS):
            srt = np.sort(A[:, a:z], axis=1)
            valley = srt[:, :q].mean(axis=1); peak = srt[:, -q:].mean(axis=1)
            con[:, b] = 20 * np.log10(np.maximum(peak, EPS) / np.maximum(valley, EPS))
        out["con"].append(con)
        mel_db_all.append(10 * np.log10(np.maximum((A_full ** 2) @ _MEL.T, EPS)))
    out = {k: np.concatenate(v) for k, v in out.items()}
    mel_db = np.concatenate(mel_db_all)                                       # (T, 128)
    mel_db = np.maximum(mel_db, mel_db.max() - TOP_DB)                       # top_db=80 theo cực đại cả bản ghi
    out["mfcc"] = dct(mel_db, type=2, norm="ortho", axis=1)[:, :N_MFCC]      # (T, 20)
    return out

def extract_vector66(x48):
    f = frame_features(x48)
    cols = [f["rms"], f["zcr"], f["cen"], f["bw"], f["roll"], f["flat"]]
    cols += [f["con"][:, b] for b in range(7)]
    cols += [f["mfcc"][:, c] for c in range(N_MFCC)]
    v = []
    for c in cols:
        v += [float(np.mean(c)), float(np.std(c, ddof=0))]                   # mean, std (ddof=0)
    v = np.array(v)
    if not np.all(np.isfinite(v)):
        raise ValueError("Vector có giá trị không hữu hạn")
    return v

def extract_file(path):
    x, sr, fmt = read_audio(path)
    x48 = preprocess(x, sr)
    meta = dict(format=fmt, src_sr=sr, channels=x.shape[1], duration_s=round(len(x) / sr, 3))
    return extract_vector66(x48), meta

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

# ---------------- Chuẩn hóa Median/IQR + vector 62 chiều ----------------
def _g(V):
    V = np.array(V, float, copy=True)
    for n in LOG_DIMS:
        j = NAMES.index(n)
        V[:, j] = np.log10(np.maximum(V[:, j], EPS))
    return V

def fit_norm(V66_unique):
    """V66_unique: (n_unique, 66) - mỗi NỘI DUNG (sha256) chỉ 1 hàng."""
    G = _g(V66_unique)
    med = np.median(G, axis=0)
    q75, q25 = np.percentile(G, [75, 25], axis=0)        # nội suy tuyến tính  # ASSUMPTION
    return dict(names=NAMES, log10_dims=LOG_DIMS, median=med.tolist(), iqr=(q75 - q25).tolist(),
                n_ref=int(len(G)), clip=CLIP, iqr_min=IQR_MIN)

def to_compare62(V66, params):
    G = _g(np.atleast_2d(V66))
    med = np.array(params["median"]); iqr = np.array(params["iqr"])
    ok = iqr > IQR_MIN
    Z = np.zeros_like(G)
    Z[:, ok] = (G[:, ok] - med[ok]) / iqr[ok]
    Z = np.clip(Z, -CLIP, CLIP)
    return Z[:, COMPARE_IDX]

def distance(c_x, c_y):
    """d = sqrt( 1/3 * sum_g 1/n_g * sum_{j in G_g} (cx_j - cy_j)^2 )"""
    diff2 = (np.asarray(c_x) - np.asarray(c_y)) ** 2
    tot = 0.0
    for g in (1, 2, 3):
        m = np.array([GROUP_OF[n] == g for n in COMPARE_NAMES])
        tot += diff2[m].mean()
    return math.sqrt(tot / 3)
