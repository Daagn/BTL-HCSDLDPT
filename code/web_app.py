"""
web_app.py - Ứng dụng Web hiện đại Tìm kiếm Tiếng chim Tương đồng (Flask + HTML/CSS/JS).

Chạy ứng dụng:
  .\.venv\Scripts\python.exe code\web_app.py
Mở trình duyệt:
  http://127.0.0.1:5000
"""

from __future__ import annotations

import io
import re
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from flask import Flask, Response, jsonify, render_template, request, send_file
from scipy import signal

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent
RESULTS_DIR = PROJECT_ROOT / "results"
UPLOAD_DIR = Path(tempfile.gettempdir()) / "bird_search_web_uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

import birdfeat as bf  # noqa: E402
from db import BirdSoundDB, DBConfig  # noqa: E402
from search_engine import BirdSearchEngine, SUPPORTED_METRICS  # noqa: E402

app = Flask(
    __name__,
    template_folder=str(CODE_DIR / "templates"),
    static_folder=str(CODE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024  # 64 MB

SHORT_METRIC_LABELS = {
    "balanced_euclidean": "Euclid 3 nhóm",
    "euclidean": "Euclid 62D",
    "cosine": "Cosine",
}

SHORT_GROUP_MAP = {
    "G1: ZCR": "ZCR",
    "G2: Đặc trưng phổ": "Phổ",
    "G3: MFCC C1–C19": "MFCC",
    "Loại khỏi search (Năng lượng)": "Loại",
    "Loại khỏi search (Năng lượng phổ)": "Loại",
}

GENUS_TO_VI = {
    "Calidris": "Dẽ",
    "Turdus": "Hoét",
    "Ficedula": "Đớp ruồi",
    "Garrulax": "Khướu",
    "Prinia": "Chiền chiện",
    "Phylloscopus": "Chích",
    "Treron": "Cu xanh",
    "Psilopogon": "Cu rốc",
    "Pycnonotus": "Chào mào / Bông lau",
    "Tringa": "Choắt",
    "Falco": "Cắt",
    "Trochalopteron": "Khướu bạc má",
    "Dendrocopos": "Gõ kiến nhỏ",
    "Arborophila": "Gà so",
    "Picus": "Gõ kiến",
    "Aethopyga": "Hút mật",
    "Larus": "Mòng biển",
    "Ardea": "Diệc / Cò",
}

# Bộ nhớ đệm phiên tạm cho tệp tải lên (phục vụ phát lại và vẽ phổ Spectrogram)
QUERY_CACHE: Dict[str, Dict[str, Any]] = {}
_ENGINE: Optional[BirdSearchEngine] = None
_REC_BY_ID: Dict[int, Dict[str, Any]] = {}


def get_engine() -> BirdSearchEngine:
    global _ENGINE, _REC_BY_ID
    if _ENGINE is None:
        _ENGINE = BirdSearchEngine(db=BirdSoundDB(DBConfig(backend="auto")))
        _REC_BY_ID = {int(r["recording_id"]): r for r in _ENGINE.records}
    return _ENGINE


def clean_vi_display(text: str) -> str:
    if not text:
        return ""
    name = Path(text.replace("\\", "/")).stem
    name = re.sub(r"^\d+_", "", name)
    name = re.sub(r"\s*\([^)]*\)\s*", "", name)
    return name.strip() or Path(text).name


def genus_to_vi(genus: str, fallback_names: list[str]) -> str:
    if genus in GENUS_TO_VI:
        return GENUS_TO_VI[genus]
    if fallback_names:
        first_words = [" ".join(n.split()[:2]) for n in fallback_names if n]
        if first_words:
            return Counter(first_words).most_common(1)[0][0]
    return genus


def render_spectrogram_png(audio_path: str, title: str) -> bytes:
    x, sr, _ = bf.read_audio(audio_path)
    x48 = bf.preprocess(x, sr)
    dur = len(x48) / bf.SR
    step = max(1, len(x48) // 4500)
    t_wave = np.arange(0, len(x48), step) / bf.SR
    y_wave = x48[::step]

    f, t_spec, Sxx = signal.spectrogram(
        x48,
        fs=bf.SR,
        window="hann",
        nperseg=bf.N_FFT,
        noverlap=bf.N_FFT - bf.HOP,
        scaling="spectrum",
        mode="magnitude",
    )
    f_mask = f <= bf.FMAX
    f_sub = f[f_mask] / 1000.0
    S_db = 20.0 * np.log10(np.maximum(Sxx[f_mask, :], 1e-10))
    vmax = float(np.max(S_db))

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.8, 3.8), gridspec_kw={"height_ratios": [1, 1.9]})
    fig.patch.set_facecolor("#FFFFFF")
    ax1.set_facecolor("#F4F9F7")
    ax1.plot(t_wave, y_wave, color="#0B4F3E", linewidth=0.65)
    ax1.fill_between(t_wave, y_wave, 0, color="#10B981", alpha=0.22)
    ax1.set_xlim(0, max(dur, 0.1))
    ax1.set_ylabel("Biên độ", fontsize=8.5, color="#475569")
    ax1.set_xticks([])
    ax1.set_title(title, fontsize=10, fontweight="bold", color="#0F172A", pad=6)
    for sp in ("top", "right"):
        ax1.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax1.spines[sp].set_color("#CBD5E1")
    ax1.grid(alpha=0.2, color="#94A3B8")

    ax2.pcolormesh(t_spec, f_sub, S_db, shading="auto", cmap="magma", vmin=vmax - 75.0, vmax=vmax)
    ax2.set_ylabel("kHz", fontsize=8.5, color="#475569")
    ax2.set_xlabel("Giây", fontsize=8.5, color="#475569")
    ax2.set_ylim(0, bf.FMAX / 1000.0)
    for sp in ("top", "right"):
        ax2.spines[sp].set_visible(False)

    fig.tight_layout(pad=0.6)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, facecolor="#FFFFFF")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    engine = get_engine()
    return render_template("index.html", total_birds=len(engine.records))


