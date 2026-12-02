"""
app_streamlit.py - Giao diện tìm kiếm tiếng chim tương đồng (hiện đại, tối giản, thuần tiếng Việt).

Chạy ứng dụng:
  streamlit run code/app_streamlit.py
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st
from scipy import signal

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

import birdfeat as bf  # noqa: E402
from db import BirdSoundDB, DBConfig  # noqa: E402
from search_engine import BirdSearchEngine, SUPPORTED_METRICS  # noqa: E402

st.set_page_config(
    page_title="Tìm kiếm tiếng chim",
    page_icon="🐦",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Be Vietnam Pro', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
}

.stApp {
    background: linear-gradient(180deg, #F0F6F4 0%, #F7F9F8 45%, #F4F7F6 100%);
}

.block-container {
    padding-top: 1.25rem;
    padding-bottom: 2.5rem;
    max-width: 1140px;
}

/* Ẩn thanh trang trí mặc định thừa */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }

/* Sidebar tinh gọn */
[data-testid="stSidebar"] {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}
[data-testid="stSidebar"] .block-container {
    padding-top: 1.5rem;
}

/* Header Hero gọn, sang */
.hero-bar {
    background: linear-gradient(135deg, #064E3B 0%, #0F766E 58%, #0D9488 100%);
    border-radius: 18px;
    padding: 1.35rem 1.75rem;
    margin-bottom: 1.25rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    box-shadow: 0 10px 28px rgba(6, 78, 59, 0.16);
}
.hero-left {
    display: flex;
    align-items: center;
    gap: 0.9rem;
}
.hero-icon {
    width: 44px;
    height: 44px;
    border-radius: 12px;
    background: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.24);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.35rem;
}
.hero-title {
    color: #FFFFFF;
    font-size: 1.55rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    margin: 0;
    line-height: 1.2;
}
.hero-pill {
    background: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.28);
    color: #ECFDF5;
    padding: 0.35rem 0.85rem;
    border-radius: 999px;
    font-size: 0.82rem;
    font-weight: 500;
    backdrop-filter: blur(6px);
}

/* Segmented Tabs hiện đại */
.stTabs [data-baseweb="tab-list"] {
    background: #E6EFECE0;
    padding: 5px;
    border-radius: 12px;
    gap: 6px;
    border: 1px solid #D5E4DF;
    width: fit-content;
    margin-bottom: 0.8rem;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 9px;
    padding: 0.45rem 1.15rem;
    font-weight: 600;
    font-size: 0.9rem;
    color: #475569;
    background: transparent;
    border: none;
}
.stTabs [aria-selected="true"] {
    background: #FFFFFF !important;
    color: #0F766E !important;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.08);
}
.stTabs [data-baseweb="tab-highlight"] {
    display: none;
}

/* Khung container trắng bo tròn */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF;
    border: 1px solid #E2ECE9 !important;
    border-radius: 16px !important;
    padding: 0.35rem 0.55rem;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.035);
    transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
}
[data-testid="stVerticalBlockBorderWrapper"]:hover {
    border-color: #99D5C9 !important;
    box-shadow: 0 8px 24px rgba(15, 118, 110, 0.09);
}

/* Nút chính nổi bật */
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #0F766E 0%, #059669 100%) !important;
    border: none !important;
    border-radius: 11px !important;
    padding: 0.58rem 1.2rem !important;
    font-weight: 600 !important;
    font-size: 0.95rem !important;
    letter-spacing: 0.01em;
    box-shadow: 0 4px 14px rgba(15, 118, 110, 0.25);
    transition: all 0.18s ease !important;
}
.stButton > button[kind="primary"]:hover {
    transform: translateY(-1px);
    box-shadow: 0 6px 18px rgba(15, 118, 110, 0.35);
}

/* Thẻ KPI gọn gàng */
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.85rem;
    margin: 0.75rem 0 1.25rem 0;
}
.kpi-card {
    background: #FFFFFF;
    border: 1px solid #E2ECE9;
    border-top: 3px solid #0F766E;
    border-radius: 14px;
    padding: 0.85rem 1.05rem;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
}
.kpi-label {
    font-size: 0.75rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #64748B;
    margin-bottom: 0.25rem;
}
.kpi-value {
    font-size: 1.28rem;
    font-weight: 700;
    color: #0F172A;
}

/* Nhãn mục */
.section-label {
    font-size: 1.02rem;
    font-weight: 700;
    color: #0F172A;
    margin: 0.3rem 0 0.75rem 0;
    display: flex;
    align-items: center;
    gap: 0.45rem;
}
.section-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #0F766E;
    display: inline-block;
}

/* Thẻ kết quả Top-5 */
.hit-row {
    display: flex;
    align-items: center;
    gap: 0.8rem;
}
.rank-badge {
    width: 36px;
    height: 36px;
    border-radius: 10px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 0.92rem;
    background: #ECFDF5;
    color: #0F766E;
    border: 1px solid #A7F3D0;
    flex-shrink: 0;
}
.rank-top1 {
    background: linear-gradient(135deg, #059669 0%, #0F766E 100%);
    color: #FFFFFF;
    border: none;
    box-shadow: 0 4px 10px rgba(5, 150, 105, 0.28);
}
.hit-name {
    font-size: 1.05rem;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.25;
}
.hit-chips {
    display: flex;
    gap: 0.35rem;
    margin-top: 0.3rem;
    flex-wrap: wrap;
}
.chip {
    font-size: 0.72rem;
    font-weight: 600;
    padding: 0.12rem 0.48rem;
    border-radius: 999px;
}
.chip-g1 { background: #FEF3C7; color: #92400E; }
.chip-g2 { background: #DBEAFE; color: #1E40AF; }
.chip-g3 { background: #D1FAE5; color: #065F46; }

/* Thanh tiến độ tương đồng */
.sim-wrap {
    padding: 0.15rem 0.25rem;
}
.sim-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 0.32rem;
}
.sim-pct {
    font-size: 1.12rem;
    font-weight: 700;
    color: #0F766E;
}
.sim-dist {
    font-size: 0.78rem;
    font-weight: 500;
    color: #64748B;
}
.sim-track {
    width: 100%;
    height: 8px;
    background: #E2E8F0;
    border-radius: 999px;
    overflow: hidden;
}
.sim-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #0F766E 0%, #10B981 100%);
}
.sim-fill-top1 {
    background: linear-gradient(90deg, #059669 0%, #34D399 100%);
}

/* Audio gọn gàng */
audio {
    height: 38px;
    width: 100%;
}

/* Uploader tinh tế */
[data-testid="stFileUploaderDropzone"] {
    border-radius: 12px !important;
    border: 1.5px dashed #99D5C9 !important;
    background: #F8FCFB !important;
}

/* Mobile responsive */
@media (max-width: 768px) {
    .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .hero-bar { flex-direction: column; align-items: flex-start; gap: 0.6rem; }
}
</style>
"""

