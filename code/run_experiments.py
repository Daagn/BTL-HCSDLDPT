"""
run_experiments.py - Bộ kịch bản kiểm thử và thực nghiệm đầy đủ cho Phần IV (IV-05, IV-06, IV-07 & Yêu cầu 4b).

Tất cả số liệu đều chạy thực tế trên bộ dữ liệu BirdDataset600 và 500 vector của bird_sound_db_v2:
- Minh họa kết quả trung gian 4b: 1 bản ghi mẫu từ 66D thô -> 62D chuẩn hóa -> Top-5 phân rã 3 nhóm G1/G2/G3.
- Kịch bản 1 (Self-retrieval / Khớp cấu hình): 10 file (5 WAV + 5 MP3) từ DB.
- Kịch bản 2 (Độ bền trước biến đổi thực tế): 15 file đa dạng qua 5 biến đổi
  (giảm âm lượng -12 dB, cắt 10s năng lượng cao, cắt 5s giữa file, thêm nhiễu trắng SNR 20 dB, SNR 10 dB).
- Kịch bản 3 (Tương đồng cùng chi & so sánh độ đo - Leave-One-Out trên 378 bản ghi thuộc 106 chi >=2 loài):
  So sánh balanced_euclidean vs euclidean vs cosine so với baseline ngẫu nhiên.
- Kịch bản 4 (Loài chưa có trong CSDL - Held-out 10 loài đa dạng):
  Loại 10 loài khỏi tập ứng viên (còn 490 loài), truy vấn và ghi nhận Top-5 + đối chiếu Spectrogram.
- Kịch bản 5 (Trường hợp biên & xử lý lỗi): file hỏng/sai định dạng, file 0 byte, file rất ngắn 0.1s, file im lặng.
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import signal
from scipy.io import wavfile

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent
RESULTS_DIR = PROJECT_ROOT / "results"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

import birdfeat as bf  # noqa: E402
from db import BirdSoundDB, DBConfig  # noqa: E402
from search_engine import (  # noqa: E402
    BirdSearchEngine,
    SUPPORTED_METRICS,
    compute_distances_vectorized,
)


def _ensure_utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


def _write_wav_float32(path: Path, x: np.ndarray, sr: int = bf.SR):
    x = np.asarray(x, dtype=np.float32)
    peak = float(np.max(np.abs(x))) if len(x) else 1.0
    if peak > 0.99:
        x = x * (0.95 / peak)
    wavfile.write(str(path), sr, x)


def _extract_active_segment(x48: np.ndarray, seg_sec: float = 10.0) -> np.ndarray:
    """Chọn đoạn dài seg_sec có năng lượng RMS trung bình lớn nhất trong bản ghi."""
    seg_len = int(round(seg_sec * bf.SR))
    if len(x48) <= seg_len:
        return x48.copy()
    step = int(0.5 * bf.SR)
    best_start, best_energy = 0, -1.0
    for s in range(0, len(x48) - seg_len + 1, step):
        e = float(np.mean(x48[s : s + seg_len] ** 2))
        if e > best_energy:
            best_energy = e
            best_start = s
    return x48[best_start : best_start + seg_len].copy()


def _extract_middle_segment(x48: np.ndarray, seg_sec: float = 5.0) -> np.ndarray:
    seg_len = int(round(seg_sec * bf.SR))
    if len(x48) <= seg_len:
        return x48.copy()
    start = (len(x48) - seg_len) // 2
    return x48[start : start + seg_len].copy()


def _add_white_noise_snr(x48: np.ndarray, snr_db: float, rng: np.random.Generator) -> np.ndarray:
    sig_power = float(np.mean(x48 ** 2))
    if sig_power <= 1e-12:
        return x48.copy()
    noise_power = sig_power / (10.0 ** (snr_db / 10.0))
    noise = rng.normal(0.0, math.sqrt(noise_power), size=len(x48))
    return x48 + noise


def _pick_diverse_records(records: List[Dict[str, Any]], target_genera: List[str]) -> List[Dict[str, Any]]:
    """Chọn bản ghi đại diện từ các chi mục tiêu (ưu tiên thời lượng 15-50s)."""
    chosen: List[Dict[str, Any]] = []
    used_ids = set()
    for g in target_genera:
        cands = [
            r for r in records
            if r["genus"] == g and r["local_file_path"] and int(r["recording_id"]) not in used_ids
        ]
        if not cands:
            continue
        # Ưu tiên bản ghi dài 15-45s để cắt 10s và 5s đều có ý nghĩa
        cands.sort(key=lambda r: abs(float(r.get("duration_seconds") or 25.0) - 28.0))
        pick = cands[0]
        chosen.append(pick)
        used_ids.add(int(pick["recording_id"]))
    return chosen


def run_all_experiments(backend: str = "sqlite") -> Dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial"]
    plt.rcParams["axes.unicode_minus"] = False

    summary: Dict[str, Any] = {}
    rng = np.random.default_rng(2026)

    with BirdSearchEngine(db_config=DBConfig(backend=backend)) as engine:
        records = engine.records
        rec_by_id = {int(r["recording_id"]): r for r in records}
        print(f"Đã nạp {len(records)} vector 62D từ: {engine.db.connection_note}")

        # =====================================================================
        # 0. MINH HỌA KẾT QUẢ TRUNG GIAN (YÊU CẦU 4b)
        # Chọn 1 bản ghi tiêu biểu: Hoét Sibêri (Turdus eunomus, rec_id=3)
        # hoặc Dẽ mỏ rộng (Calidris falcinellus, rec_id=2)
        # =====================================================================
        print("\n[0/5] Tạo minh họa kết quả trung gian (Yêu cầu 4b)...")
        demo_rec = rec_by_id.get(2) or records[0]
        resp_4b = engine.search_file(
            demo_rec["local_file_path"],
            top_k=5,
            metric="balanced_euclidean",
            save_to_db=False,
            exclude_recording_ids=[int(demo_rec["recording_id"])],  # loại chính nó để thấy Top-5 gần nhất thật sự
        )
        inter_table = engine.build_intermediate_table(resp_4b.v66_raw, resp_4b.v62_search)
        df_inter_4b = pd.DataFrame(inter_table)
        df_inter_4b.to_csv(RESULTS_DIR / "intermediate_walkthrough_4b.csv", index=False, encoding="utf-8-sig")

        df_top5_4b = pd.DataFrame([h.to_dict() for h in resp_4b.hits])
        df_top5_4b.to_csv(RESULTS_DIR / "intermediate_top5_breakdown_4b.csv", index=False, encoding="utf-8-sig")

        # Vẽ Fig 01: Biểu đồ 62D chuẩn hóa & Phân rã đóng góp 3 nhóm Top-5
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 4.8), gridspec_kw={"width_ratios": [1.3, 1.0]})
        colors_62 = [
            "#f59e0b" if bf.GROUP_OF[n] == 1 else ("#3b82f6" if bf.GROUP_OF[n] == 2 else "#10b981")
            for n in bf.COMPARE_NAMES
        ]
        ax1.bar(np.arange(1, 63), resp_4b.v62_search, color=colors_62, width=0.8)
        ax1.axhline(0, color="black", linewidth=0.7)
        ax1.axhline(5.0, color="red", linestyle="--", linewidth=0.7, alpha=0.6)
        ax1.axhline(-5.0, color="red", linestyle="--", linewidth=0.7, alpha=0.6)
        ax1.set_title(f"Vector 62 chiều chuẩn hóa: {demo_rec['vietnamese_name']} (Rec #{demo_rec['recording_id']})", fontsize=10.5)
        ax1.set_xlabel("Chỉ số chiều đặc trưng (1–2: ZCR | 3–24: Phổ | 25–62: MFCC C1–C19)")
        ax1.set_ylabel("Giá trị Z (Median/IQR, chặn ±5)")
        ax1.grid(axis="y", alpha=0.25)

        labels = [f"#{h.rank} {h.vietnamese_name}\n(d={h.distance_value:.3f})" for h in resp_4b.hits][::-1]
        p1 = [h.pct_g1 for h in resp_4b.hits][::-1]
        p2 = [h.pct_g2 for h in resp_4b.hits][::-1]
        p3 = [h.pct_g3 for h in resp_4b.hits][::-1]
        y = np.arange(len(labels))
        ax2.barh(y, p1, color="#f59e0b", label="G1: ZCR (2D)")
        ax2.barh(y, p2, left=p1, color="#3b82f6", label="G2: Phổ (22D)")
        ax2.barh(y, p3, left=[a + b for a, b in zip(p1, p2)], color="#10b981", label="G3: MFCC (38D)")
        ax2.set_yticks(y)
        ax2.set_yticklabels(labels, fontsize=8.5)
        ax2.set_xlim(0, 100)
        ax2.set_xlabel("Tỷ lệ đóng góp vào tổng $d^2$ (%)")
        ax2.set_title("Phân rã khoảng cách Top-5 (loại bản ghi gốc)", fontsize=10.5)
        ax2.legend(loc="lower right", fontsize=8)
        ax2.grid(axis="x", alpha=0.25)
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "fig_01_intermediate_66_to_62.png", dpi=170)
        plt.close(fig)

        summary["intermediate_4b"] = {
            "query_recording_id": int(demo_rec["recording_id"]),
            "query_species": f"{demo_rec['vietnamese_name']} ({demo_rec['scientific_name']})",
            "query_file": demo_rec["file_name"],
            "extract_ms": round(resp_4b.extract_ms, 2),
            "search_ms": round(resp_4b.search_ms, 3),
            "top5": [
                {
                    "rank": h.rank,
                    "recording_id": h.recording_id,
                    "vietnamese_name": h.vietnamese_name,
                    "scientific_name": h.scientific_name,
                    "distance": round(h.distance_value, 5),
                    "similarity_pct": round(h.similarity_score * 100, 2),
                    "d_g1": round(h.d_g1_zcr, 4),
                    "d_g2": round(h.d_g2_spectral, 4),
                    "d_g3": round(h.d_g3_mfcc, 4),
                    "pct_g1": round(h.pct_g1, 1),
                    "pct_g2": round(h.pct_g2, 1),
                    "pct_g3": round(h.pct_g3, 1),
                }
                for h in resp_4b.hits
            ],
        }

        # =====================================================================
        # 1. KỊCH BẢN 1: TỰ KHỚP TRÊN FILE GỐC (5 WAV + 5 MP3) + ĐO THỜI GIAN
        # =====================================================================
        print("[1/5] Chạy Kịch bản 1 (Tự khớp 10 file WAV/MP3 + đo hiệu năng)...")
        wav_sample = [r for r in records if r["local_file_path"] and bf.sniff_format(r["local_file_path"]) == "wav"][:5]
        mp3_sample = [r for r in records if r["local_file_path"] and bf.sniff_format(r["local_file_path"]) == "mp3"][:5]

        sc1_rows = []
        for r in wav_sample + mp3_sample:
            resp = engine.search_file(r["local_file_path"], top_k=5, metric="balanced_euclidean", save_to_db=False)
            top1 = resp.hits[0]
            top2 = resp.hits[1]
            sc1_rows.append(
                {
                    "recording_id": int(r["recording_id"]),
                    "vietnamese_name": r["vietnamese_name"],
                    "scientific_name": r["scientific_name"],
                    "file_name": r["file_name"],
                    "real_format": resp.query_meta["format"].upper(),
                    "duration_s": resp.query_meta["duration_s"],
                    "top1_recording_id": top1.recording_id,
                    "top1_match": top1.recording_id == int(r["recording_id"]),
                    "top1_distance": round(top1.distance_value, 7),
                    "top1_similarity_pct": round(top1.similarity_score * 100.0, 4),
                    "top2_species": f"{top2.vietnamese_name} ({top2.scientific_name})",
                    "top2_distance": round(top2.distance_value, 5),
                    "extract_ms": round(resp.extract_ms, 2),
                    "search_ms": round(resp.search_ms, 3),
                    "total_ms": round(resp.total_ms, 2),
                }
            )
        df_sc1 = pd.DataFrame(sc1_rows)
        df_sc1.to_csv(RESULTS_DIR / "scenario1_self_retrieval.csv", index=False, encoding="utf-8-sig")
        summary["scenario1_self_retrieval"] = {
            "n_queries": len(df_sc1),
            "top1_accuracy_pct": round(100.0 * df_sc1["top1_match"].mean(), 2),
            "max_distance_wav": float(df_sc1[df_sc1["real_format"] == "WAV"]["top1_distance"].max()),
            "max_distance_mp3": float(df_sc1[df_sc1["real_format"] == "MP3"]["top1_distance"].max()),
            "mean_extract_ms": round(float(df_sc1["extract_ms"].mean()), 2),
            "mean_search_ms": round(float(df_sc1["search_ms"].mean()), 3),
            "mean_total_ms": round(float(df_sc1["total_ms"].mean()), 2),
        }
        print(
            f"  -> Top-1: {summary['scenario1_self_retrieval']['top1_accuracy_pct']}% | "
            f"Extract TB: {summary['scenario1_self_retrieval']['mean_extract_ms']} ms | "
            f"Search TB: {summary['scenario1_self_retrieval']['mean_search_ms']} ms"
        )

        # =====================================================================
        # 2. KỊCH BẢN 2: ĐỘ BỀN TRƯỚC BIẾN ĐỔI THỰC TẾ (15 bản ghi x 5 phép biến đổi)
        # =====================================================================
        print("[2/5] Chạy Kịch bản 2 (Độ bền trước 5 phép biến đổi âm thanh trên 15 loài)...")
        rob_genera = [
            "Calidris", "Turdus", "Ficedula", "Garrulax", "Prinia",
            "Phylloscopus", "Treron", "Psilopogon", "Pycnonotus", "Tringa",
            "Falco", "Ardea", "Picus", "Aethopyga", "Larus",
        ]
        rob_records = _pick_diverse_records(records, rob_genera)

        transforms = [
            ("gain_minus_12db", "Giảm âm lượng -12 dB"),
            ("active_10s", "Cắt 10s năng lượng cao"),
            ("middle_5s", "Cắt 5s giữa bản ghi"),
            ("noise_snr20", "Thêm nhiễu trắng (SNR 20 dB)"),
            ("noise_snr10", "Thêm nhiễu trắng (SNR 10 dB)"),
        ]

        sc2_rows = []
        latency_points = []
        with tempfile.TemporaryDirectory(prefix="bird_exp_") as tmpdir:
            tmp_path = Path(tmpdir)
            for r in rob_records:
                rec_id = int(r["recording_id"])
                x_raw, sr_raw, _ = bf.read_audio(r["local_file_path"])
                x48 = bf.preprocess(x_raw, sr_raw)

                # Đo hiệu năng trên bản ghi gốc luôn để làm dữ liệu biểu đồ latency
                t0 = time.perf_counter()
                v66_orig = bf.extract_vector66(x48)
                ext_orig_ms = (time.perf_counter() - t0) * 1000.0
                v62_orig = bf.to_compare62(v66_orig, engine.norm_params)[0]
                _, srch_orig_ms, _ = engine.search_vector(v62_orig, top_k=5)
                latency_points.append(
                    {
                        "duration_s": round(len(x48) / bf.SR, 2),
                        "extract_ms": round(ext_orig_ms, 2),
                        "search_ms": round(srch_orig_ms, 3),
                        "label": "Bản ghi gốc",
                    }
                )

                variants = {
                    "gain_minus_12db": x48 * (10.0 ** (-12.0 / 20.0)),
                    "active_10s": _extract_active_segment(x48, 10.0),
                    "middle_5s": _extract_middle_segment(x48, 5.0),
                    "noise_snr20": _add_white_noise_snr(x48, 20.0, rng),
                    "noise_snr10": _add_white_noise_snr(x48, 10.0, rng),
                }

                for code_name, label_vi in transforms:
                    wav_file = tmp_path / f"rec{rec_id}_{code_name}.wav"
                    _write_wav_float32(wav_file, variants[code_name], sr=bf.SR)
                    resp = engine.search_file(wav_file, top_k=5, metric="balanced_euclidean", save_to_db=False)
                    # Xác định thứ hạng thực tế của bản ghi gốc trên toàn bộ 500 vector
                    all_dists = compute_distances_vectorized(resp.v62_search, engine.matrix62, metric="balanced_euclidean")
                    rec_ids_arr = np.array([int(rec["recording_id"]) for rec in records])
                    full_order = np.lexsort((rec_ids_arr, all_dists))
                    pos_matches = np.where(rec_ids_arr[full_order] == rec_id)[0]
                    found_rank = int(pos_matches[0]) + 1 if len(pos_matches) else None
                    found_dist = float(all_dists[full_order[pos_matches[0]]]) if len(pos_matches) else None
                    top1 = resp.hits[0]
                    sc2_rows.append(
                        {
                            "transform_code": code_name,
                            "transform_label": label_vi,
                            "recording_id": rec_id,
                            "vietnamese_name": r["vietnamese_name"],
                            "scientific_name": r["scientific_name"],
                            "query_duration_s": resp.query_meta["duration_s"],
                            "true_rank": found_rank,
                            "hit_top1": found_rank == 1,
                            "hit_top5": found_rank is not None and found_rank <= 5,
                            "reciprocal_rank": (1.0 / found_rank) if found_rank else 0.0,
                            "dist_to_self": round(float(found_dist), 5) if found_dist is not None else None,
                            "top1_species": f"{top1.vietnamese_name} ({top1.scientific_name})",
                            "top1_distance": round(top1.distance_value, 5),
                            "extract_ms": round(resp.extract_ms, 2),
                            "search_ms": round(resp.search_ms, 3),
                        }
                    )
                    latency_points.append(
                        {
                            "duration_s": resp.query_meta["duration_s"],
                            "extract_ms": round(resp.extract_ms, 2),
                            "search_ms": round(resp.search_ms, 3),
                            "label": label_vi,
                        }
                    )

        df_sc2 = pd.DataFrame(sc2_rows)
        df_sc2.to_csv(RESULTS_DIR / "scenario2_robustness_details.csv", index=False, encoding="utf-8-sig")

        sc2_agg_rows = []
        for code_name, label_vi in transforms:
            sub = df_sc2[df_sc2["transform_code"] == code_name]
            sc2_agg_rows.append(
                {
                    "transform_code": code_name,
                    "transform_label": label_vi,
                    "n_queries": len(sub),
                    "top1_acc_pct": round(100.0 * sub["hit_top1"].mean(), 2),
                    "top5_acc_pct": round(100.0 * sub["hit_top5"].mean(), 2),
                    "mrr": round(float(sub["reciprocal_rank"].mean()), 4),
                    "mean_dist_to_self": round(float(sub["dist_to_self"].mean()), 4),
                    "median_rank": float(sub["true_rank"].median()),
                    "mean_extract_ms": round(float(sub["extract_ms"].mean()), 1),
                }
            )
        df_sc2_sum = pd.DataFrame(sc2_agg_rows)
        df_sc2_sum.to_csv(RESULTS_DIR / "scenario2_robustness_summary.csv", index=False, encoding="utf-8-sig")
        summary["scenario2_robustness"] = sc2_agg_rows
        for row in sc2_agg_rows:
            print(
                f"  -> {row['transform_label']:<30} | Top-1={row['top1_acc_pct']:5.1f}% | "
                f"Top-5={row['top5_acc_pct']:5.1f}% | MRR={row['mrr']:.3f} | d_TB={row['mean_dist_to_self']:.3f}"
            )

        # Vẽ Fig 02: Biểu đồ độ bền trước biến đổi
        fig, ax = plt.subplots(figsize=(9.5, 4.6))
        x_pos = np.arange(len(df_sc2_sum))
        w = 0.36
        b1 = ax.bar(x_pos - w / 2, df_sc2_sum["top1_acc_pct"], width=w, color="#2563eb", label="Top-1 Accuracy (%)")
        b2 = ax.bar(x_pos + w / 2, df_sc2_sum["top5_acc_pct"], width=w, color="#10b981", label="Top-5 Accuracy (%)")
        for bar in list(b1) + list(b2):
            h = bar.get_height()
            ax.annotate(f"{h:.1f}%", (bar.get_x() + bar.get_width() / 2, h + 1.5), ha="center", va="bottom", fontsize=8.5)
        ax.set_xticks(x_pos)
        ax.set_xticklabels(
            ["Giảm âm\n-12 dB", "Cắt 10s\nnăng lượng cao", "Cắt 5s\ngiữa file", "Nhiễu trắng\nSNR 20 dB", "Nhiễu trắng\nSNR 10 dB"],
            fontsize=9,
        )
        ax.set_ylim(0, 114)
        ax.set_ylabel("Tỷ lệ tìm đúng bản ghi gốc (%)")
        ax.set_title("Độ bền của hệ thống tìm kiếm Top-5 trước các biến đổi âm thanh (n = 15 loài/kịch bản)", fontsize=11)
        ax.legend(loc="upper right")
        ax.grid(axis="y", alpha=0.25)
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "fig_02_robustness_scenarios.png", dpi=170)
        plt.close(fig)

        # =====================================================================
        # 3. KỊCH BẢN 3: LEAVE-ONE-OUT CÙNG CHI TRÊN 378 BẢN GHI & SO SÁNH 3 ĐỘ ĐO
        # =====================================================================
        print("[3/5] Chạy Kịch bản 3 (Leave-One-Out cùng chi trên 378 bản ghi, so sánh 3 độ đo)...")
        genera_all = [r["genus"] for r in records]
        genus_counts = pd.Series(genera_all).value_counts().to_dict()
        eligible_idx = [i for i, g in enumerate(genera_all) if genus_counts[g] >= 2]
        n_elig = len(eligible_idx)

        # Tính baseline ngẫu nhiên (kỳ vọng khi chọn 5 bản ghi ngẫu nhiên từ 499 bản ghi còn lại)
        rand_hit1_list, rand_hit5_list, rand_p5_list = [], [], []
        for idx in eligible_idx:
            m_same = genus_counts[genera_all[idx]] - 1
            N_rem = len(records) - 1
            rand_hit1_list.append(m_same / N_rem)
            # P(ít nhất 1 cùng chi trong 5 chọn không hoàn lại)
            p_none = 1.0
            for j in range(5):
                p_none *= (N_rem - m_same - j) / (N_rem - j)
            rand_hit5_list.append(1.0 - p_none)
            rand_p5_list.append(m_same / N_rem)

        metric_rows = []
        for metric in SUPPORTED_METRICS:
            hit1, hit5, p5_sum, mrr_sum = 0, 0, 0.0, 0.0
            t_m0 = time.perf_counter()
            for idx in eligible_idx:
                q = engine.matrix62[idx]
                dists = compute_distances_vectorized(q, engine.matrix62, metric=metric)
                dists[idx] = np.inf  # Leave-One-Out
                order = np.argsort(dists)
                top5_g = [genera_all[j] for j in order[:5]]
                q_g = genera_all[idx]
                if top5_g[0] == q_g:
                    hit1 += 1
                matches = sum(1 for g in top5_g if g == q_g)
                if matches > 0:
                    hit5 += 1
                p5_sum += matches / 5.0
                # Tìm rank đầu tiên cùng chi
                for rk, j in enumerate(order, start=1):
                    if genera_all[int(j)] == q_g:
                        mrr_sum += 1.0 / rk
                        break
            elapsed_ms = (time.perf_counter() - t_m0) * 1000.0
            metric_rows.append(
                {
                    "metric": metric,
                    "metric_label": {
                        "balanced_euclidean": "Euclid cân bằng 3 nhóm (birdfeat)",
                        "euclidean": "Euclid thuần 62D",
                        "cosine": "Khoảng cách Cosine",
                    }[metric],
                    "n_queries": n_elig,
                    "genus_hit1_pct": round(100.0 * hit1 / n_elig, 2),
                    "genus_hit5_pct": round(100.0 * hit5 / n_elig, 2),
                    "genus_p_at_5_pct": round(100.0 * p5_sum / n_elig, 2),
                    "genus_mrr": round(mrr_sum / n_elig, 4),
                    "avg_search_ms": round(elapsed_ms / n_elig, 4),
                }
            )

        metric_rows.append(
            {
                "metric": "random_baseline",
                "metric_label": "Mức ngẫu nhiên (Baseline)",
                "n_queries": n_elig,
                "genus_hit1_pct": round(100.0 * float(np.mean(rand_hit1_list)), 2),
                "genus_hit5_pct": round(100.0 * float(np.mean(rand_hit5_list)), 2),
                "genus_p_at_5_pct": round(100.0 * float(np.mean(rand_p5_list)), 2),
                "genus_mrr": None,
                "avg_search_ms": None,
            }
        )

        df_sc3 = pd.DataFrame(metric_rows)
        df_sc3.to_csv(RESULTS_DIR / "scenario3_metric_comparison.csv", index=False, encoding="utf-8-sig")
        summary["scenario3_metric_comparison"] = metric_rows
        for r in metric_rows:
            print(
                f"  -> {r['metric_label']:<36} | Hit@1={r['genus_hit1_pct']:5.2f}% | "
                f"Hit@5={r['genus_hit5_pct']:5.2f}% | P@5={r['genus_p_at_5_pct']:5.2f}% | MRR={r['genus_mrr']}"
            )

        # Vẽ Fig 03: So sánh 3 độ đo + Baseline ngẫu nhiên
        fig, ax = plt.subplots(figsize=(9.5, 4.6))
        x_pos = np.arange(len(df_sc3))
        w = 0.25
        b1 = ax.bar(x_pos - w, df_sc3["genus_hit1_pct"], width=w, color="#2563eb", label="Genus Hit@1 (%)")
        b2 = ax.bar(x_pos, df_sc3["genus_hit5_pct"], width=w, color="#10b981", label="Genus Hit@5 (%)")
        b3 = ax.bar(x_pos + w, df_sc3["genus_p_at_5_pct"], width=w, color="#f59e0b", label="Genus Precision@5 (%)")
        for bar in list(b1) + list(b2) + list(b3):
            h = bar.get_height()
            ax.annotate(f"{h:.1f}%", (bar.get_x() + bar.get_width() / 2, h + 0.7), ha="center", va="bottom", fontsize=7.8)
        ax.set_xticks(x_pos)
        ax.set_xticklabels(
            ["Euclid cân bằng\n3 nhóm (birdfeat)", "Euclid thuần\n62 chiều", "Khoảng cách\nCosine", "Baseline\nngẫu nhiên"],
            fontsize=9,
        )
        ax.set_ylim(0, max(df_sc3["genus_hit5_pct"]) + 10)
        ax.set_ylabel("Tỷ lệ (%)")
        ax.set_title(f"So sánh độ đo tìm kiếm theo mức cùng chi (Leave-One-Out, n = {n_elig} loài thuộc 106 chi)", fontsize=10.8)
        ax.legend(loc="upper right")
        ax.grid(axis="y", alpha=0.25)
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "fig_03_metric_comparison_genus.png", dpi=170)
        plt.close(fig)

        # =====================================================================
        # 4. KỊCH BẢN 4: LOÀI CHƯA CÓ TRONG CSDL (HELD-OUT 10 LOÀI ĐA DẠNG)
        # =====================================================================
        print("[4/5] Chạy Kịch bản 4 (Loài chưa có trong CSDL - Held-out 10 loài khỏi tập 490 loài)...")
        unseen_genera = [
            "Turdus", "Prinia", "Treron", "Pycnonotus", "Calidris",
            "Psilopogon", "Aethopyga", "Phylloscopus", "Garrulax", "Larus",
        ]
        unseen_recs = _pick_diverse_records(records, unseen_genera)
        heldout_ids = {int(r["recording_id"]) for r in unseen_recs}

        sc4_rows = []
        spec_pairs = []
        for r in unseen_recs:
            rec_id = int(r["recording_id"])
            resp = engine.search_file(
                r["local_file_path"],
                top_k=5,
                metric="balanced_euclidean",
                save_to_db=False,
                exclude_recording_ids=heldout_ids,
            )
            same_genus_in_top5 = sum(1 for h in resp.hits if h.genus == r["genus"])
            if len(spec_pairs) < 2 and same_genus_in_top5 > 0:
                spec_pairs.append((r, resp.hits[0]))
            for h in resp.hits:
                sc4_rows.append(
                    {
                        "query_recording_id": rec_id,
                        "query_species_vi": r["vietnamese_name"],
                        "query_species_sci": r["scientific_name"],
                        "query_genus": r["genus"],
                        "rank": h.rank,
                        "hit_recording_id": h.recording_id,
                        "hit_species_vi": h.vietnamese_name,
                        "hit_species_sci": h.scientific_name,
                        "hit_genus": h.genus,
                        "same_genus": h.genus == r["genus"],
                        "distance": round(h.distance_value, 5),
                        "similarity_pct": round(h.similarity_score * 100.0, 2),
                        "d_g1": round(h.d_g1_zcr, 4),
                        "d_g2": round(h.d_g2_spectral, 4),
                        "d_g3": round(h.d_g3_mfcc, 4),
                    }
                )
        if len(spec_pairs) < 2:
            for r in unseen_recs[:2]:
                resp_tmp = engine.search_file(
                    r["local_file_path"], top_k=1, metric="balanced_euclidean", save_to_db=False, exclude_recording_ids=heldout_ids
                )
                if len(spec_pairs) < 2:
                    spec_pairs.append((r, resp_tmp.hits[0]))

        df_sc4 = pd.DataFrame(sc4_rows)
        df_sc4.to_csv(RESULTS_DIR / "scenario4_unseen_species_top5.csv", index=False, encoding="utf-8-sig")

        per_q_hit5 = df_sc4.groupby("query_recording_id")["same_genus"].any()
        per_q_hit1 = df_sc4[df_sc4["rank"] == 1].set_index("query_recording_id")["same_genus"]
        summary["scenario4_unseen_species"] = {
            "n_heldout_species": len(unseen_recs),
            "remaining_db_size": len(records) - len(heldout_ids),
            "same_genus_in_top1_count": int(per_q_hit1.sum()),
            "same_genus_in_top5_count": int(per_q_hit5.sum()),
            "mean_top1_distance": round(float(df_sc4[df_sc4["rank"] == 1]["distance"].mean()), 4),
            "mean_top5_distance": round(float(df_sc4["distance"].mean()), 4),
        }
        print(
            f"  -> Held-out {len(unseen_recs)} loài trên 490 ứng viên | "
            f"Cùng chi ở Top-1: {summary['scenario4_unseen_species']['same_genus_in_top1_count']}/{len(unseen_recs)} | "
            f"Cùng chi trong Top-5: {summary['scenario4_unseen_species']['same_genus_in_top5_count']}/{len(unseen_recs)}"
        )

        # Vẽ Fig 04: So sánh Spectrogram (2 cặp Truy vấn Unseen vs Top-1 trả về)
        fig, axes = plt.subplots(2, 2, figsize=(13.0, 7.2))
        for row_idx, (q_rec, hit1) in enumerate(spec_pairs[:2]):
            for col_idx, (p_path, title_txt) in enumerate(
                [
                    (q_rec["local_file_path"], f"Truy vấn (ẩn khỏi DB): {q_rec['vietnamese_name']} ({q_rec['scientific_name']})"),
                    (
                        hit1.local_file_path,
                        f"Top-1 trả về (d={hit1.distance_value:.3f}, S={hit1.similarity_score*100:.1f}%): "
                        f"{hit1.vietnamese_name} ({hit1.scientific_name})",
                    ),
                ]
            ):
                ax = axes[row_idx, col_idx]
                x_a, sr_a, _ = bf.read_audio(p_path)
                x48_a = bf.preprocess(x_a, sr_a)
                # Lấy tối đa 15 giây đầu để nhìn rõ cấu trúc âm tiết
                x_show = x48_a[: min(len(x48_a), 15 * bf.SR)]
                f_s, t_s, Sxx = signal.spectrogram(
                    x_show, fs=bf.SR, window="hann", nperseg=bf.N_FFT, noverlap=bf.N_FFT - bf.HOP,
                    scaling="spectrum", mode="magnitude",
                )
                f_m = f_s <= bf.FMAX
                S_db = 20.0 * np.log10(np.maximum(Sxx[f_m, :], 1e-10))
                vmax = float(np.max(S_db))
                ax.pcolormesh(t_s, f_s[f_m] / 1000.0, S_db, shading="auto", cmap="magma", vmin=vmax - 75, vmax=vmax)
                ax.set_title(title_txt, fontsize=9.2)
                ax.set_ylabel("Tần số (kHz)")
                ax.set_xlabel("Thời gian (giây)")
                ax.set_ylim(0, 10)
        fig.suptitle("Đối chiếu Spectrogram (0–10 kHz): Truy vấn loài chưa có trong CSDL vs Top-1 tương đồng nhất", fontsize=11.5)
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "fig_04_unseen_spectrogram_compare.png", dpi=170)
        plt.close(fig)

        # =====================================================================
        # 5. KỊCH BẢN 5: TRƯỜNG HỢP BIÊN & XỬ LÝ LỖI
        # =====================================================================
        print("[5/5] Chạy Kịch bản 5 (Trường hợp biên & xử lý lỗi)...")
        sc5_rows = []
        with tempfile.TemporaryDirectory(prefix="bird_edge_") as tmpdir:
            td = Path(tmpdir)
            # 5a. File sai định dạng (nội dung văn bản đặt đuôi .wav)
            bad_fmt = td / "fake_audio.wav"
            bad_fmt.write_text("Day khong phai file am thanh", encoding="utf-8")
            # 5b. File rỗng 0 byte
            empty_f = td / "empty.wav"
            empty_f.write_bytes(b"")
            # 5c. File siêu ngắn 0.1s
            short_f = td / "short_0.1s.wav"
            t_short = np.linspace(0, 0.1, int(0.1 * bf.SR), endpoint=False)
            _write_wav_float32(short_f, 0.3 * np.sin(2 * np.pi * 3000 * t_short), sr=bf.SR)
            # 5d. File toàn khoảng lặng (silence 3s)
            silent_f = td / "silence_3s.wav"
            _write_wav_float32(silent_f, np.zeros(3 * bf.SR, dtype=np.float32), sr=bf.SR)
            # 5e. File không tồn tại
            missing_f = td / "khong_ton_tai.mp3"

            edge_cases = [
                ("E1_missing_file", "Tệp không tồn tại", missing_f),
                ("E2_empty_file", "Tệp rỗng (0 byte)", empty_f),
                ("E3_invalid_format", "Tệp sai định dạng (text giả .wav)", bad_fmt),
                ("E4_very_short_0.1s", "Tệp rất ngắn (0.1 giây, sóng sin 3 kHz)", short_f),
                ("E5_pure_silence_3s", "Tệp im lặng hoàn toàn (3 giây)", silent_f),
            ]
            for code_e, desc_e, p_e in edge_cases:
                try:
                    resp_e = engine.search_file(p_e, top_k=5, metric="balanced_euclidean", save_to_db=False)
                    sc5_rows.append(
                        {
                            "case_id": code_e,
                            "description": desc_e,
                            "status": "HANDLED_WITH_WARNING" if resp_e.warnings else "OK",
                            "top1_result": f"{resp_e.hits[0].vietnamese_name} (d={resp_e.hits[0].distance_value:.3f})",
                            "message": " | ".join(resp_e.warnings) if resp_e.warnings else "Trả về Top-5 bình thường",
                        }
                    )
                except Exception as exc:
                    sc5_rows.append(
                        {
                            "case_id": code_e,
                            "description": desc_e,
                            "status": "REJECTED_SAFELY",
                            "top1_result": "-",
                            "message": f"{type(exc).__name__}: {exc}",
                        }
                    )
        df_sc5 = pd.DataFrame(sc5_rows)
        df_sc5.to_csv(RESULTS_DIR / "scenario5_edge_cases.csv", index=False, encoding="utf-8-sig")
        summary["scenario5_edge_cases"] = sc5_rows
        for row in sc5_rows:
            print(f"  -> {row['case_id']:<20} | {row['status']:<20} | {row['message']}")

        # Vẽ Fig 05: Phân bố độ trễ trích xuất đặc trưng vs tìm kiếm 500 vector
        df_lat = pd.DataFrame(latency_points)
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.4))
        ax1.scatter(df_lat["duration_s"], df_lat["extract_ms"], alpha=0.75, color="#2563eb", edgecolors="white", s=45)
        # Hồi quy tuyến tính nhẹ để thấy xu hướng
        if len(df_lat) >= 2:
            coef = np.polyfit(df_lat["duration_s"], df_lat["extract_ms"], 1)
            xs = np.linspace(df_lat["duration_s"].min(), df_lat["duration_s"].max(), 50)
            sign_b = "+" if coef[1] >= 0 else "-"
            ax1.plot(xs, np.polyval(coef, xs), color="#ef4444", linestyle="--", linewidth=1.4,
                     label=f"Xu hướng: {coef[0]:.1f} ms/s {sign_b} {abs(coef[1]):.1f} ms")
            ax1.legend(fontsize=8.5)
        ax1.set_title("Thời gian trích xuất đặc trưng (66D→62D) theo thời lượng tệp", fontsize=10.2)
        ax1.set_xlabel("Thời lượng âm thanh (giây)")
        ax1.set_ylabel("Thời gian trích xuất (ms)")
        ax1.grid(alpha=0.25)

        ax2.boxplot(
            [df_lat["extract_ms"], df_lat["search_ms"]],
            tick_labels=["Trích xuất 66D→62D\n(ms)", "So khớp 500 vector\n(ms)"],
            patch_artist=True,
            boxprops=dict(facecolor="#bfdbfe", color="#1d4ed8"),
            medianprops=dict(color="#dc2626", linewidth=2),
        )
        ax2.set_yscale("log")
        ax2.set_ylabel("Thời gian (ms, thang log)")
        ax2.set_title("So sánh độ trễ: Trích xuất đặc trưng vs Tìm kiếm Top-5", fontsize=10.2)
        ax2.grid(axis="y", alpha=0.25)
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "fig_05_latency_profile.png", dpi=170)
        plt.close(fig)

        summary["latency_stats"] = {
            "n_runs": len(df_lat),
            "extract_ms_mean": round(float(df_lat["extract_ms"].mean()), 2),
            "extract_ms_median": round(float(df_lat["extract_ms"].median()), 2),
            "extract_ms_max": round(float(df_lat["extract_ms"].max()), 2),
            "search_ms_mean": round(float(df_lat["search_ms"].mean()), 4),
            "search_ms_median": round(float(df_lat["search_ms"].median()), 4),
            "search_ms_max": round(float(df_lat["search_ms"].max()), 4),
        }

    (RESULTS_DIR / "experiment_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nHoàn tất toàn bộ 5 kịch bản thực nghiệm! Kết quả & biểu đồ lưu tại: {RESULTS_DIR}")
    return summary


if __name__ == "__main__":
    _ensure_utf8()
    run_all_experiments()
