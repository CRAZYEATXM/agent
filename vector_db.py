import hashlib
import json
import os
from datetime import datetime, timezone
import numpy as np


def _now_iso() -> str:
  return datetime.now(timezone.utc).isoformat()


def _make_record_id(zone: str, file_path: str, name: str, index: int) -> str:
  raw = f"{zone}|{os.path.normpath(file_path)}|{name}|{index}"
  return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


def infer_zone_and_subtopic(
    file_path: str, root_dir: str = "knowledge"
) -> tuple[str, str]:
  """
  依檔案路徑推斷所屬分區（web / code / memory）與子分類（子資料夾名稱）：
  例如 knowledge/web/tech/ai.md -> ("web", "tech")
       knowledge/code/foo.py      -> ("code", "default")
  """
  norm_path = os.path.normpath(file_path)
  norm_root = os.path.normpath(root_dir)
  rel = os.path.relpath(norm_path, norm_root)
  parts = [p for p in rel.split(os.sep) if p and p != "."]

  zone = "code"
  subtopic = "default"

  if parts:
    first = parts[0].lower()
    if first in ("web", "code", "memory"):
      zone = first
      if len(parts) >= 3:
        subtopic = parts[1]
    else:
      if len(parts) >= 2:
        subtopic = parts[0]

  return zone, subtopic


