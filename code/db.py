"""
db.py - Lớp kết nối CSDL bird_sound_db_v2 (MySQL 8.x chính thức + SQLite mirror cục bộ từ file SQL dump).

Cung cấp các thao tác chuẩn cho Người 3 (Phần IV & V):
- Tải 500 vector tìm kiếm 62 chiều (đúng câu SQL trong truy_van_vector_62_cho_nguoi_3.sql)
- Tải vector lưu trữ 66 chiều (phục vụ đối chiếu tích hợp IV-08)
- Tải tham số chuẩn hóa Median/IQR từ bảng feature_norm_params
- Lưu phiên tìm kiếm (search_sessions) và kết quả Top-K (search_results)
- Đọc lịch sử phiên tìm kiếm và Top-K đã lưu
- Ánh xạ đường dẫn file âm thanh từ DB (C:\\BirdDataset\\BirdDataset600\\...) sang thư mục cục bộ
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

try:
    import pymysql
    from pymysql.cursors import DictCursor
except ImportError:  # pragma: no cover
    pymysql = None
    DictCursor = None


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SQL_DUMP = PROJECT_ROOT / "sql" / "bird_sound_db_v2.sql"
DEFAULT_SQLITE_PATH = PROJECT_ROOT / "data" / "bird_sound_db_v2.sqlite"
DEFAULT_DATASET_DIR = PROJECT_ROOT / "BirdDataset600"
DEFAULT_NORM_JSON = PROJECT_ROOT / "vector_reference" / "norm_params.json"

if load_dotenv is not None:
    env_file = PROJECT_ROOT / ".env"
    if env_file.exists():
        load_dotenv(env_file)


@dataclass
class DBConfig:
    backend: str = "auto"  # "auto" | "mysql" | "sqlite"
    host: str = os.getenv("DB_HOST", "localhost")
    port: int = int(os.getenv("DB_PORT", "3306"))
    user: str = os.getenv("DB_USER", "root")
    password: str = os.getenv("DB_PASSWORD", "")
    database: str = os.getenv("DB_NAME", "bird_sound_db_v2")
    sqlite_path: Path = Path(os.getenv("SQLITE_PATH", str(DEFAULT_SQLITE_PATH)))
    sql_dump_path: Path = Path(os.getenv("SQL_DUMP_PATH", str(DEFAULT_SQL_DUMP)))
    dataset_dir: Path = Path(os.getenv("DATASET_DIR", str(DEFAULT_DATASET_DIR)))


# ---------------------------------------------------------------------------
# Đường dẫn file âm thanh (ánh xạ DB -> thư mục cục bộ BirdDataset600)
# ---------------------------------------------------------------------------

def resolve_audio_path(
    db_file_path: Optional[str],
    file_name: Optional[str] = None,
    dataset_dir: Path = DEFAULT_DATASET_DIR,
) -> Optional[Path]:
    """Ánh xạ file_path lưu trong DB (ví dụ C:\\BirdDataset\\BirdDataset600\\...)
    về đường dẫn tồn tại trên máy hiện tại."""
    candidates: List[Path] = []
    if db_file_path:
        raw = Path(db_file_path)
        if raw.exists():
            return raw

        normalized = db_file_path.replace("\\", "/")
        marker = "BirdDataset600/"
        if marker in normalized:
            rel = normalized.split(marker, 1)[1].lstrip("/")
            candidates.append(dataset_dir / Path(rel))

        parts = [p for p in normalized.split("/") if p]
        if len(parts) >= 2:
            candidates.append(dataset_dir / parts[-2] / parts[-1])
        if parts:
            candidates.append(dataset_dir / parts[-1])

    if file_name:
        stem = Path(file_name).stem
        candidates.append(dataset_dir / stem / file_name)
        candidates.append(dataset_dir / file_name)

    for cand in candidates:
        if cand.exists():
            return cand

    # Fallback tìm kiếm theo tên file trong BirdDataset600
    if file_name and dataset_dir.exists():
        for match in dataset_dir.rglob(file_name):
            if match.is_file():
                return match
    return None


# ---------------------------------------------------------------------------
# Parser chuyển dump MySQL (bird_sound_db_v2.sql) -> SQLite mirror trung thực
# ---------------------------------------------------------------------------

SQLITE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS species (
    species_id INTEGER PRIMARY KEY,
    family_id INTEGER,
    scientific_name TEXT NOT NULL,
    vietnamese_name TEXT NOT NULL,
    english_name TEXT,
    description TEXT
);

CREATE TABLE IF NOT EXISTS audio_recordings (
    recording_id INTEGER PRIMARY KEY,
    species_id INTEGER NOT NULL REFERENCES species(species_id),
    source_id INTEGER,
    contributor_id INTEGER,
    location_id INTEGER,
    license_id INTEGER,
    source_recording_code TEXT,
    source_recording_url TEXT,
    recording_date TEXT,
    notes TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS audio_assets (
    asset_id INTEGER PRIMARY KEY,
    recording_id INTEGER NOT NULL REFERENCES audio_recordings(recording_id),
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    asset_role TEXT DEFAULT 'original',
    file_format TEXT,
    duration_seconds REAL,
    sample_rate_hz INTEGER,
    channels INTEGER,
    bit_rate_kbps INTEGER,
    file_size_bytes INTEGER,
    checksum_sha256 TEXT,
    is_primary INTEGER DEFAULT 1,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS feature_schemas (
    schema_id INTEGER PRIMARY KEY,
    schema_name TEXT NOT NULL,
    version TEXT NOT NULL,
    storage_dimension_count INTEGER,
    search_dimension_count INTEGER,
    description TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS feature_schema_items (
    schema_item_id INTEGER PRIMARY KEY,
    schema_id INTEGER NOT NULL REFERENCES feature_schemas(schema_id),
    feature_code TEXT NOT NULL,
    feature_name TEXT NOT NULL,
    dimension_index INTEGER NOT NULL,
    included_in_search INTEGER DEFAULT 1,
    aggregation_method TEXT,
    description TEXT
);

CREATE TABLE IF NOT EXISTS feature_norm_params (
    schema_id INTEGER NOT NULL REFERENCES feature_schemas(schema_id),
    algorithm_version TEXT NOT NULL,
    n_ref INTEGER NOT NULL,
    params_json TEXT NOT NULL,
    created_at TEXT,
    PRIMARY KEY (schema_id, algorithm_version)
);

CREATE TABLE IF NOT EXISTS feature_extraction_runs (
    run_id INTEGER PRIMARY KEY,
    asset_id INTEGER NOT NULL REFERENCES audio_assets(asset_id),
    schema_id INTEGER NOT NULL REFERENCES feature_schemas(schema_id),
    algorithm_version TEXT,
    run_status TEXT DEFAULT 'pending',
    started_at TEXT,
    completed_at TEXT,
    error_message TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS feature_vectors (
    vector_id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES feature_extraction_runs(run_id),
    vector_kind TEXT NOT NULL DEFAULT 'storage',
    dimension_count INTEGER NOT NULL,
    vector_data TEXT NOT NULL,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS search_sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_asset_id INTEGER REFERENCES audio_assets(asset_id) ON DELETE SET NULL,
    schema_id INTEGER NOT NULL REFERENCES feature_schemas(schema_id),
    query_file_path TEXT NOT NULL,
    query_vector_data TEXT,
    vector_kind TEXT DEFAULT 'search',
    distance_metric TEXT DEFAULT 'balanced_euclidean',
    top_k INTEGER DEFAULT 5,
    search_status TEXT DEFAULT 'pending',
    executed_at TEXT DEFAULT CURRENT_TIMESTAMP,
    duration_ms INTEGER
);

CREATE TABLE IF NOT EXISTS search_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES search_sessions(session_id) ON DELETE CASCADE,
    recording_id INTEGER NOT NULL REFERENCES audio_recordings(recording_id) ON DELETE CASCADE,
    feature_vector_id INTEGER NOT NULL REFERENCES feature_vectors(vector_id),
    rank_position INTEGER NOT NULL,
    distance_value REAL,
    similarity_score REAL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_fv_kind_dim ON feature_vectors(vector_kind, dimension_count);
CREATE INDEX IF NOT EXISTS idx_sr_session ON search_results(session_id, rank_position);
"""

