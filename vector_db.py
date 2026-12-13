import hashlib
import json
import os
import re
import threading
from datetime import datetime, timezone

import numpy as np

SCHEMA_VERSION = 2
# 這些資料夾／檔案是整理過程的產物（分類報告等），不是知識本身，不索引
SKIP_DIR_NAMES = {"classify_reports"}


def _now_iso() -> str:
  return datetime.now(timezone.utc).isoformat()


def content_hash(text: str) -> str:
  return hashlib.md5((text or "").encode("utf-8")).hexdigest()[:12]


def _make_record_id(zone: str, file_path: str, name: str, snippet: str) -> str:
  """id 由「位置＋內容」決定：同一份內容永遠同一個 id，內容變了才會變"""
  raw = f"{zone}|{os.path.normpath(file_path)}|{name}|{content_hash(snippet)}"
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


def _article_key(rec: dict) -> str | None:
  """同一篇文章的識別：有網址用網址，否則新聞區塊用去掉「 #n」的標題；程式碼區塊回傳 None（不合併）"""
  url = rec.get("url")
  if url:
    return "u:" + url.rstrip("/").lower()
  if rec.get("type") == "news_entry":
    return "t:" + re.sub(r"\s+#\d+$", "", rec.get("name", ""))
  return None


def _atomic_write_text(path: str, text: str) -> None:
  tmp = path + ".tmp"
  with open(tmp, "w", encoding="utf-8") as f:
    f.write(text)
  os.replace(tmp, path)


