"""
search_engine.py - Lõi hệ thống tìm kiếm tiếng chim tương đồng Top-K (Phần IV - Người 3).

Đảm bảo nhất quán 100% với quy trình trích xuất và chuẩn hóa của Người 2 (birdfeat-1.1):
  File truy vấn (.wav/.mp3)
    -> birdfeat.read_audio() + birdfeat.preprocess()  (Mono, 48 kHz, bỏ DC)
    -> birdfeat.extract_vector66()                    (Vector lưu trữ 66 chiều)
    -> birdfeat.to_compare62(..., norm_params)        (log10 + Median/IQR + clip ±5, bỏ 4 chiều năng lượng -> 62 chiều)
    -> Tính khoảng cách với 500 vector search 62D từ CSDL bird_sound_db_v2
    -> Xếp hạng tăng dần theo khoảng cách (giảm dần theo điểm tương đồng) -> Top-K
    -> Lưu lịch sử vào search_sessions & search_results
"""

from __future__ import annotations

import math
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

import birdfeat as bf  # noqa: E402
from db import BirdSoundDB, DBConfig  # noqa: E402


SUPPORTED_METRICS = ("balanced_euclidean", "euclidean", "cosine")

METRIC_LABELS = {
    "balanced_euclidean": "Euclid cân bằng 3 nhóm (Mặc định - birdfeat)",
    "euclidean": "Euclid thuần 62 chiều (Unweighted L2)",
    "cosine": "Khoảng cách Cosine (1 - cos)",
}

GROUP_LABELS = {
    1: "G1: Miền thời gian (ZCR, 2 chiều)",
    2: "G2: Đặc trưng phổ (22 chiều)",
    3: "G3: Âm sắc MFCC C1–C19 (38 chiều)",
}

G1_MASK = np.array([bf.GROUP_OF[n] == 1 for n in bf.COMPARE_NAMES], dtype=bool)
G2_MASK = np.array([bf.GROUP_OF[n] == 2 for n in bf.COMPARE_NAMES], dtype=bool)
G3_MASK = np.array([bf.GROUP_OF[n] == 3 for n in bf.COMPARE_NAMES], dtype=bool)
assert int(G1_MASK.sum()) == 2 and int(G2_MASK.sum()) == 22 and int(G3_MASK.sum()) == 38


@dataclass
class SearchHit:
    rank: int
    recording_id: int
    asset_id: int
    feature_vector_id: int
    species_id: int
    vietnamese_name: str
    scientific_name: str
    english_name: Optional[str]
    genus: str
    file_name: str
    db_file_path: str
    local_file_path: Optional[str]
    file_format: Optional[str]
    duration_seconds: Optional[float]
    distance_value: float
    similarity_score: float
    d_g1_zcr: float
    d_g2_spectral: float
    d_g3_mfcc: float
    pct_g1: float
    pct_g2: float
    pct_g3: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rank": self.rank,
            "recording_id": self.recording_id,
            "asset_id": self.asset_id,
            "feature_vector_id": self.feature_vector_id,
            "species_id": self.species_id,
            "vietnamese_name": self.vietnamese_name,
            "scientific_name": self.scientific_name,
            "english_name": self.english_name,
            "genus": self.genus,
            "file_name": self.file_name,
            "db_file_path": self.db_file_path,
            "local_file_path": self.local_file_path,
            "file_format": self.file_format,
            "duration_seconds": self.duration_seconds,
            "distance_value": self.distance_value,
            "similarity_score": self.similarity_score,
            "d_g1_zcr": self.d_g1_zcr,
            "d_g2_spectral": self.d_g2_spectral,
            "d_g3_mfcc": self.d_g3_mfcc,
            "pct_g1": self.pct_g1,
            "pct_g2": self.pct_g2,
            "pct_g3": self.pct_g3,
        }


@dataclass
class SearchResponse:
    query_file_path: str
    query_meta: Dict[str, Any]
    query_sha256: str
    query_asset_id: Optional[int]
    metric: str
    top_k: int
    candidate_count: int
    v66_raw: np.ndarray
    v62_search: np.ndarray
    clipped_dims: List[str]
    hits: List[SearchHit]
    extract_ms: float
    search_ms: float
    total_ms: float
    session_id: Optional[int] = None
    backend: str = ""
    warnings: List[str] = field(default_factory=list)
    x48: Optional[np.ndarray] = None