@app.route("/api/birds")
def api_birds():
    engine = get_engine()
    name_counts = Counter(r["vietnamese_name"] for r in engine.records if r.get("local_file_path"))
    genus_names = {}
    for r in engine.records:
        genus_names.setdefault(r["genus"], []).append(r["vietnamese_name"])

    birds = []
    for r in engine.records:
        if not r.get("local_file_path"):
            continue
        vname = r["vietnamese_name"]
        label = f"{vname} (#{r['recording_id']})" if name_counts[vname] > 1 else vname
        birds.append(
            {
                "recording_id": int(r["recording_id"]),
                "name": vname,
                "label": label,
                "group": genus_to_vi(r["genus"], genus_names.get(r["genus"], [])),
                "duration": round(float(r.get("duration_seconds") or 0.0), 1),
                "format": (r.get("file_format") or "").upper(),
            }
        )
    birds.sort(key=lambda b: b["label"].lower())
    return jsonify({"birds": birds, "total": len(birds)})


@app.route("/api/audio/<int:recording_id>")
def api_audio(recording_id: int):
    get_engine()
    rec = _REC_BY_ID.get(recording_id)
    if not rec or not rec.get("local_file_path"):
        return jsonify({"error": "Không tìm thấy âm thanh"}), 404
    p = Path(rec["local_file_path"])
    if not p.exists():
        return jsonify({"error": "Tệp không tồn tại"}), 404
    mime = "audio/wav" if bf.sniff_format(str(p)) == "wav" else "audio/mpeg"
    return send_file(str(p), mimetype=mime, conditional=True)


@app.route("/api/query-audio/<token>")
def api_query_audio(token: str):
    item = QUERY_CACHE.get(token)
    if not item:
        return jsonify({"error": "Không tìm thấy tệp truy vấn"}), 404
    p = Path(item["path"])
    if not p.exists():
        return jsonify({"error": "Tệp đã hết hạn"}), 404
    mime = "audio/wav" if bf.sniff_format(str(p)) == "wav" else "audio/mpeg"
    return send_file(str(p), mimetype=mime, conditional=True)


