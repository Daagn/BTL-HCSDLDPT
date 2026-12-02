"""Đọc features_66.csv -> fit median/IQR trên nội dung không trùng -> norm_params.json + compare_62.csv + dedup_report.txt
  python build_compare.py <features_66.csv> <thư_mục_ra> [--dedup sha256|vector|none] [--expect-ref 488]
sha256: bỏ file trùng byte (cột duplicate_of) | vector: bỏ cả file có vector 66 giống hệt (làm tròn 9 chữ số) | none: dùng tất cả."""
import argparse, os, csv, json
import numpy as np
import birdfeat as bf

def main(csv_path, out, dedup="sha256", expect_ref=None):
    os.makedirs(out, exist_ok=True)
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    V = np.array([[float(r[n]) for n in bf.NAMES] for r in rows])
    keep, seen, groups = [], {}, []
    for i, r in enumerate(rows):
        if dedup == "none": key = i
        elif dedup == "vector": key = tuple(float(f"{x:.9g}") for x in V[i])
        else: key = None if r.get("duplicate_of") else i
        if key is None: groups.append((r["filename"], r["duplicate_of"])); continue
        if key in seen: groups.append((r["filename"], rows[seen[key]]["filename"])); continue
        seen[key] = i; keep.append(i)
    ref = np.array(keep)
    if len(ref) < 2:
        raise SystemExit(f"Chỉ có {len(ref)} nội dung tham chiếu: IQR=0, không chuẩn hóa được. Cần trích xuất đủ file trước.")
    params = bf.fit_norm(V[ref]); params.update(dedup=dedup, algorithm_version=bf.__version__)
    json.dump(params, open(os.path.join(out, "norm_params.json"), "w"), indent=1)
    C = bf.to_compare62(V, params)
    with open(os.path.join(out, "compare_62.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["asset_id", "file_id", "filename"] + bf.COMPARE_NAMES)
        for r, c in zip(rows, C): w.writerow([r.get("asset_id", ""), r["file_id"], r["filename"]] + [repr(float(x)) for x in c])
    clipped = int((np.abs(C[ref]) >= bf.CLIP).sum())
    zero_iqr = [n for n, i in zip(bf.NAMES, params["iqr"]) if i <= bf.IQR_MIN]
    rep = (f"dedup={dedup}  tổng vector={len(rows)}  n_ref={params['n_ref']}  bị loại={len(groups)}\n"
           f"Giá trị bị chặn ±{bf.CLIP:g} (trên các nội dung tham chiếu): {clipped}/{len(ref)*C.shape[1]}\n"
           f"Chiều có IQR≈0: {zero_iqr or 'không'}\n" + "".join(f"  {a}  ~  {b}\n" for a, b in groups))
    open(os.path.join(out, "dedup_report.txt"), "w", encoding="utf-8").write(rep); print(rep)
    if expect_ref and params["n_ref"] != expect_ref:
        print(f"CẢNH BÁO: n_ref={params['n_ref']} khác kỳ vọng {expect_ref} (báo cáo: 488 nội dung, 68/30.256 giá trị bị chặn).")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("csv"); ap.add_argument("out")
    ap.add_argument("--dedup", choices=["sha256", "vector", "none"], default="sha256"); ap.add_argument("--expect-ref", type=int)
    a = ap.parse_args(); main(a.csv, a.out, a.dedup, a.expect_ref)
