"""
verify_integration.py - Kiểm thử tích hợp đầu-cuối IV-08 (Người 1 + Người 2 + Người 3).

Kiểm tra các điều kiện bắt buộc trước khi chạy thực nghiệm và demo:
1. Toàn vẹn CSDL: đúng 500 vector search 62D & 500 vector storage 66D, không có NaN/Inf.
2. Tham số chuẩn hóa trong bảng feature_norm_params khớp 100% với vector_reference/norm_params.json.
3. Ánh xạ đường dẫn: đủ 500/500 tệp âm thanh tồn tại cục bộ trong BirdDataset600.
4. Tính nhất quán công thức khoảng cách: hàm vectorized khớp tuyệt đối với birdfeat.distance() (sai số < 1e-14).
5. Không lệch cấu hình trích xuất: trích lại vector từ các tệp .wav và .mp3 mẫu trong DB,
   đối chiếu trực tiếp với vector đã lưu trong feature_vectors (kiểm tra sai số và Top-1 self-match).
6. Kiểm tra ghi & đọc lại lịch sử trong bảng search_sessions và search_results.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

CODE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

import birdfeat as bf  # noqa: E402
from db import BirdSoundDB, DBConfig, DEFAULT_NORM_JSON  # noqa: E402
from search_engine import BirdSearchEngine, compute_distances_vectorized  # noqa: E402


def _ensure_utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


def run_verification(backend: str = "auto", n_wav: int = 5, n_mp3: int = 5) -> dict:
    report = {"checks": [], "samples": [], "passed": True}

    def record(name: str, ok: bool, detail: str):
        report["checks"].append({"check": name, "passed": ok, "detail": detail})
        if not ok:
            report["passed"] = False
        icon = "PASS" if ok else "FAIL"
        print(f"[{icon}] {name}: {detail}")

    cfg = DBConfig(backend=backend)
    with BirdSoundDB(cfg) as db:
        print(f"CSDL kiểm tra: {db.connection_note}")
        search_cnt = db.count_search_vectors()
        record("1. Số lượng vector search 62D trong DB", search_cnt == 500, f"{search_cnt}/500 vector")

        search_rows = db.fetch_search_vectors()
        storage_rows = db.fetch_storage_vectors()
        record("2. Số lượng vector storage 66D trong DB", len(storage_rows) == 500, f"{len(storage_rows)}/500 vector")

        mat62 = np.array([r["vector"] for r in search_rows], dtype=np.float64)
        mat66 = np.array([r["vector"] for r in storage_rows], dtype=np.float64)
        finite_ok = bool(np.all(np.isfinite(mat62)) and np.all(np.isfinite(mat66)))
        record("3. Không có giá trị NaN/Inf", finite_ok, f"shape62={mat62.shape}, shape66={mat66.shape}")

        # So sánh feature_norm_params trong DB với norm_params.json
        db_norm = db.fetch_norm_params(1)
        json_norm = json.loads(DEFAULT_NORM_JSON.read_text(encoding="utf-8"))
        med_diff = float(np.max(np.abs(np.array(db_norm["median"]) - np.array(json_norm["median"]))))
        iqr_diff = float(np.max(np.abs(np.array(db_norm["iqr"]) - np.array(json_norm["iqr"]))))
        record(
            "4. Khớp feature_norm_params giữa DB và norm_params.json",
            med_diff < 1e-12 and iqr_diff < 1e-12,
            f"max|Δmedian|={med_diff:.2e}, max|Δiqr|={iqr_diff:.2e}, n_ref={db_norm['n_ref']}",
        )

        # Kiểm tra ánh xạ file audio cục bộ
        missing_files = [r["file_name"] for r in search_rows if not r["local_file_path"]]
        record(
            "5. Ánh xạ tệp âm thanh vào thư mục BirdDataset600",
            len(missing_files) == 0,
            f"tìm thấy {len(search_rows) - len(missing_files)}/{len(search_rows)} tệp"
            + (f" (thiếu: {missing_files[:3]})" if missing_files else ""),
        )

        # Kiểm tra tính tương đương công thức khoảng cách vectorized vs birdfeat.distance
        q_test = mat62[0]
        d_vec = compute_distances_vectorized(q_test, mat62, metric="balanced_euclidean")
        d_ref = np.array([bf.distance(q_test, row) for row in mat62], dtype=np.float64)
        max_d_err = float(np.max(np.abs(d_vec - d_ref)))
        record(
            "6. Khớp hàm khoảng cách vectorized với birdfeat.distance()",
            max_d_err < 1e-14,
            f"max|Δd|={max_d_err:.2e}",
        )

        # Kiểm tra trích xuất lại thực tế WAV và MP3 đối chiếu trực tiếp với vector trong DB
        storage_by_rec = {int(r["recording_id"]): np.array(r["vector"], dtype=np.float64) for r in storage_rows}
        search_by_rec = {int(r["recording_id"]): np.array(r["vector"], dtype=np.float64) for r in search_rows}

        wav_rows = [r for r in search_rows if r["local_file_path"] and bf.sniff_format(r["local_file_path"]) == "wav"][:n_wav]
        mp3_rows = [r for r in search_rows if r["local_file_path"] and bf.sniff_format(r["local_file_path"]) == "mp3"][:n_mp3]

        engine = BirdSearchEngine(db=db)
        all_top1_ok = True
        max_wav_dist = 0.0
        max_mp3_dist = 0.0

        print("\n--- Đối chiếu trích xuất trực tiếp với vector lưu trong CSDL ---")
        print(f"{'RecID':<6} {'Định dạng':<10} {'Top1 khớp':<10} {'d(trích, DB)':>13} {'max|Δ62D|':>12} {'Tên tệp'}")
        print("-" * 105)
        for r in wav_rows + mp3_rows:
            rec_id = int(r["recording_id"])
            real_fmt = bf.sniff_format(r["local_file_path"])
            resp = engine.search_file(r["local_file_path"], top_k=5, metric="balanced_euclidean", save_to_db=False)
            stored62 = search_by_rec[rec_id]
            stored66 = storage_by_rec[rec_id]
            dist_self = bf.distance(resp.v62_search, stored62)
            max_diff62 = float(np.max(np.abs(resp.v62_search - stored62)))
            max_diff66 = float(np.max(np.abs(resp.v66_raw - stored66)))
            top1_match = (resp.hits[0].recording_id == rec_id)
            if not top1_match:
                all_top1_ok = False
            if real_fmt == "wav":
                max_wav_dist = max(max_wav_dist, dist_self)
            else:
                max_mp3_dist = max(max_mp3_dist, dist_self)

            report["samples"].append(
                {
                    "recording_id": rec_id,
                    "file_name": r["file_name"],
                    "sniff_format": real_fmt,
                    "top1_recording_id": resp.hits[0].recording_id,
                    "top1_match": top1_match,
                    "dist_to_stored_62": dist_self,
                    "max_abs_diff_62": max_diff62,
                    "max_abs_diff_66": max_diff66,
                    "extract_ms": round(resp.extract_ms, 2),
                    "search_ms": round(resp.search_ms, 3),
                }
            )
            print(
                f"{rec_id:<6} {real_fmt.upper():<10} {('YES' if top1_match else 'NO'):<10} "
                f"{dist_self:>13.6e} {max_diff62:>12.6e} {r['file_name']}"
            )

        record(
            "7. Khớp cấu hình trích xuất WAV với DB",
            max_wav_dist < 1e-9,
            f"max d(WAV, DB)={max_wav_dist:.3e}",
        )
        record(
            "8. Khớp cấu hình trích xuất MP3 với DB",
            all_top1_ok and max_mp3_dist < 0.05,
            f"max d(MP3, DB)={max_mp3_dist:.3e}, Top1 self-match={'100%' if all_top1_ok else 'FAIL'}",
        )

        # Kiểm tra ghi & đọc lại search_sessions / search_results
        sample_path = wav_rows[0]["local_file_path"]
        resp_saved = engine.search_file(sample_path, top_k=5, metric="balanced_euclidean", save_to_db=True)
        loaded_rows = db.fetch_session_results(resp_saved.session_id)
        db_roundtrip_ok = (
            resp_saved.session_id is not None
            and len(loaded_rows) == 5
            and int(loaded_rows[0]["recording_id"]) == int(wav_rows[0]["recording_id"])
        )
        record(
            "9. Ghi & đọc lại lịch sử (search_sessions & search_results)",
            db_roundtrip_ok,
            f"session_id={resp_saved.session_id}, số dòng đọc lại={len(loaded_rows)}",
        )

    out_dir = PROJECT_ROOT / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "integration_check_iv08.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nĐã lưu báo cáo kiểm thử tích hợp tại: {out_path}")
    print(f"TỔNG KẾT IV-08: {'ĐẠT (ALL PASS)' if report['passed'] else 'CÓ HẠNG MỤC CẦN XỬ LÝ'}")
    return report


def main():
    _ensure_utf8()
    ap = argparse.ArgumentParser(description="Kiểm thử tích hợp đầu-cuối IV-08")
    ap.add_argument("--backend", choices=["auto", "mysql", "sqlite"], default="auto")
    ap.add_argument("--n-wav", type=int, default=5)
    ap.add_argument("--n-mp3", type=int, default=5)
    args = ap.parse_args()
    run_verification(backend=args.backend, n_wav=args.n_wav, n_mp3=args.n_mp3)


if __name__ == "__main__":
    main()