TABLES_TO_MIRROR = {
    "species",
    "audio_recordings",
    "audio_assets",
    "feature_schemas",
    "feature_schema_items",
    "feature_norm_params",
    "feature_extraction_runs",
    "feature_vectors",
}


def _parse_mysql_values_block(values_text: str) -> List[Tuple[Any, ...]]:
    """Tách chính xác danh sách các tuple (v1, v2, ...) từ phần VALUES của MySQL dump,
    xử lý chuẩn ký tự escape kiểu MySQL (\\', \\\", \\\\, \\n, \\r, \\t)."""
    rows: List[Tuple[Any, ...]] = []
    i = 0
    n = len(values_text)

    while i < n:
        # Tìm dấu '(' mở đầu 1 bản ghi
        while i < n and values_text[i] != "(":
            i += 1
        if i >= n:
            break
        i += 1  # bỏ qua '('

        row: List[Any] = []
        while i < n:
            while i < n and values_text[i] in " \t\r\n":
                i += 1
            if i >= n:
                break

            if values_text[i] == "'":
                # Chuỗi ký tự có dấu nháy đơn
                i += 1
                buf: List[str] = []
                while i < n:
                    ch = values_text[i]
                    if ch == "\\":
                        i += 1
                        if i >= n:
                            break
                        nxt = values_text[i]
                        esc_map = {
                            "n": "\n",
                            "r": "\r",
                            "t": "\t",
                            "0": "\x00",
                            "'": "'",
                            '"': '"',
                            "\\": "\\",
                        }
                        buf.append(esc_map.get(nxt, nxt))
                        i += 1
                    elif ch == "'":
                        if i + 1 < n and values_text[i + 1] == "'":
                            buf.append("'")
                            i += 2
                        else:
                            i += 1
                            break
                    else:
                        buf.append(ch)
                        i += 1
                row.append("".join(buf))
            else:
                # Số hoặc NULL
                start = i
                while i < n and values_text[i] not in ",)":
                    i += 1
                token = values_text[start:i].strip()
                if token.upper() == "NULL":
                    row.append(None)
                else:
                    try:
                        if "." in token or "e" in token.lower():
                            row.append(float(token))
                        else:
                            row.append(int(token))
                    except ValueError:
                        row.append(token)

            while i < n and values_text[i] in " \t\r\n":
                i += 1
            if i < n and values_text[i] == ",":
                i += 1
                continue
            if i < n and values_text[i] == ")":
                i += 1
                break

        rows.append(tuple(row))
    return rows