class LocalVectorDB:
  """輕量自有向量資料庫：支援分區（zone）、子分類（subtopic）與相似/更新替換"""

  def __init__(
      self,
      cache_dir: str = ".agent_memory",
      knowledge_dir: str = "knowledge",
      dim: int = 384,
      similarity_threshold: float = 0.85,
  ):
    self.cache_dir = os.path.normpath(cache_dir)
    self.knowledge_dir = os.path.normpath(knowledge_dir)
    self.dim = dim
    self.similarity_threshold = similarity_threshold

    self.vectors_path = os.path.join(self.cache_dir, "vectors.npy")
    self.records_path = os.path.join(self.cache_dir, "records.json")
    self.meta_path = os.path.join(self.cache_dir, "index_meta.json")

    self.vectors: np.ndarray | None = None
    self.records: list[dict] = []
    self.meta: dict = {}

    os.makedirs(self.cache_dir, exist_ok=True)
    self.load()

  def load(self) -> bool:
    """從磁碟載入向量矩陣、紀錄與中繼資訊"""
    if not (
        os.path.exists(self.vectors_path)
        and os.path.exists(self.records_path)
        and os.path.exists(self.meta_path)
    ):
      self.vectors = None
      self.records = []
      self.meta = {}
      return False

    try:
      vecs = np.load(self.vectors_path).astype(np.float32)
      with open(self.records_path, "r", encoding="utf-8") as f:
        recs = json.load(f)
      with open(self.meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

      if isinstance(recs, list) and vecs.ndim == 2 and len(recs) == vecs.shape[0]:
        self.vectors = vecs
        self.records = recs
        self.meta = meta if isinstance(meta, dict) else {}
        self.dim = vecs.shape[1]
        return True
    except Exception as e:
      print(f"⚠️ 載入向量庫失敗，將重新建立: {e}")

    self.vectors = None
    self.records = []
    self.meta = {}
    return False

  def save(self) -> None:
    """將向量矩陣、紀錄與中繼資訊同步寫回磁碟"""
    if self.vectors is not None and len(self.records) > 0:
      np.save(self.vectors_path, self.vectors.astype(np.float32))
    elif os.path.exists(self.vectors_path):
      np.save(self.vectors_path, np.empty((0, self.dim), dtype=np.float32))

    with open(self.records_path, "w", encoding="utf-8") as f:
      json.dump(self.records, f, ensure_ascii=False, indent=2)

    with open(self.meta_path, "w", encoding="utf-8") as f:
      json.dump(self.meta, f, ensure_ascii=False, indent=2)

  def _cosine_similarities(
      self, query_vec: np.ndarray, target_vecs: np.ndarray
  ) -> np.ndarray:
    if target_vecs.size == 0:
      return np.empty((0,), dtype=np.float32)
    q = query_vec.astype(np.float32).reshape(-1)
    q_norm = np.linalg.norm(q) + 1e-10
    t_norms = np.linalg.norm(target_vecs, axis=1) + 1e-10
    dots = np.dot(target_vecs, q)
    return (dots / (t_norms * q_norm)).astype(np.float32)

  def delete_by_file_path(self, file_path: str, persist: bool = False) -> int:
    """刪除指定來源檔案對應的所有向量與紀錄"""
    if not self.records or self.vectors is None:
      return 0
    norm_target = os.path.normpath(file_path)
    keep_indices = [
        i
        for i, rec in enumerate(self.records)
        if os.path.normpath(rec.get("file_path", "")) != norm_target
    ]
    removed = len(self.records) - len(keep_indices)
    if removed > 0:
      self.records = [self.records[i] for i in keep_indices]
      self.vectors = (
          self.vectors[keep_indices]
          if keep_indices
          else np.empty((0, self.dim), dtype=np.float32)
      )
      if persist:
        self.save()
    return removed

  def upsert_records(
      self,
      chunks: list[dict],
      embeddings: np.ndarray,
      replace_similar: bool = True,
      similarity_threshold: float | None = None,
      persist: bool = True,
  ) -> dict:
    """
    寫入或替換紀錄：
    1. 若同 file_path 已存在，先移除該檔案舊紀錄再寫入新紀錄。
    2. 若啟用 replace_similar，在同一個 zone 內比對向量相似度；
       超過門檻時移除舊的相似紀錄並替換成新紀錄。
    """
    if not chunks or embeddings is None or len(chunks) == 0:
      return {"inserted": 0, "replaced": 0}

    threshold = (
        self.similarity_threshold
        if similarity_threshold is None
        else similarity_threshold
    )
    new_vecs = np.asarray(embeddings, dtype=np.float32)
    if new_vecs.ndim == 1:
      new_vecs = new_vecs.reshape(1, -1)
    self.dim = new_vecs.shape[1]

    if self.vectors is None or len(self.records) == 0:
      self.vectors = np.empty((0, self.dim), dtype=np.float32)
      self.records = []

    # 先清理同來源檔案的舊紀錄（避免重複累積）
    seen_paths = {
        os.path.normpath(c.get("file_path", ""))
        for c in chunks
        if c.get("file_path")
    }
    for fp in seen_paths:
      self.delete_by_file_path(fp, persist=False)

    replaced_count = 0
    inserted_count = 0
    now_str = _now_iso()

    for i, chunk in enumerate(chunks):
      vec = new_vecs[i].reshape(1, -1)
      fp = os.path.normpath(chunk.get("file_path", ""))
      inferred_zone, inferred_subtopic = infer_zone_and_subtopic(
          fp, self.knowledge_dir
      )
      zone = chunk.get("zone") or inferred_zone
      subtopic = chunk.get("subtopic") or inferred_subtopic

      if replace_similar and len(self.records) > 0:
        same_zone_indices = [
            idx
            for idx, r in enumerate(self.records)
            if r.get("zone") == zone
            and os.path.normpath(r.get("file_path", "")) != fp
        ]
        if same_zone_indices:
          sims = self._cosine_similarities(vec[0], self.vectors[same_zone_indices])
          best_pos = int(np.argmax(sims))
          best_sim = float(sims[best_pos])
          if best_sim >= threshold:
            target_idx = same_zone_indices[best_pos]
            old_rec = self.records[target_idx]
            print(
                f"♻️ 【向量庫替換】({zone}/{subtopic}) 相似度 {best_sim:.3f} >= {threshold}，"
                f"替換舊資料: {old_rec.get('name')} -> {chunk.get('name')}"
            )
            record = {
                "id": old_rec.get("id")
                or _make_record_id(zone, fp, chunk.get("name", ""), i),
                "zone": zone,
                "subtopic": subtopic,
                "file_path": fp,
                "type": chunk.get("type", "document"),
                "name": chunk.get("name", os.path.basename(fp)),
                "docstring": chunk.get("docstring", ""),
                "code_snippet": chunk.get("code_snippet", ""),
                "updated_at": now_str,
                "replaced_from": old_rec.get("name", ""),
            }
            self.records[target_idx] = record
            self.vectors[target_idx] = vec[0]
            replaced_count += 1
            continue

      record = {
          "id": _make_record_id(zone, fp, chunk.get("name", ""), i),
          "zone": zone,
          "subtopic": subtopic,
          "file_path": fp,
          "type": chunk.get("type", "document"),
          "name": chunk.get("name", os.path.basename(fp)),
          "docstring": chunk.get("docstring", ""),
          "code_snippet": chunk.get("code_snippet", ""),
          "updated_at": now_str,
      }
      self.records.append(record)
      self.vectors = np.vstack([self.vectors, vec])
      inserted_count += 1

    if persist:
      self.save()

    return {"inserted": inserted_count, "replaced": replaced_count}

  def search(
      self,
      query_vec: np.ndarray,
      top_k: int = 3,
      zone: str | None = None,
      subtopic: str | None = None,
  ) -> list[dict]:
    """依向量相似度搜尋，可選指定 zone 或 subtopic"""
    if self.vectors is None or len(self.records) == 0:
      return []

    candidate_indices = [
        i
        for i, rec in enumerate(self.records)
        if (zone is None or rec.get("zone") == zone)
        and (subtopic is None or rec.get("subtopic") == subtopic)
    ]
    if not candidate_indices:
      return []

    cand_vecs = self.vectors[candidate_indices]
    sims = self._cosine_similarities(np.asarray(query_vec, dtype=np.float32), cand_vecs)
    top_pos = np.argsort(sims)[::-1][:top_k]

    results = []
    for pos in top_pos:
      rec_idx = candidate_indices[int(pos)]
      results.append({
          "score": float(sims[int(pos)]),
          "chunk": self.records[rec_idx],
      })
    return results