SHORT_METRIC_LABELS = {
    "balanced_euclidean": "Euclid 3 nhóm",
    "euclidean": "Euclid 62D",
    "cosine": "Cosine",
}

SHORT_GROUP_MAP = {
    "G1: ZCR": "G1 · ZCR",
    "G2: Đặc trưng phổ": "G2 · Phổ",
    "G3: MFCC C1–C19": "G3 · MFCC",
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


def clean_vi_display(text: str) -> str:
    """Lấy tên chim tiếng Việt gọn từ tên tệp hoặc đường dẫn."""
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


# ---------------------------------------------------------------------------
# Biểu đồ đồng bộ bảng màu Emerald / Slate
# ---------------------------------------------------------------------------

def plot_audio_visual(x48: np.ndarray, title: str = ""):
    sr = bf.SR
    dur = len(x48) / sr
    step = max(1, len(x48) // 4500)
    t_wave = np.arange(0, len(x48), step) / sr
    y_wave = x48[::step]

    f, t_spec, Sxx = signal.spectrogram(
        x48,
        fs=sr,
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

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(7.6, 3.9), gridspec_kw={"height_ratios": [1, 1.85]})
    fig.patch.set_facecolor("#FFFFFF")
    ax1.set_facecolor("#F8FCFB")
    ax1.plot(t_wave, y_wave, color="#0F766E", linewidth=0.65)
    ax1.fill_between(t_wave, y_wave, 0, color="#14B8A6", alpha=0.18)
    ax1.set_xlim(0, max(dur, 0.1))
    ax1.set_ylabel("Biên độ", fontsize=8.5, color="#475569")
    ax1.set_xticks([])
    for sp in ("top", "right"):
        ax1.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax1.spines[sp].set_color("#CBD5E1")
    if title:
        ax1.set_title(title, fontsize=9.8, fontweight="bold", color="#0F172A", pad=6)
    ax1.grid(alpha=0.22, color="#94A3B8")

    ax2.pcolormesh(t_spec, f_sub, S_db, shading="auto", cmap="magma", vmin=vmax - 75.0, vmax=vmax)
    ax2.set_ylabel("kHz", fontsize=8.5, color="#475569")
    ax2.set_xlabel("Giây", fontsize=8.5, color="#475569")
    ax2.set_ylim(0, bf.FMAX / 1000.0)
    for sp in ("top", "right"):
        ax2.spines[sp].set_visible(False)
    fig.tight_layout(pad=0.6)
    return fig


def plot_group_contribution(hits):
    labels = [f"#{h.rank} {h.vietnamese_name}" for h in hits][::-1]
    p1 = [h.pct_g1 for h in hits][::-1]
    p2 = [h.pct_g2 for h in hits][::-1]
    p3 = [h.pct_g3 for h in hits][::-1]

    fig, ax = plt.subplots(figsize=(8.0, max(2.3, 0.5 * len(hits) + 0.85)))
    fig.patch.set_facecolor("#FFFFFF")
    y = np.arange(len(labels))
    ax.barh(y, p1, color="#F59E0B", height=0.58, label="ZCR")
    ax.barh(y, p2, left=p1, color="#3B82F6", height=0.58, label="Phổ")
    ax.barh(y, p3, left=[a + b for a, b in zip(p1, p2)], color="#0F766E", height=0.58, label="MFCC")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9, color="#0F172A")
    ax.set_xlabel("%", color="#64748B")
    ax.set_xlim(0, 100)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#CBD5E1")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.18), frameon=False, ncol=3, fontsize=8.8)
    ax.grid(axis="x", alpha=0.22, color="#94A3B8")
    fig.tight_layout(pad=0.6)
    return fig


def plot_bar_vi(series: pd.Series, color: str = "#0F766E"):
    s = series[::-1]
    fig, ax = plt.subplots(figsize=(6.2, max(2.8, 0.34 * len(s) + 0.7)))
    fig.patch.set_facecolor("#FFFFFF")
    y = np.arange(len(s))
    bars = ax.barh(y, s.values, color=color, height=0.62)
    ax.set_yticks(y)
    ax.set_yticklabels(s.index.tolist(), fontsize=9, color="#0F172A")
    for bar, val in zip(bars, s.values):
        ax.text(val + max(s.values) * 0.02, bar.get_y() + bar.get_height() / 2, str(int(val)),
                va="center", fontsize=8.5, fontweight="bold", color="#334155")
    ax.set_xlim(0, max(s.values) * 1.15)
    for sp in ("top", "right", "bottom"):
        ax.spines[sp].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.set_xticks([])
    fig.tight_layout(pad=0.5)
    return fig


def render_audio(file_path: Optional[str]):
    if not file_path or not Path(file_path).exists():
        st.caption("Không có âm thanh")
        return
    p = Path(file_path)
    try:
        mime = "audio/wav" if bf.sniff_format(str(p)) == "wav" else "audio/mpeg"
        st.audio(p.read_bytes(), format=mime)
    except Exception:
        st.caption("Lỗi âm thanh")


def render_kpi_row(items: list[tuple[str, str]]):
    cards = "".join(
        f'<div class="kpi-card"><div class="kpi-label">{lbl}</div><div class="kpi-value">{val}</div></div>'
        for lbl, val in items
    )
    st.markdown(f'<div class="kpi-grid">{cards}</div>', unsafe_allow_html=True)


@st.cache_resource(show_spinner="Đang tải dữ liệu...")
def get_engine():
    return BirdSearchEngine(db=BirdSoundDB(DBConfig(backend="auto")))


def main():
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    # ---------------- Sidebar tinh gọn ----------------
    with st.sidebar:
        st.markdown('<div class="section-label"><span class="section-dot"></span>Thiết lập</div>', unsafe_allow_html=True)
        metric = st.selectbox(
            "Độ đo",
            options=list(SUPPORTED_METRICS),
            format_func=lambda m: SHORT_METRIC_LABELS[m],
            index=0,
        )
        top_k = st.slider("Top-K", min_value=1, max_value=10, value=5)
        save_to_db = st.checkbox("Lưu lịch sử", value=True)

    try:
        engine = get_engine()
    except Exception as exc:
        st.error(f"Lỗi kết nối dữ liệu: {exc}")
        return

    # ---------------- Hero Header ----------------
    st.markdown(
        f"""
        <div class="hero-bar">
            <div class="hero-left">
                <div class="hero-icon">🐦</div>
                <div class="hero-title">Tìm kiếm tiếng chim</div>
            </div>
            <div class="hero-pill">{len(engine.records)} loài</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---------------- 4 Tab ----------------
    tab_search, tab_feat, tab_history, tab_stats = st.tabs(
        ["Tìm kiếm", "Đặc trưng", "Lịch sử", "Thống kê"]
    )

    # ===================== TAB 1: TÌM KIẾM =====================
    with tab_search:
        query_path: Optional[str] = None
        query_name: str = ""
        exclude_ids = None

        with st.container(border=True):
            col_left, col_right = st.columns([2.0, 1.35], gap="large")
            with col_left:
                mode = st.radio(
                    "Nguồn",
                    options=["upload", "sample"],
                    format_func=lambda m: "Tải tệp" if m == "upload" else "Mẫu có sẵn",
                    horizontal=True,
                    label_visibility="collapsed",
                )
                if mode == "upload":
                    uploaded = st.file_uploader("Tệp WAV / MP3", type=["wav", "mp3"])
                    if uploaded is not None:
                        tmp_dir = Path(tempfile.gettempdir()) / "bird_search_uploads"
                        tmp_dir.mkdir(parents=True, exist_ok=True)
                        tmp_file = tmp_dir / uploaded.name
                        tmp_file.write_bytes(uploaded.getvalue())
                        query_path = str(tmp_file)
                        query_name = clean_vi_display(uploaded.name)
                else:
                    name_counts = Counter(r["vietnamese_name"] for r in engine.records if r.get("local_file_path"))
                    options = {}
                    for r in engine.records:
                        if not r.get("local_file_path"):
                            continue
                        vname = r["vietnamese_name"]
                        label = f"{vname} (#{r['recording_id']})" if name_counts[vname] > 1 else vname
                        options[label] = r
                    picked_label = st.selectbox("Tên chim", options=list(options.keys()))
                    picked_rec = options[picked_label]
                    query_path = picked_rec["local_file_path"]
                    query_name = picked_rec["vietnamese_name"]
                    if st.checkbox("Loại bản ghi gốc", value=False):
                        exclude_ids = [int(picked_rec["recording_id"])]

            with col_right:
                st.markdown('<div class="section-label"><span class="section-dot"></span>Âm thanh truy vấn</div>', unsafe_allow_html=True)
                if query_path:
                    render_audio(query_path)
                else:
                    st.caption("Chưa chọn tệp")

                st.write("")
                run_btn = st.button(
                    "Tìm kiếm",
                    type="primary",
                    width="stretch",
                    disabled=(query_path is None),
                )

        if run_btn and query_path:
            try:
                with st.spinner("Đang tìm kiếm..."):
                    resp = engine.search_file(
                        query_path,
                        top_k=top_k,
                        metric=metric,
                        save_to_db=save_to_db,
                        exclude_recording_ids=exclude_ids,
                        return_audio=True,
                        display_query_path=query_name or clean_vi_display(query_path),
                    )
                st.session_state["last_response"] = resp
            except Exception as exc:
                st.error(str(exc))

        resp = st.session_state.get("last_response")
        if resp is not None:
            for w in resp.warnings:
                st.warning(w)

            render_kpi_row(
                [
                    ("Định dạng", f"{resp.query_meta['format'].upper()} · {resp.query_meta['src_sr'] // 1000} kHz"),
                    ("Thời lượng", f"{resp.query_meta['duration_s']:.1f} s"),
                    ("Trích xuất", f"{resp.extract_ms:.0f} ms"),
                    ("Tìm kiếm", f"{resp.search_ms:.2f} ms"),
                ]
            )

            st.markdown(
                f'<div class="section-label"><span class="section-dot"></span>Top-{len(resp.hits)} tương đồng</div>',
                unsafe_allow_html=True,
            )

            for h in resp.hits:
                sim_pct = h.similarity_score * 100.0
                bar_w = min(100.0, max(2.0, sim_pct))
                badge_cls = "rank-badge rank-top1" if h.rank == 1 else "rank-badge"
                fill_cls = "sim-fill sim-fill-top1" if h.rank == 1 else "sim-fill"

                with st.container(border=True):
                    c1, c2, c3 = st.columns([2.2, 1.5, 1.9], vertical_alignment="center")
                    with c1:
                        st.markdown(
                            f"""
                            <div class="hit-row">
                                <div class="{badge_cls}">#{h.rank}</div>
                                <div>
                                    <div class="hit-name">{h.vietnamese_name}</div>
                                    <div class="hit-chips">
                                        <span class="chip chip-g1">ZCR {h.pct_g1:.0f}%</span>
                                        <span class="chip chip-g2">Phổ {h.pct_g2:.0f}%</span>
                                        <span class="chip chip-g3">MFCC {h.pct_g3:.0f}%</span>
                                    </div>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                    with c2:
                        st.markdown(
                            f"""
                            <div class="sim-wrap">
                                <div class="sim-top">
                                    <span class="sim-pct">{sim_pct:.1f}%</span>
                                    <span class="sim-dist">d = {h.distance_value:.4f}</span>
                                </div>
                                <div class="sim-track">
                                    <div class="{fill_cls}" style="width: {bar_w:.1f}%;"></div>
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                    with c3:
                        render_audio(h.local_file_path)

            if resp.x48 is not None and resp.hits:
                with st.expander("Phổ Spectrogram"):
                    pick_rank = st.selectbox(
                        "Đối chiếu với",
                        options=[h.rank for h in resp.hits],
                        format_func=lambda r: f"#{r} · {resp.hits[r - 1].vietnamese_name}",
                    )
                    picked = resp.hits[pick_rank - 1]
                    sc1, sc2 = st.columns(2, gap="medium")
                    with sc1:
                        f1 = plot_audio_visual(resp.x48, title=f"Truy vấn · {clean_vi_display(resp.query_file_path)}")
                        st.pyplot(f1)
                        plt.close(f1)
                    with sc2:
                        if picked.local_file_path and Path(picked.local_file_path).exists():
                            xh, srh, _ = bf.read_audio(picked.local_file_path)
                            f2 = plot_audio_visual(bf.preprocess(xh, srh), title=f"#{picked.rank} · {picked.vietnamese_name}")
                            st.pyplot(f2)
                            plt.close(f2)

    # ===================== TAB 2: ĐẶC TRƯNG =====================
    with tab_feat:
        resp = st.session_state.get("last_response")
        if resp is None:
            st.caption("Chưa có dữ liệu tìm kiếm.")
        else:
            with st.container(border=True):
                st.markdown('<div class="section-label"><span class="section-dot"></span>Đóng góp 3 nhóm</div>', unsafe_allow_html=True)
                fig_g = plot_group_contribution(resp.hits)
                st.pyplot(fig_g)
                plt.close(fig_g)

            with st.container(border=True):
                st.markdown('<div class="section-label"><span class="section-dot"></span>Vector 66D → 62D</div>', unsafe_allow_html=True)
                df_inter = pd.DataFrame(engine.build_intermediate_table(resp.v66_raw, resp.v62_search))
                df_inter["Nhóm"] = df_inter["group"].map(lambda g: SHORT_GROUP_MAP.get(g, g))
                df_view = df_inter[
                    ["dim_66", "feature_name", "Nhóm", "raw_66", "ref_median", "ref_iqr", "z_after_clip", "included_in_62"]
                ].rename(
                    columns={
                        "dim_66": "#",
                        "feature_name": "Đặc trưng",
                        "raw_66": "Thô",
                        "ref_median": "Median",
                        "ref_iqr": "IQR",
                        "z_after_clip": "Z (62D)",
                        "included_in_62": "Dùng",
                    }
                )
                groups = df_view["Nhóm"].unique().tolist()
                selected_g = st.multiselect("Nhóm", options=groups, default=groups, label_visibility="collapsed")
                st.dataframe(df_view[df_view["Nhóm"].isin(selected_g)], width="stretch", hide_index=True)

    # ===================== TAB 3: LỊCH SỬ =====================
    with tab_history:
        sessions = engine.db.fetch_recent_sessions(limit=25)
        if not sessions:
            st.caption("Chưa có lịch sử.")
        else:
            with st.container(border=True):
                df_ses = pd.DataFrame(sessions)[
                    ["session_id", "executed_at", "query_file_path", "distance_metric", "top_k", "duration_ms"]
                ].rename(
                    columns={
                        "session_id": "ID",
                        "executed_at": "Thời điểm",
                        "query_file_path": "Tiếng chim truy vấn",
                        "distance_metric": "Độ đo",
                        "top_k": "Top-K",
                        "duration_ms": "ms",
                    }
                )
                df_ses["Tiếng chim truy vấn"] = df_ses["Tiếng chim truy vấn"].map(clean_vi_display)
                df_ses["Độ đo"] = df_ses["Độ đo"].map(lambda m: SHORT_METRIC_LABELS.get(m, m))
                st.dataframe(df_ses, width="stretch", hide_index=True)

            with st.container(border=True):
                sid = st.selectbox(
                    "Phiên",
                    options=[int(s["session_id"]) for s in sessions],
                    format_func=lambda x: f"#{x}",
                )
                saved = engine.db.fetch_session_results(sid)
                if saved:
                    df_saved = pd.DataFrame(saved)[
                        ["rank_position", "vietnamese_name", "distance_value", "similarity_score"]
                    ].rename(
                        columns={
                            "rank_position": "#",
                            "vietnamese_name": "Tên chim",
                            "distance_value": "Khoảng cách",
                            "similarity_score": "Tương đồng (%)",
                        }
                    )
                    df_saved["Tương đồng (%)"] = (df_saved["Tương đồng (%)"] * 100.0).round(2)
                    st.dataframe(df_saved, width="stretch", hide_index=True)

    # ===================== TAB 4: THỐNG KÊ =====================
    with tab_stats:
        summary = engine.db.get_database_summary()
        df_rec = pd.DataFrame(engine.records)
        genus_names = df_rec.groupby("genus")["vietnamese_name"].apply(list).to_dict()
        df_rec["nhom_chim"] = df_rec["genus"].map(lambda g: genus_to_vi(g, genus_names.get(g, [])))

        render_kpi_row(
            [
                ("Loài", str(summary["tables"]["species"])),
                ("Nhóm chim", str(df_rec["genus"].nunique())),
                ("Vector 62D", str(summary["search_vectors_available"])),
                ("Phiên tìm kiếm", str(summary["tables"]["search_sessions"])),
            ]
        )

        ca, cb = st.columns(2, gap="medium")
        with ca:
            with st.container(border=True):
                st.markdown('<div class="section-label"><span class="section-dot"></span>Top 10 nhóm chim</div>', unsafe_allow_html=True)
                fig_g10 = plot_bar_vi(df_rec["nhom_chim"].value_counts().head(10), color="#0F766E")
                st.pyplot(fig_g10)
                plt.close(fig_g10)
        with cb:
            with st.container(border=True):
                st.markdown('<div class="section-label"><span class="section-dot"></span>Định dạng tệp</div>', unsafe_allow_html=True)
                fig_fmt = plot_bar_vi(df_rec["file_format"].str.upper().value_counts(), color="#059669")
                st.pyplot(fig_fmt)
                plt.close(fig_fmt)

        results_dir = PROJECT_ROOT / "results"
        chart_files = [
            ("Độ bền trước biến đổi", results_dir / "fig_02_robustness_scenarios.png"),
            ("So sánh độ đo", results_dir / "fig_03_metric_comparison_genus.png"),
            ("Thời gian xử lý", results_dir / "fig_05_latency_profile.png"),
        ]
        existing = [(lbl, p) for lbl, p in chart_files if p.exists()]
        if existing:
            for lbl, img_p in existing:
                with st.container(border=True):
                    st.markdown(f'<div class="section-label"><span class="section-dot"></span>{lbl}</div>', unsafe_allow_html=True)
                    st.image(str(img_p), width="stretch")


if __name__ == "__main__":
    main()