def build_sqlite_mirror(
    sql_dump_path: Path = DEFAULT_SQL_DUMP,
    sqlite_path: Path = DEFAULT_SQLITE_PATH,
    force: bool = False,
) -> Dict[str, int]:
    """Dựng bản sao SQLite trung thực từ file dump MySQL bird_sound_db_v2.sql."""
    if sqlite_path.exists() and not force:
        conn = sqlite3.connect(str(sqlite_path))
        try:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM feature_vectors WHERE vector_kind='search' AND dimension_count=62"
            ).fetchone()[0]
            if cnt == 500:
                return {"search_vectors": cnt, "rebuilt": 0}
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    if not sql_dump_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file SQL dump: {sql_dump_path}")

    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    if sqlite_path.exists():
        sqlite_path.unlink()

    sql_text = sql_dump_path.read_text(encoding="utf-8")

    # Tách tất cả lệnh INSERT INTO `table` (`col1`, ...) VALUES ...;
    # Lưu ý: dữ liệu không chứa dấu ';' bên ngoài chuỗi ở cuối câu INSERT
    insert_header_re = re.compile(
        r"INSERT INTO `([^`]+)`\s*\(([^)]+)\)\s*VALUES\s*",
        re.IGNORECASE,
    )

    parsed_inserts: Dict[str, Tuple[List[str], List[Tuple[Any, ...]]]] = {}
    pos = 0
    while True:
        m = insert_header_re.search(sql_text, pos)
        if not m:
            break
        table = m.group(1)
        cols = [c.strip().strip("`") for c in m.group(2).split(",")]
        val_start = m.end()

        # Tìm dấu ';' kết thúc câu INSERT (bỏ qua dấu ';' nằm trong nháy đơn)
        i = val_start
        n = len(sql_text)
        in_quote = False
        while i < n:
            ch = sql_text[i]
            if in_quote:
                if ch == "\\":
                    i += 2
                    continue
                if ch == "'":
                    if i + 1 < n and sql_text[i + 1] == "'":
                        i += 2
                        continue
                    in_quote = False
            else:
                if ch == "'":
                    in_quote = True
                elif ch == ";":
                    break
            i += 1
        val_end = i
        pos = val_end + 1

        if table not in TABLES_TO_MIRROR:
            continue

        rows = _parse_mysql_values_block(sql_text[val_start:val_end])
        if table not in parsed_inserts:
            parsed_inserts[table] = (cols, [])
        parsed_inserts[table][1].extend(rows)

    conn = sqlite3.connect(str(sqlite_path))
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.executescript(SQLITE_SCHEMA_SQL)

    # Thứ tự chèn đảm bảo thỏa khóa ngoại
    insert_order = [
        "species",
        "audio_recordings",
        "audio_assets",
        "feature_schemas",
        "feature_schema_items",
        "feature_norm_params",
        "feature_extraction_runs",
        "feature_vectors",
    ]
    counts: Dict[str, int] = {}
    with conn:
        for tbl in insert_order:
            if tbl not in parsed_inserts:
                counts[tbl] = 0
                continue
            cols, rows = parsed_inserts[tbl]
            placeholders = ",".join(["?"] * len(cols))
            col_list = ",".join(f'"{c}"' for c in cols)
            conn.executemany(
                f'INSERT INTO "{tbl}" ({col_list}) VALUES ({placeholders})',
                rows,
            )
            counts[tbl] = len(rows)

    conn.execute("PRAGMA foreign_keys = ON;")
    fk_errors = conn.execute("PRAGMA foreign_key_check;").fetchall()
    conn.close()
    if fk_errors:
        raise RuntimeError(f"Lỗi toàn vẹn khóa ngoại khi dựng SQLite mirror: {fk_errors[:5]}")

    counts["rebuilt"] = 1
    return counts


