-- 1) Lay 500 vector search 62 chieu kem thong tin loai va file am thanh.
-- Chay read-only trong bird_sound_db_v2.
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

-- 2) Kiem tra so vector search truy van duoc (muc tieu 500).
SELECT COUNT(*) AS search_vectors_available
FROM feature_vectors AS fv
JOIN feature_extraction_runs AS fer ON fer.run_id = fv.run_id
JOIN audio_assets AS aa ON aa.asset_id = fer.asset_id
WHERE fv.vector_kind = 'search'
  AND fv.dimension_count = 62
  AND fer.run_status = 'success'
  AND aa.is_primary = 1;

-- 3) Lay ket qua Top-K da luu cho mot session_id (thay ? bang session_id).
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
WHERE sr.session_id = 1
ORDER BY sr.rank_position ASC;