def distance_to_similarity(distance: float, metric: str = "balanced_euclidean") -> float:
    """Quy đổi khoảng cách về điểm tương đồng trong [0, 1] (giảm dần khi khoảng cách tăng)."""
    d = max(0.0, float(distance))
    if metric == "cosine":
        return float(max(0.0, min(1.0, 1.0 - d)))
    return float(1.0 / (1.0 + d))


def compute_group_breakdown(q62: np.ndarray, db62: np.ndarray) -> Tuple[float, float, float, float, float, float]:
    """Tính khoảng cách RMS từng nhóm (G1 ZCR, G2 Phổ, G3 MFCC) và tỷ lệ đóng góp vào d^2."""
    diff2 = (q62 - db62) ** 2
    m1 = float(diff2[G1_MASK].mean())
    m2 = float(diff2[G2_MASK].mean())
    m3 = float(diff2[G3_MASK].mean())
    tot = m1 + m2 + m3
    if tot <= 1e-18:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    return (
        math.sqrt(m1),
        math.sqrt(m2),
        math.sqrt(m3),
        100.0 * m1 / tot,
        100.0 * m2 / tot,
        100.0 * m3 / tot,
    )


def compute_distances_vectorized(
    q62: np.ndarray,
    matrix62: np.ndarray,
    metric: str = "balanced_euclidean",
) -> np.ndarray:
    """Tính khoảng cách giữa 1 vector truy vấn 62D và ma trận (N, 62) trong CSDL."""
    if metric not in SUPPORTED_METRICS:
        raise ValueError(f"Độ đo không hợp lệ: {metric}. Chọn một trong {SUPPORTED_METRICS}.")

    q = np.asarray(q62, dtype=np.float64).reshape(1, 62)
    M = np.asarray(matrix62, dtype=np.float64)

    if metric == "balanced_euclidean":
        diff2 = (M - q) ** 2
        g1 = diff2[:, G1_MASK].mean(axis=1)
        g2 = diff2[:, G2_MASK].mean(axis=1)
        g3 = diff2[:, G3_MASK].mean(axis=1)
        return np.sqrt((g1 + g2 + g3) / 3.0)

    if metric == "euclidean":
        return np.linalg.norm(M - q, axis=1)

    # cosine distance = 1 - cosine_similarity
    q_norm = float(np.linalg.norm(q))
    m_norms = np.linalg.norm(M, axis=1)
    denom = np.maximum(m_norms * q_norm, 1e-12)
    cos_sim = (M @ q[0]) / denom
    cos_sim = np.clip(cos_sim, -1.0, 1.0)
    return 1.0 - cos_sim