class LocalVectorDB:
  """
  輕量向量資料庫（精確的暴力餘弦搜尋，幾萬筆以內足夠）。

  - 向量在寫入時就正規化，搜尋只剩一次矩陣乘法
  - 支援 zone / subtopic 過濾
  - 以 file_path 為單位更新：重新索引一個檔案時，先刪掉它的舊紀錄再寫入新的；
    不同檔案之間不會互相覆蓋
  - 寫檔採「先寫暫存檔再替換」，中途當機不會留下寫一半的檔
  - meta 記錄 embedding 模型名稱，換模型時由呼叫端決定是否重建
  """

  def __init__(
      self,
      cache_dir: str = ".agent_memory",
      knowledge_dir: str = "knowledge",
      dim: int = 384,
      similarity_threshold: float = 0.85,  # 為了相容舊呼叫保留，不再用來替換紀錄
  ):
    self.cache_dir = os.path.normpath(cache_dir)
    self.knowledge_dir = os.path.normpath(knowledge_dir)
    self.dim = dim
    self.similarity_threshold = similarity_threshold
    self._lock = threading.RLock()

    self.vectors_path = os.path.join(self.cache_dir, "vectors.npy")
    self.records_path = os.path.join(self.cache_dir, "records.json")
    self.meta_path = os.path.join(self.cache_dir, "index_meta.json")

    self.vectors: np.ndarray | None = None
    self.records: list[dict] = []
    self.meta: dict = {}

    os.makedirs(self.cache_dir, exist_ok=True)
    self.load()

  # ---------- 載入／儲存 ----------
  def _reset(self) -> None:
    self.vectors = None
    self.records = []
    self.meta = {}

  def load(self) -> bool:
    """從磁碟載入；任何不一致都視為「沒有庫」，由呼叫端重建"""
    with self._lock:
      if not (
          os.path.exists(self.vectors_path)
          and os.path.exists(self.records_path)
          and os.path.exists(self.meta_path)
      ):
        self._reset()
        return False
      try:
        vecs = np.load(self.vectors_path, allow_pickle=False).astype(np.float32)
        with open(self.records_path, "r", encoding="utf-8") as f:
          recs = json.load(f)
        with open(self.meta_path, "r", encoding="utf-8") as f:
          meta = json.load(f)
        if (
            isinstance(recs, list)
            and vecs.ndim == 2
            and len(recs) == vecs.shape[0]
            and isinstance(meta, dict)
            and meta.get("schema") == SCHEMA_VERSION
        ):
          self.vectors = vecs
          self.records = recs
          self.meta = meta
          self.dim = vecs.shape[1]
          return True
        print("⚠️ 向量庫格式或筆數不一致（或是舊版格式），將重新建立")
      except Exception as e:
        print(f"⚠️ 載入向量庫失敗，將重新建立: {e}")
      self._reset()
      return False

  def save(self) -> None:
    """三個檔案都先寫成暫存檔，最後一起替換。"""
    with self._lock:
      vecs = (
          self.vectors
          if self.vectors is not None
          else np.empty((0, self.dim), dtype=np.float32)
      )
      self.meta["schema"] = SCHEMA_VERSION
      self.meta["dim"] = int(vecs.shape[1]) if vecs.ndim == 2 else self.dim
      self.meta["count"] = len(self.records)
      self.meta["saved_at"] = _now_iso()

      vec_tmp = self.vectors_path + ".tmp.npy"
      np.save(vec_tmp, vecs.astype(np.float32))
      rec_tmp = self.records_path + ".tmp"
      meta_tmp = self.meta_path + ".tmp"
      with open(rec_tmp, "w", encoding="utf-8") as f:
        json.dump(self.records, f, ensure_ascii=False)
      with open(meta_tmp, "w", encoding="utf-8") as f:
        json.dump(self.meta, f, ensure_ascii=False, indent=2)
      os.replace(vec_tmp, self.vectors_path)
      os.replace(rec_tmp, self.records_path)
      os.replace(meta_tmp, self.meta_path)

  def clear(self, persist: bool = True) -> None:
    with self._lock:
      self._reset()
      if persist:
        for p in (self.vectors_path, self.records_path, self.meta_path):
          if os.path.exists(p):
            os.remove(p)

  # ---------- 沿用既有向量 ----------
  def chunk_id(self, chunk: dict) -> str:
    """與 upsert_records 相同規則算出的紀錄 id（位置＋內容決定）"""
    fp = os.path.normpath(chunk.get("file_path", ""))
    inferred_zone, _ = infer_zone_and_subtopic(fp, self.knowledge_dir)
    zone = chunk.get("zone") or inferred_zone
    name = chunk.get("name", os.path.basename(fp))
    return _make_record_id(zone, fp, name, chunk.get("code_snippet", ""))

  def vectors_for_ids(self, ids: set[str]) -> dict[str, np.ndarray]:
    """取出已存在紀錄的向量（複本），讓內容沒變的區塊不必重新向量化"""
    with self._lock:
      if self.vectors is None or not self.records:
        return {}
      return {
          r["id"]: self.vectors[i].copy()
          for i, r in enumerate(self.records)
          if r.get("id") in ids
      }

  # ---------- 寫入 ----------
  @staticmethod
  def _normalize(mat: np.ndarray) -> np.ndarray:
    mat = np.asarray(mat, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True) + 1e-10
    return (mat / norms).astype(np.float32)

  def delete_by_file_path(self, file_path: str, persist: bool = False) -> int:
    """刪除指定來源檔案對應的所有向量與紀錄"""
    with self._lock:
      if not self.records or self.vectors is None:
        return 0
      norm_target = os.path.normpath(file_path)
      keep = [
          i
          for i, rec in enumerate(self.records)
          if os.path.normpath(rec.get("file_path", "")) != norm_target
      ]
      removed = len(self.records) - len(keep)
      if removed > 0:
        self.records = [self.records[i] for i in keep]
        self.vectors = (
            self.vectors[keep]
            if keep
            else np.empty((0, self.dim), dtype=np.float32)
        )
        if persist:
          self.save()
      return removed

  def upsert_records(
      self,
      chunks: list[dict],
      embeddings: np.ndarray,
      replace_similar: bool = True,  # 相容舊呼叫；不再做跨檔案相似替換
      similarity_threshold: float | None = None,  # 同上，忽略
      persist: bool = True,
      replace_file: bool = True,
  ) -> dict:
    """
    寫入紀錄。
    replace_file=True（重新索引整個檔案）：先刪掉這批 chunks 所屬檔案的舊紀錄。
    replace_file=False（單筆追加）：只更新 id 相同的紀錄，其餘不動。
    不同檔案的紀錄絕不會互相覆蓋。
    回傳 {"inserted", "replaced"}；replaced 指同 id 被更新的筆數。
    """
    if not chunks or embeddings is None:
      return {"inserted": 0, "replaced": 0}

    new_vecs = np.asarray(embeddings, dtype=np.float32)
    if new_vecs.ndim == 1:
      new_vecs = new_vecs.reshape(1, -1)
    if new_vecs.shape[0] != len(chunks):
      raise ValueError(
          f"chunks({len(chunks)}) 與 embeddings({new_vecs.shape[0]}) 筆數不符"
      )
    new_vecs = self._normalize(new_vecs)

    with self._lock:
      if self.vectors is None or len(self.records) == 0:
        self.dim = new_vecs.shape[1]
        self.vectors = np.empty((0, self.dim), dtype=np.float32)
        self.records = []
      elif new_vecs.shape[1] != self.vectors.shape[1]:
        raise ValueError(
            f"向量維度不符：庫內 {self.vectors.shape[1]}、新資料 {new_vecs.shape[1]}"
            "（是否換了 embedding 模型？請重建向量庫）"
        )

      if replace_file:
        for fp in {
            os.path.normpath(c.get("file_path", ""))
            for c in chunks
            if c.get("file_path")
        }:
          self.delete_by_file_path(fp, persist=False)

      id_to_idx = {r.get("id"): i for i, r in enumerate(self.records)}
      now_str = _now_iso()
      inserted, replaced = 0, 0
      append_records: list[dict] = []
      append_vecs: list[np.ndarray] = []
      append_ids: dict[str, int] = {}

      for i, chunk in enumerate(chunks):
        fp = os.path.normpath(chunk.get("file_path", ""))
        inferred_zone, inferred_sub = infer_zone_and_subtopic(fp, self.knowledge_dir)
        zone = chunk.get("zone") or inferred_zone
        subtopic = chunk.get("subtopic") or inferred_sub
        snippet = chunk.get("code_snippet", "")
        name = chunk.get("name", os.path.basename(fp))
        rid = _make_record_id(zone, fp, name, snippet)
        record = {
            "id": rid,
            "zone": zone,
            "subtopic": subtopic,
            "file_path": fp,
            "type": chunk.get("type", "document"),
            "name": name,
            "docstring": chunk.get("docstring", ""),
            "code_snippet": snippet,
            "content_hash": content_hash(snippet),
            "updated_at": now_str,
        }
        for extra in ("date", "url", "start_line", "end_line"):
          if chunk.get(extra) not in (None, ""):
            record[extra] = chunk[extra]

        if rid in id_to_idx:  # 已存在的相同紀錄：原地更新
          idx = id_to_idx[rid]
          self.records[idx] = record
          self.vectors[idx] = new_vecs[i]
          replaced += 1
        elif rid in append_ids:  # 同一批裡重複：後者覆蓋前者
          j = append_ids[rid]
          append_records[j] = record
          append_vecs[j] = new_vecs[i]
        else:
          append_ids[rid] = len(append_records)
          append_records.append(record)
          append_vecs.append(new_vecs[i])
          inserted += 1

      if append_records:
        self.records.extend(append_records)
        self.vectors = np.vstack([self.vectors, np.stack(append_vecs)])

      if persist:
        self.save()
      return {"inserted": inserted, "replaced": replaced}

  # ---------- 搜尋 ----------
  def search(
      self,
      query_vec: np.ndarray,
      top_k: int = 3,
      zone: str | None = None,
      subtopic: str | None = None,
      min_score: float | None = None,
      dedupe: bool = True,
      collapse_articles: bool = True,
  ) -> list[dict]:
    """
    餘弦相似度搜尋。
    min_score：低於此分數的結果不回傳（預設不過濾，由呼叫端依實際分數分布決定）。
    dedupe：內容完全相同的區塊（例如同一篇報導被複製進多個主題檔）只回傳一筆。
    collapse_articles：同一篇報導（同網址，或同標題）的多個段落／多份副本只回傳分數最高的一筆，
    避免 top_k 被同一篇文章佔滿。程式碼區塊不受影響。
    """
    with self._lock:
      if self.vectors is None or len(self.records) == 0:
        return []
      if zone is None and subtopic is None:
        cand = np.arange(len(self.records))
      else:
        cand = np.array(
            [
                i
                for i, rec in enumerate(self.records)
                if (zone is None or rec.get("zone") == zone)
                and (subtopic is None or rec.get("subtopic") == subtopic)
            ],
            dtype=int,
        )
      if cand.size == 0:
        return []

      q = np.asarray(query_vec, dtype=np.float32).reshape(-1)
      q = q / (np.linalg.norm(q) + 1e-10)
      sims = self.vectors[cand] @ q
      order = np.argsort(-sims)

      results: list[dict] = []
      seen_hashes: set[str] = set()
      seen_articles: set[str] = set()
      for pos in order:
        score = float(sims[int(pos)])
        if min_score is not None and score < min_score:
          break
        rec = self.records[int(cand[int(pos)])]
        if dedupe:
          h = rec.get("content_hash") or content_hash(rec.get("code_snippet", ""))
          if h in seen_hashes:
            continue
          seen_hashes.add(h)
        if collapse_articles:
          key = _article_key(rec)
          if key is not None:
            if key in seen_articles:
              continue
            seen_articles.add(key)
        results.append({"score": score, "chunk": rec})
        if len(results) >= top_k:
          break
      return results