"""
search_cli.py - Công cụ dòng lệnh (CLI) tìm kiếm tiếng chim Top-K và quản lý lịch sử (Phần IV - Người 3).

Ví dụ sử dụng:
  python code/search_cli.py --status
  python code/search_cli.py "BirdDataset600/002_Dẽ mỏ rộng (Calidris_falcinellus)/002_Dẽ mỏ rộng (Calidris_falcinellus).wav"
  python code/search_cli.py query.mp3 --top-k 5 --metric balanced_euclidean --show-intermediate
  python code/search_cli.py --history 10
  python code/search_cli.py --session-id 1
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from db import BirdSoundDB, DBConfig, build_sqlite_mirror  # noqa: E402
from search_engine import BirdSearchEngine, METRIC_LABELS, SUPPORTED_METRICS  # noqa: E402


def _ensure_utf8_console():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def build_db_config(args: argparse.Namespace) -> DBConfig:
    cfg = DBConfig(backend=args.backend)
    if args.host:
        cfg.host = args.host
    if args.port:
        cfg.port = args.port
    if args.user:
        cfg.user = args.user
    if args.password is not None:
        cfg.password = args.password
    if args.database:
        cfg.database = args.database
    return cfg


def print_search_result(engine: BirdSearchEngine, resp, show_intermediate: bool = False):
    print("=" * 96)
    print("KẾT QUẢ TÌM KIẾM TIẾNG CHIM TƯƠNG ĐỒNG")
    print("=" * 96)
    print(f"Tệp truy vấn   : {resp.query_file_path}")
    print(
        f"Thông số audio : định dạng={resp.query_meta['format'].upper()} | "
        f"SR={resp.query_meta['src_sr']} Hz | kênh={resp.query_meta['channels']} | "
        f"thời lượng={resp.query_meta['duration_s']:.3f}s"
    )
    print(f"CSDL sử dụng   : {engine.db.connection_note} ({resp.candidate_count} vector ứng viên)")
    print(f"Độ đo          : {METRIC_LABELS.get(resp.metric, resp.metric)}")
    print(
        f"Thời gian chạy : trích xuất={resp.extract_ms:.1f} ms | "
        f"tìm kiếm={resp.search_ms:.2f} ms | tổng={resp.total_ms:.1f} ms"
    )
    if resp.query_asset_id is not None:
        print(f"Khớp SHA-256   : Trùng nội dung byte với asset_id={resp.query_asset_id} trong CSDL")
    if resp.session_id is not None:
        print(f"Đã lưu phiên   : session_id={resp.session_id} (bảng search_sessions & search_results)")
    if resp.clipped_dims:
        print(f"Chiều bị chặn ±5: {', '.join(resp.clipped_dims)}")
    for w in resp.warnings:
        print(f"[CẢNH BÁO] {w}")

    if show_intermediate:
        print("\n--- KẾT QUẢ TRUNG GIAN (14 chiều tiêu biểu từ 66D -> 62D) ---")
        table = engine.build_intermediate_table(resp.v66_raw, resp.v62_search)
        sample_names = {
            "RMS_mean",
            "RMS_std",
            "ZCR_mean",
            "ZCR_std",
            "Centroid_mean",
            "Centroid_std",
            "Bandwidth_mean",
            "Rolloff_mean",
            "Flatness_mean",
            "Contrast_B4_mean",
            "MFCC_C0_mean",
            "MFCC_C1_mean",
            "MFCC_C2_mean",
            "MFCC_C3_mean",
        }
        print(f"{'Đặc trưng':<18} {'Thô (66D)':>12} {'Sau log10':>12} {'Median':>10} {'IQR':>10} {'Z (62D)':>10} {'Trạng thái'}")
        print("-" * 96)
        for r in table:
            if r["feature_name"] not in sample_names:
                continue
            status = "Dùng (62D)" if r["included_in_62"] else "Loại (năng lượng)"
            if r["clipped"] and r["included_in_62"]:
                status += " [CLIP ±5]"
            print(
                f"{r['feature_name']:<18} {r['raw_66']:>12.5g} {r['after_log10']:>12.5g} "
                f"{r['ref_median']:>10.4g} {r['ref_iqr']:>10.4g} {r['z_after_clip']:>10.4f} {status}"
            )

    print(f"\n--- TOP-{len(resp.hits)} FILE TIẾNG CHIM TƯƠNG ĐỒNG NHẤT ---")
    print(
        f"{'Hạng':<5} {'RecID':<6} {'Tên tiếng Việt':<28} {'Tên khoa học':<26} "
        f"{'Khoảng cách':>11} {'Tương đồng':>10} {'G1/G2/G3 (%)'}"
    )
    print("-" * 114)
    for h in resp.hits:
        grp_str = f"{h.pct_g1:4.1f}/{h.pct_g2:4.1f}/{h.pct_g3:4.1f}"
        print(
            f"#{h.rank:<4} {h.recording_id:<6} {h.vietnamese_name[:27]:<28} "
            f"{h.scientific_name[:25]:<26} {h.distance_value:>11.5f} "
            f"{h.similarity_score * 100:>9.2f}% {grp_str}"
        )
        path_display = h.local_file_path or h.db_file_path
        print(f"      File: {h.file_name} | Đường dẫn: {path_display}")
    print("=" * 96)


def main():
    _ensure_utf8_console()
    ap = argparse.ArgumentParser(description="Tìm kiếm tiếng chim tương đồng Top-K (Phần IV - Người 3)")
    ap.add_argument("audio", nargs="?", help="Đường dẫn tệp âm thanh truy vấn (.wav hoặc .mp3)")
    ap.add_argument("--top-k", type=int, default=5, help="Số kết quả trả về (mặc định: 5)")
    ap.add_argument("--metric", choices=SUPPORTED_METRICS, default="balanced_euclidean", help="Độ đo khoảng cách")
    ap.add_argument("--backend", choices=["auto", "mysql", "sqlite"], default="auto", help="Loại CSDL")
    ap.add_argument("--host", help="MySQL host")
    ap.add_argument("--port", type=int, help="MySQL port")
    ap.add_argument("--user", help="MySQL user")
    ap.add_argument("--password", help="MySQL password")
    ap.add_argument("--database", help="Tên database MySQL")
    ap.add_argument("--show-intermediate", action="store_true", help="Hiển thị bảng giá trị trung gian 66D -> 62D")
    ap.add_argument("--no-save", action="store_true", help="Không ghi lịch sử vào bảng search_sessions/search_results")
    ap.add_argument("--status", action="store_true", help="Kiểm tra kết nối và thống kê CSDL")
    ap.add_argument("--history", type=int, metavar="N", help="Xem N phiên tìm kiếm gần nhất")
    ap.add_argument("--session-id", type=int, help="Xem chi tiết Top-K của một session_id đã lưu")
    ap.add_argument("--init-sqlite", action="store_true", help="Dựng lại SQLite mirror từ sql/bird_sound_db_v2.sql")
    args = ap.parse_args()

    if args.init_sqlite:
        counts = build_sqlite_mirror(force=True)
        print("Đã dựng lại SQLite mirror từ bird_sound_db_v2.sql:")
        for k, v in counts.items():
            print(f"  {k}: {v}")
        return

    cfg = build_db_config(args)

    if args.status:
        with BirdSoundDB(cfg) as db:
            info = db.get_database_summary()
            print(f"Backend: {info['backend']} | {info['connection_note']}")
            print(f"Vector search 62D hợp lệ: {info['search_vectors_available']}")
            for tbl, cnt in info["tables"].items():
                print(f"  - {tbl:<26}: {cnt}")
        return

    if args.history is not None:
        with BirdSoundDB(cfg) as db:
            sessions = db.fetch_recent_sessions(limit=args.history)
            if not sessions:
                print("Chưa có phiên tìm kiếm nào trong bảng search_sessions.")
                return
            print(f"{'ID':<5} {'Thời điểm':<20} {'Độ đo':<20} {'TopK':<5} {'ms':>6} {'File truy vấn'}")
            print("-" * 100)
            for s in sessions:
                print(
                    f"{s['session_id']:<5} {str(s['executed_at']):<20} {str(s['distance_metric']):<20} "
                    f"{s['top_k']:<5} {str(s['duration_ms'] or 0):>6} {s['query_file_path']}"
                )
        return

    if args.session_id is not None:
        with BirdSoundDB(cfg) as db:
            rows = db.fetch_session_results(args.session_id)
            if not rows:
                print(f"Không tìm thấy kết quả cho session_id={args.session_id}.")
                return
            print(f"Kết quả đã lưu cho session_id={args.session_id}:")
            for r in rows:
                print(
                    f"  #{r['rank_position']} | rec={r['recording_id']} | "
                    f"{r['vietnamese_name']} ({r['scientific_name']}) | "
                    f"d={r['distance_value']:.5f} | sim={r['similarity_score']*100:.2f}% | {r['file_name']}"
                )
        return

    if not args.audio:
        ap.print_help()
        return

    with BirdSearchEngine(db_config=cfg) as engine:
        resp = engine.search_file(
            args.audio,
            top_k=args.top_k,
            metric=args.metric,
            save_to_db=not args.no_save,
        )
        print_search_result(engine, resp, show_intermediate=args.show_intermediate)


if __name__ == "__main__":
    main()