# ---------------------------------------------------------------------------
# Lớp trừu tượng BirdSoundDB (dùng chung cho MySQL và SQLite mirror)
# ---------------------------------------------------------------------------

SQL_FETCH_SEARCH_VECTORS = """
SELECT
    fv.vector_id AS feature_vector_id,
    fv.run_id,
    aa.asset_id,
    ar.recording_id,
    s.species_id,
    s.scientific_name,
    s.vietnamese_name,
    s.english_name,
    aa.file_name,
    aa.file_path,
    aa.file_format,
    aa.duration_seconds,
    aa.sample_rate_hz,
    aa.channels,
    aa.checksum_sha256,
    fv.dimension_count,
    fv.vector_data
FROM feature_vectors AS fv
JOIN feature_extraction_runs AS fer
    ON fer.run_id = fv.run_id
JOIN audio_assets AS aa
    ON aa.asset_id = fer.asset_id
JOIN audio_recordings AS ar
    ON ar.recording_id = aa.recording_id
JOIN species AS s
    ON s.species_id = ar.species_id
WHERE fv.vector_kind = 'search'
  AND fv.dimension_count = 62
  AND fer.run_status = 'success'
  AND aa.is_primary = 1
ORDER BY ar.recording_id;
"""

SQL_FETCH_STORAGE_VECTORS = """
SELECT
    fv.vector_id AS feature_vector_id,
    fv.run_id,
    aa.asset_id,
    ar.recording_id,
    aa.file_name,
    aa.file_path,
    aa.checksum_sha256,
    fv.dimension_count,
    fv.vector_data
FROM feature_vectors AS fv
JOIN feature_extraction_runs AS fer
    ON fer.run_id = fv.run_id
JOIN audio_assets AS aa
    ON aa.asset_id = fer.asset_id
JOIN audio_recordings AS ar
    ON ar.recording_id = aa.recording_id
WHERE fv.vector_kind = 'storage'
  AND fv.dimension_count = 66
  AND fer.run_status = 'success'
  AND aa.is_primary = 1
ORDER BY ar.recording_id;
"""