@app.route("/api/search", methods=["POST"])
def api_search():
    engine = get_engine()

    metric = request.form.get("metric", "balanced_euclidean")
    if metric not in SUPPORTED_METRICS:
        metric = "balanced_euclidean"
    top_k = max(1, min(10, int(request.form.get("top_k", "5"))))
    save_to_db = request.form.get("save_to_db", "true").lower() == "true"
    exclude_self = request.form.get("exclude_self", "false").lower() == "true"

    audio_path: Optional[Path] = None
    query_name = ""
    exclude_ids = None
    query_token = uuid.uuid4().hex[:12]

    if "file" in request.files and request.files["file"].filename:
        f = request.files["file"]
        ext = Path(f.filename).suffix.lower() or ".wav"
        dest = UPLOAD_DIR / f"{query_token}{ext}"
        f.save(str(dest))
        audio_path = dest
        query_name = clean_vi_display(f.filename)
    else:
        rec_id_str = request.form.get("recording_id")
        if not rec_id_str:
            return jsonify({"error": "Chưa chọn tệp âm thanh"}), 400
        rec = _REC_BY_ID.get(int(rec_id_str))
        if not rec or not rec.get("local_file_path"):
            return jsonify({"error": "Không tìm thấy bản ghi mẫu"}), 404
        audio_path = Path(rec["local_file_path"])
        query_name = rec["vietnamese_name"]
        if exclude_self:
            exclude_ids = [int(rec["recording_id"])]

    try:
        resp = engine.search_file(
            audio_path,
            top_k=top_k,
            metric=metric,
            save_to_db=save_to_db,
            exclude_recording_ids=exclude_ids,
            return_audio=False,
            display_query_path=query_name,
        )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400

    # Lưu vết token để vẽ phổ Spectrogram & nghe lại tệp tải lên
    if len(QUERY_CACHE) > 20:
        oldest = next(iter(QUERY_CACHE))
        QUERY_CACHE.pop(oldest, None)
    QUERY_CACHE[query_token] = {"path": str(audio_path), "name": query_name}

    inter_rows = engine.build_intermediate_table(resp.v66_raw, resp.v62_search)
    intermediate = [
        {
            "dim": r["dim_66"],
            "name": r["feature_name"],
            "group": SHORT_GROUP_MAP.get(r["group"], r["group"]),
            "raw": round(float(r["raw_66"]), 4),
            "median": round(float(r["ref_median"]), 4),
            "iqr": round(float(r["ref_iqr"]), 4),
            "z": round(float(r["z_after_clip"]), 4),
            "used": bool(r["included_in_62"]),
        }
        for r in inter_rows
    ]

    hits = [
        {
            "rank": h.rank,
            "recording_id": h.recording_id,
            "name": h.vietnamese_name,
            "distance": round(h.distance_value, 4),
            "similarity": round(h.similarity_score * 100.0, 1),
            "pct_g1": round(h.pct_g1, 1),
            "pct_g2": round(h.pct_g2, 1),
            "pct_g3": round(h.pct_g3, 1),
            "audio_url": f"/api/audio/{h.recording_id}",
        }
        for h in resp.hits
    ]

    return jsonify(
        {
            "query_token": query_token,
            "query_name": query_name,
            "query_audio_url": f"/api/query-audio/{query_token}",
            "meta": {
                "format": resp.query_meta["format"].upper(),
                "sr_khz": round(resp.query_meta["src_sr"] / 1000.0, 1),
                "duration": round(resp.query_meta["duration_s"], 1),
                "extract_ms": round(resp.extract_ms),
                "search_ms": round(resp.search_ms, 2),
            },
            "session_id": resp.session_id,
            "warnings": resp.warnings,
            "hits": hits,
            "intermediate": intermediate,
        }
    )


@app.route("/api/spectrogram/query/<token>")
def api_spec_query(token: str):
    item = QUERY_CACHE.get(token)
    if not item:
        return jsonify({"error": "Không có dữ liệu phổ"}), 404
    png = render_spectrogram_png(item["path"], f"Truy vấn · {item['name']}")
    return Response(png, mimetype="image/png")