class BirdSearchEngine:
    """Engine tìm kiếm tiếng chim tương đồng kết nối trực tiếp CSDL bird_sound_db_v2."""

    def __init__(self, db: Optional[BirdSoundDB] = None, db_config: Optional[DBConfig] = None):
        self._owns_db = db is None
        self.db = db if db is not None else BirdSoundDB(db_config)
        self.norm_params: Dict[str, Any] = {}
        self.records: List[Dict[str, Any]] = []
        self.matrix62: np.ndarray = np.empty((0, 62), dtype=np.float64)
        self.reload_index()

    def close(self):
        if self._owns_db and self.db is not None:
            self.db.close()

    def __enter__(self) -> "BirdSearchEngine":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def reload_index(self) -> int:
        """Tải lại toàn bộ vector search 62D và tham số chuẩn hóa từ CSDL."""
        self.norm_params = self.db.fetch_norm_params(schema_id=1)
        self.records = self.db.fetch_search_vectors()
        if not self.records:
            raise RuntimeError("Không có vector tìm kiếm nào trong CSDL (cần 500 vector 62 chiều).")
        mat = np.array([r["vector"] for r in self.records], dtype=np.float64)
        if mat.ndim != 2 or mat.shape[1] != 62:
            raise RuntimeError(f"Kích thước ma trận vector không hợp lệ: {mat.shape}, kỳ vọng (N, 62).")
        if not np.all(np.isfinite(mat)):
            raise RuntimeError("Phát hiện giá trị NaN/Inf trong vector tìm kiếm của CSDL.")
        self.matrix62 = mat
        return len(self.records)

    def extract_query_features(
        self, audio_path: str | Path, return_audio: bool = False
    ) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any], List[str], List[str], Optional[np.ndarray]]:
        """Đọc file âm thanh, tiền xử lý, trích vector 66D và chuẩn hóa thành vector 62D."""
        p = Path(audio_path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"Không tìm thấy tệp âm thanh truy vấn: {p}")
        if p.stat().st_size == 0:
            raise ValueError(f"Tệp âm thanh rỗng (0 byte): {p.name}")

        x, sr, fmt = bf.read_audio(str(p))
        if len(x) == 0:
            raise ValueError(f"Tệp âm thanh không chứa mẫu tín hiệu nào: {p.name}")

        duration_s = round(len(x) / sr, 3)
        warnings_list: List[str] = []
        if duration_s < 0.5:
            warnings_list.append(
                f"Tệp âm thanh rất ngắn ({duration_s:.3f}s < 0.5s); kết quả thống kê mean/std có thể kém ổn định."
            )

        x48 = bf.preprocess(x, sr)
        rms_total = float(np.sqrt(np.mean(x48 ** 2)))
        if rms_total < 1e-6:
            warnings_list.append(
                "Tín hiệu gần như im lặng hoàn toàn (RMS < 1e-6); kết quả tìm kiếm có thể không có ý nghĩa."
            )

        v66 = bf.extract_vector66(x48)
        v62 = bf.to_compare62(v66, self.norm_params)[0]

        clip_val = float(self.norm_params.get("clip", bf.CLIP))
        clipped_dims = [
            name for name, val in zip(bf.COMPARE_NAMES, v62) if abs(float(val)) >= clip_val - 1e-9
        ]

        meta = {
            "format": fmt,
            "src_sr": int(sr),
            "channels": int(x.shape[1]),
            "duration_s": duration_s,
            "n_samples_48k": int(len(x48)),
            "rms_total": rms_total,
            "file_size_bytes": int(p.stat().st_size),
        }
        return v66, v62, meta, clipped_dims, warnings_list, (x48 if return_audio else None)

    def build_intermediate_table(self, v66: np.ndarray, v62: np.ndarray) -> List[Dict[str, Any]]:
        """Tạo bảng kết quả trung gian đầy đủ 66 chiều (raw -> log10 -> Median/IQR -> clip -> 62D) cho yêu cầu 4b."""
        v66 = np.asarray(v66, dtype=np.float64)
        v66_log = bf._g(v66.reshape(1, -1))[0]
        med = np.asarray(self.norm_params["median"], dtype=np.float64)
        iqr = np.asarray(self.norm_params["iqr"], dtype=np.float64)
        log_set = set(self.norm_params.get("log10_dims", bf.LOG_DIMS))
        drop_set = set(bf.DROP_FOR_COMPARE)
        clip_val = float(self.norm_params.get("clip", bf.CLIP))
        iqr_min = float(self.norm_params.get("iqr_min", bf.IQR_MIN))

        rows: List[Dict[str, Any]] = []
        v62_map = dict(zip(bf.COMPARE_NAMES, v62))
        for idx, name in enumerate(bf.NAMES):
            is_log = name in log_set
            raw_val = float(v66[idx])
            log_val = float(v66_log[idx])
            m_val = float(med[idx])
            q_val = float(iqr[idx])
            z_raw = (log_val - m_val) / q_val if q_val > iqr_min else 0.0
            in_search = name not in drop_set
            z_final = float(v62_map[name]) if in_search else float(np.clip(z_raw, -clip_val, clip_val))
            clipped = abs(z_raw) > clip_val

            if name.startswith("RMS"):
                grp = "Loại khỏi search (Năng lượng)"
            elif name.startswith("MFCC_C0"):
                grp = "Loại khỏi search (Năng lượng phổ)"
            elif name.startswith("ZCR"):
                grp = "G1: ZCR"
            elif name.startswith("MFCC"):
                grp = "G3: MFCC C1–C19"
            else:
                grp = "G2: Đặc trưng phổ"

            rows.append(
                {
                    "dim_66": idx + 1,
                    "feature_name": name,
                    "group": grp,
                    "raw_66": raw_val,
                    "log10_applied": is_log,
                    "after_log10": log_val,
                    "ref_median": m_val,
                    "ref_iqr": q_val,
                    "z_before_clip": float(z_raw),
                    "z_after_clip": z_final,
                    "clipped": clipped,
                    "included_in_62": in_search,
                }
            )
        return rows

    def search_vector(
        self,
        q62: np.ndarray,
        top_k: int = 5,
        metric: str = "balanced_euclidean",
        exclude_recording_ids: Optional[Iterable[int]] = None,
    ) -> Tuple[List[SearchHit], float, int]:
        """Tìm Top-K bản ghi gần nhất từ vector 62 chiều đã chuẩn hóa."""
        t0 = time.perf_counter()
        exclude_set: Set[int] = set(int(x) for x in exclude_recording_ids) if exclude_recording_ids else set()

        dists = compute_distances_vectorized(q62, self.matrix62, metric=metric)
        if exclude_set:
            mask = np.array([int(r["recording_id"]) not in exclude_set for r in self.records], dtype=bool)
            valid_indices = np.where(mask)[0]
        else:
            valid_indices = np.arange(len(self.records))

        if len(valid_indices) == 0:
            return [], (time.perf_counter() - t0) * 1000.0, 0

        k = max(1, min(int(top_k), len(valid_indices)))
        valid_dists = dists[valid_indices]
        rec_ids = np.array([int(self.records[i]["recording_id"]) for i in valid_indices])
        order = np.lexsort((rec_ids, valid_dists))[:k]
        top_indices = valid_indices[order]

        hits: List[SearchHit] = []
        for rank_idx, idx in enumerate(top_indices, start=1):
            rec = self.records[int(idx)]
            d_val = float(dists[int(idx)])
            sim_val = distance_to_similarity(d_val, metric=metric)
            d1, d2, d3, p1, p2, p3 = compute_group_breakdown(q62, self.matrix62[int(idx)])
            hits.append(
                SearchHit(
                    rank=rank_idx,
                    recording_id=int(rec["recording_id"]),
                    asset_id=int(rec["asset_id"]),
                    feature_vector_id=int(rec["feature_vector_id"]),
                    species_id=int(rec["species_id"]),
                    vietnamese_name=str(rec["vietnamese_name"]),
                    scientific_name=str(rec["scientific_name"]),
                    english_name=rec.get("english_name"),
                    genus=str(rec.get("genus", "")),
                    file_name=str(rec["file_name"]),
                    db_file_path=str(rec["file_path"]),
                    local_file_path=rec.get("local_file_path"),
                    file_format=rec.get("file_format"),
                    duration_seconds=(
                        float(rec["duration_seconds"]) if rec.get("duration_seconds") is not None else None
                    ),
                    distance_value=d_val,
                    similarity_score=sim_val,
                    d_g1_zcr=d1,
                    d_g2_spectral=d2,
                    d_g3_mfcc=d3,
                    pct_g1=p1,
                    pct_g2=p2,
                    pct_g3=p3,
                )
            )

        search_ms = (time.perf_counter() - t0) * 1000.0
        return hits, search_ms, int(len(valid_indices))

    def search_file(
        self,
        audio_path: str | Path,
        top_k: int = 5,
        metric: str = "balanced_euclidean",
        save_to_db: bool = True,
        exclude_recording_ids: Optional[Iterable[int]] = None,
        return_audio: bool = False,
        display_query_path: Optional[str] = None,
    ) -> SearchResponse:
        """Quy trình tìm kiếm đầy đủ từ 1 file âm thanh đầu vào -> Top-K kết quả."""
        t_start = time.perf_counter()
        p = Path(audio_path)

        t_ext0 = time.perf_counter()
        v66, v62, meta, clipped_dims, warnings_list, x48 = self.extract_query_features(
            p, return_audio=return_audio
        )
        extract_ms = (time.perf_counter() - t_ext0) * 1000.0

        sha256_hex = bf.sha256_file(str(p))
        matched_asset_id = self.db.find_asset_by_sha256(sha256_hex)

        hits, search_ms, candidate_count = self.search_vector(
            v62,
            top_k=top_k,
            metric=metric,
            exclude_recording_ids=exclude_recording_ids,
        )
        total_ms = (time.perf_counter() - t_start) * 1000.0

        stored_path = display_query_path if display_query_path else str(p)
        session_id: Optional[int] = None
        if save_to_db:
            session_id = self.db.save_search_session(
                query_file_path=stored_path,
                query_vector_62=v62.tolist(),
                results=[h.to_dict() for h in hits],
                distance_metric=metric,
                top_k=top_k,
                duration_ms=int(round(total_ms)),
                query_asset_id=matched_asset_id,
                schema_id=1,
                search_status="completed",
            )

        return SearchResponse(
            query_file_path=stored_path,
            query_meta=meta,
            query_sha256=sha256_hex,
            query_asset_id=matched_asset_id,
            metric=metric,
            top_k=top_k,
            candidate_count=candidate_count,
            v66_raw=v66,
            v62_search=v62,
            clipped_dims=clipped_dims,
            hits=hits,
            extract_ms=extract_ms,
            search_ms=search_ms,
            total_ms=total_ms,
            session_id=session_id,
            backend=self.db.active_backend or "",
            warnings=warnings_list,
            x48=x48,
        )