class BirdSoundDB:
    """Quản lý kết nối đọc/ghi cho CSDL bird_sound_db_v2 (MySQL hoặc SQLite mirror)."""

    def __init__(self, config: Optional[DBConfig] = None):
        self.config = config or DBConfig()
        self.active_backend: Optional[str] = None
        self.connection_note: str = ""
        self._conn = None
        self._connect()

    def _connect_mysql(self):
        if pymysql is None:
            raise RuntimeError("Chưa cài thư viện pymysql.")
        return pymysql.connect(
            host=self.config.host,
            port=self.config.port,
            user=self.config.user,
            password=self.config.password,
            database=self.config.database,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
            connect_timeout=5,
        )

    def _connect_sqlite(self):
        build_sqlite_mirror(self.config.sql_dump_path, self.config.sqlite_path, force=False)
        conn = sqlite3.connect(str(self.config.sqlite_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _connect(self):
        req = (self.config.backend or "auto").lower()
        if req == "mysql":
            self._conn = self._connect_mysql()
            self.active_backend = "mysql"
            self.connection_note = (
                f"MySQL ({self.config.user}@{self.config.host}:{self.config.port}/{self.config.database})"
            )
        elif req == "sqlite":
            self._conn = self._connect_sqlite()
            self.active_backend = "sqlite"
            self.connection_note = f"SQLite mirror ({self.config.sqlite_path.name} từ bird_sound_db_v2.sql)"
        else:
            # auto: ưu tiên MySQL nếu kết nối được, ngược lại dùng SQLite mirror đồng bộ từ file SQL
            try:
                self._conn = self._connect_mysql()
                self.active_backend = "mysql"
                self.connection_note = (
                    f"MySQL ({self.config.user}@{self.config.host}:{self.config.port}/{self.config.database})"
                )
            except Exception as exc:
                self._conn = self._connect_sqlite()
                self.active_backend = "sqlite"
                self.connection_note = (
                    f"SQLite mirror từ bird_sound_db_v2.sql (MySQL chưa kết nối: {exc})"
                )

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def __enter__(self) -> "BirdSoundDB":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def _ph(self) -> str:
        return "%s" if self.active_backend == "mysql" else "?"

    def _fetchall(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        if self.active_backend == "mysql":
            with self._conn.cursor() as cur:
                cur.execute(sql, params)
                return list(cur.fetchall())
        cur = self._conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def _fetchone(self, sql: str, params: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
        rows = self._fetchall(sql, params)
        return rows[0] if rows else None

    # ---------------- Đọc dữ liệu ----------------

    def count_search_vectors(self) -> int:
        sql = """
        SELECT COUNT(*) AS search_vectors_available
        FROM feature_vectors AS fv
        JOIN feature_extraction_runs AS fer ON fer.run_id = fv.run_id
        JOIN audio_assets AS aa ON aa.asset_id = fer.asset_id
        WHERE fv.vector_kind = 'search'
          AND fv.dimension_count = 62
          AND fer.run_status = 'success'
          AND aa.is_primary = 1;
        """
        row = self._fetchone(sql)
        return int(row["search_vectors_available"]) if row else 0

    def fetch_search_vectors(self) -> List[Dict[str, Any]]:
        """Tải toàn bộ 500 vector search 62 chiều kèm metadata loài & file âm thanh."""
        rows = self._fetchall(SQL_FETCH_SEARCH_VECTORS)
        for r in rows:
            r["vector"] = json.loads(r["vector_data"])
            local_p = resolve_audio_path(
                r.get("file_path"), r.get("file_name"), self.config.dataset_dir
            )
            r["local_file_path"] = str(local_p) if local_p else None
            sci = (r.get("scientific_name") or "").strip()
            r["genus"] = sci.split()[0] if sci else ""
        return rows

    def fetch_storage_vectors(self) -> List[Dict[str, Any]]:
        """Tải toàn bộ 500 vector storage 66 chiều (phục vụ đối chiếu tích hợp IV-08)."""
        rows = self._fetchall(SQL_FETCH_STORAGE_VECTORS)
        for r in rows:
            r["vector"] = json.loads(r["vector_data"])
            local_p = resolve_audio_path(
                r.get("file_path"), r.get("file_name"), self.config.dataset_dir
            )
            r["local_file_path"] = str(local_p) if local_p else None
        return rows

    def fetch_norm_params(self, schema_id: int = 1) -> Dict[str, Any]:
        """Đọc tham số chuẩn hóa Median/IQR từ bảng feature_norm_params (fallback norm_params.json)."""
        ph = self._ph()
        row = self._fetchone(
            f"SELECT schema_id, algorithm_version, n_ref, params_json "
            f"FROM feature_norm_params WHERE schema_id = {ph} ORDER BY created_at DESC LIMIT 1",
            (schema_id,),
        )
        if row and row.get("params_json"):
            return json.loads(row["params_json"])
        if DEFAULT_NORM_JSON.exists():
            return json.loads(DEFAULT_NORM_JSON.read_text(encoding="utf-8"))
        raise RuntimeError("Không tìm thấy tham số chuẩn hóa trong CSDL hoặc norm_params.json.")

    def find_asset_by_sha256(self, sha256_hex: str) -> Optional[int]:
        """Kiểm tra file truy vấn có trùng SHA-256 với asset đã lưu trong CSDL hay không."""
        ph = self._ph()
        row = self._fetchone(
            f"SELECT asset_id FROM audio_assets WHERE UPPER(checksum_sha256) = UPPER({ph}) LIMIT 1",
            (sha256_hex,),
        )
        return int(row["asset_id"]) if row else None

    def get_database_summary(self) -> Dict[str, Any]:
        """Thống kê nhanh số lượng bản ghi các bảng cốt lõi."""
        tables = [
            "species",
            "audio_recordings",
            "audio_assets",
            "feature_extraction_runs",
            "feature_vectors",
            "feature_norm_params",
            "search_sessions",
            "search_results",
        ]
        summary = {"backend": self.active_backend, "connection_note": self.connection_note, "tables": {}}
        for t in tables:
            row = self._fetchone(f"SELECT COUNT(*) AS cnt FROM {t}")
            summary["tables"][t] = int(row["cnt"]) if row else 0
        summary["search_vectors_available"] = self.count_search_vectors()
        return summary

    # ---------------- Ghi & đọc lịch sử tìm kiếm ----------------

    def save_search_session(
        self,
        query_file_path: str,
        query_vector_62: Sequence[float],
        results: List[Dict[str, Any]],
        distance_metric: str = "balanced_euclidean",
        top_k: int = 5,
        duration_ms: int = 0,
        query_asset_id: Optional[int] = None,
        schema_id: int = 1,
        search_status: str = "completed",
    ) -> int:
        """Ghi 1 phiên tìm kiếm vào search_sessions và các kết quả Top-K vào search_results."""
        ph = self._ph()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        vec_json = json.dumps([float(v) for v in query_vector_62])

        insert_session_sql = (
            f"INSERT INTO search_sessions "
            f"(query_asset_id, schema_id, query_file_path, query_vector_data, "
            f"vector_kind, distance_metric, top_k, search_status, executed_at, duration_ms) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})"
        )
        insert_result_sql = (
            f"INSERT INTO search_results "
            f"(session_id, recording_id, feature_vector_id, rank_position, "
            f"distance_value, similarity_score, created_at) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})"
        )

        try:
            if self.active_backend == "mysql":
                with self._conn.cursor() as cur:
                    cur.execute(
                        insert_session_sql,
                        (
                            query_asset_id,
                            schema_id,
                            query_file_path[:500],
                            vec_json,
                            "search",
                            distance_metric,
                            int(top_k),
                            search_status,
                            now_str,
                            int(duration_ms),
                        ),
                    )
                    session_id = int(cur.lastrowid)
                    for item in results:
                        cur.execute(
                            insert_result_sql,
                            (
                                session_id,
                                int(item["recording_id"]),
                                int(item["feature_vector_id"]),
                                int(item["rank"]),
                                float(item["distance_value"]),
                                float(item["similarity_score"]),
                                now_str,
                            ),
                        )
                self._conn.commit()
            else:
                cur = self._conn.execute(
                    insert_session_sql,
                    (
                        query_asset_id,
                        schema_id,
                        query_file_path[:500],
                        vec_json,
                        "search",
                        distance_metric,
                        int(top_k),
                        search_status,
                        now_str,
                        int(duration_ms),
                    ),
                )
                session_id = int(cur.lastrowid)
                for item in results:
                    self._conn.execute(
                        insert_result_sql,
                        (
                            session_id,
                            int(item["recording_id"]),
                            int(item["feature_vector_id"]),
                            int(item["rank"]),
                            float(item["distance_value"]),
                            float(item["similarity_score"]),
                            now_str,
                        ),
                    )
                self._conn.commit()
            return session_id
        except Exception:
            self._conn.rollback()
            raise

    def fetch_recent_sessions(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Lấy danh sách các phiên tìm kiếm gần nhất từ search_sessions."""
        ph = self._ph()
        sql = (
            f"SELECT session_id, query_asset_id, schema_id, query_file_path, "
            f"distance_metric, top_k, search_status, executed_at, duration_ms "
            f"FROM search_sessions ORDER BY session_id DESC LIMIT {ph}"
        )
        return self._fetchall(sql, (int(limit),))

    def fetch_session_results(self, session_id: int) -> List[Dict[str, Any]]:
        """Đọc kết quả Top-K đã lưu cho 1 session_id (khớp câu SQL số 3 của gói bàn giao)."""
        ph = self._ph()
        sql = f"""
        SELECT
            sr.session_id,
            sr.rank_position,
            sr.distance_value,
            sr.similarity_score,
            ar.recording_id,
            s.species_id,
            s.scientific_name,
            s.vietnamese_name,
            s.english_name,
            aa.file_name,
            aa.file_path,
            sr.feature_vector_id
        FROM search_results AS sr
        JOIN audio_recordings AS ar
            ON ar.recording_id = sr.recording_id
        JOIN species AS s
            ON s.species_id = ar.species_id
        JOIN audio_assets AS aa
            ON aa.recording_id = ar.recording_id
           AND aa.is_primary = 1
        WHERE sr.session_id = {ph}
        ORDER BY sr.rank_position ASC;
        """
        rows = self._fetchall(sql, (int(session_id),))
        for r in rows:
            local_p = resolve_audio_path(
                r.get("file_path"), r.get("file_name"), self.config.dataset_dir
            )
            r["local_file_path"] = str(local_p) if local_p else None
        return rows