@app.route("/api/spectrogram/hit/<int:recording_id>")
def api_spec_hit(recording_id: int):
    get_engine()
    rec = _REC_BY_ID.get(recording_id)
    if not rec or not rec.get("local_file_path"):
        return jsonify({"error": "Không tìm thấy bản ghi"}), 404
    rank = request.args.get("rank", "")
    prefix = f"#{rank} · " if rank else ""
    png = render_spectrogram_png(rec["local_file_path"], f"{prefix}{rec['vietnamese_name']}")
    return Response(png, mimetype="image/png")


@app.route("/api/history")
def api_history():
    engine = get_engine()
    sessions = engine.db.fetch_recent_sessions(limit=25)
    out = [
        {
            "session_id": int(s["session_id"]),
            "executed_at": str(s["executed_at"]),
            "query_name": clean_vi_display(str(s["query_file_path"])),
            "metric": SHORT_METRIC_LABELS.get(str(s["distance_metric"]), str(s["distance_metric"])),
            "top_k": int(s["top_k"] or 5),
            "duration_ms": int(s["duration_ms"] or 0),
        }
        for s in sessions
    ]
    return jsonify({"sessions": out})


@app.route("/api/history/<int:session_id>")
def api_history_detail(session_id: int):
    engine = get_engine()
    rows = engine.db.fetch_session_results(session_id)
    hits = [
        {
            "rank": int(r["rank_position"]),
            "recording_id": int(r["recording_id"]),
            "name": str(r["vietnamese_name"]),
            "distance": round(float(r["distance_value"]), 4),
            "similarity": round(float(r["similarity_score"]) * 100.0, 1),
            "audio_url": f"/api/audio/{int(r['recording_id'])}",
        }
        for r in rows
    ]
    return jsonify({"session_id": session_id, "hits": hits})


@app.route("/api/stats")
def api_stats():
    engine = get_engine()
    summary = engine.db.get_database_summary()

    genus_names: Dict[str, list[str]] = {}
    fmt_counts = Counter()
    for r in engine.records:
        genus_names.setdefault(r["genus"], []).append(r["vietnamese_name"])
        fmt_counts[(r.get("file_format") or "WAV").upper()] += 1

    group_counts = Counter()
    for r in engine.records:
        g_vi = genus_to_vi(r["genus"], genus_names.get(r["genus"], []))
        group_counts[g_vi] += 1

    top_groups = [{"label": k, "count": int(v)} for k, v in group_counts.most_common(10)]
    formats = [{"label": k, "count": int(v)} for k, v in fmt_counts.most_common()]

    charts = []
    chart_defs = [
        ("Độ bền trước biến đổi", "fig_02_robustness_scenarios.png"),
        ("So sánh độ đo", "fig_03_metric_comparison_genus.png"),
        ("Thời gian xử lý", "fig_05_latency_profile.png"),
    ]
    for title, fname in chart_defs:
        if (RESULTS_DIR / fname).exists():
            charts.append({"title": title, "url": f"/api/chart/{fname}"})

    return jsonify(
        {
            "kpis": {
                "species": summary["tables"]["species"],
                "groups": len(genus_names),
                "vectors": summary["search_vectors_available"],
                "sessions": summary["tables"]["search_sessions"],
            },
            "top_groups": top_groups,
            "formats": formats,
            "charts": charts,
        }
    )


@app.route("/api/chart/<filename>")
def api_chart(filename: str):
    allowed = {
        "fig_01_intermediate_66_to_62.png",
        "fig_02_robustness_scenarios.png",
        "fig_03_metric_comparison_genus.png",
        "fig_04_unseen_spectrogram_compare.png",
        "fig_05_latency_profile.png",
    }
    if filename not in allowed:
        return jsonify({"error": "Không hợp lệ"}), 404
    p = RESULTS_DIR / filename
    if not p.exists():
        return jsonify({"error": "Không tìm thấy hình"}), 404
    return send_file(str(p), mimetype="image/png")


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass
    get_engine()
    print("Đang chạy web tại: http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
