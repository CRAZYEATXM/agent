import json
import os
import threading

# 在匯入 sentence_transformers 之前設定：關掉 Windows 沒有 symlink 權限時的長篇警告，
# 以及模型下載進度條（模型下載過一次後就不會再出現）
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

import numpy as np
from sentence_transformers import SentenceTransformer

from code_parser import CodeParser
from doc_parser import DocParser
from vector_db import SKIP_DIR_NAMES, LocalVectorDB, infer_zone_and_subtopic

# 預設用多語言模型（中文筆記）。第一次使用會下載模型；下載失敗時退回英文模型並提示。
DEFAULT_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
FALLBACK_MODEL = "all-MiniLM-L6-v2"
# 搜尋分數門檻（只針對預設的多語言模型，依實測：無關問題最高約 0.21，相關問題最高約 0.42～0.57）。
# 其他模型的分數分布不同，沒有校準過就不設門檻。呼叫 search(min_score=...) 可個別覆蓋。
DEFAULT_MIN_SCORE = 0.30
# 送進模型的文字長度上限（token）。區塊也是照這個長度切的。
MAX_SEQ_LENGTH = 256
# 一個區塊送去向量化的字元上限（原文仍完整存在紀錄裡）
EMBED_TEXT_CHARS = 1200


class CodeRetriever:
  """知識檢索器：負責掃描 knowledge/ 三大區（web / code / memory）並交由 LocalVectorDB 管理"""

  def __init__(
      self,
      knowledge_dir: str = "knowledge",
      cache_dir: str = ".agent_memory",
      model_name: str = DEFAULT_MODEL,
      similarity_threshold: float = 0.85,  # 相容舊呼叫；不再用於跨檔案替換
  ):
    self.knowledge_dir = os.path.normpath(knowledge_dir)
    self.cache_dir = os.path.normpath(cache_dir)
    self._lock = threading.RLock()
    self.model, self.model_name = self._load_model(model_name)
    self.default_min_score = (
        DEFAULT_MIN_SCORE if self.model_name == DEFAULT_MODEL else None
    )

    os.makedirs(self.knowledge_dir, exist_ok=True)
    for zone_name in ("web", "code", "memory"):
      os.makedirs(os.path.join(self.knowledge_dir, zone_name), exist_ok=True)

    self.db = LocalVectorDB(
        cache_dir=self.cache_dir,
        knowledge_dir=self.knowledge_dir,
        similarity_threshold=similarity_threshold,
    )

  @staticmethod
  def _load_model(model_name: str):
    print(f"正在載入本地 Embedding 模型: {model_name} ...")
    try:
      model = SentenceTransformer(model_name)
      used = model_name
    except Exception as e:
      if model_name == FALLBACK_MODEL:
        raise
      print(f"⚠️ 載入 {model_name} 失敗（{e}），改用 {FALLBACK_MODEL}（中文效果較差）")
      model = SentenceTransformer(FALLBACK_MODEL)
      used = FALLBACK_MODEL
    try:
      model.max_seq_length = MAX_SEQ_LENGTH
    except Exception:
      pass
    return model, used

  @property
  def chunks(self) -> list[dict]:
    return self.db.records

  # ---------- 掃描與解析 ----------
  def scan_knowledge_folder(self) -> list[str]:
    target_files = []
    for root, dirs, files in os.walk(self.knowledge_dir):
      # 分類報告、隱藏資料夾、快取不是知識內容
      dirs[:] = [
          d for d in dirs
          if d not in SKIP_DIR_NAMES and not d.startswith(".") and d != "__pycache__"
      ]
      for file in files:
        if file.startswith("."):
          continue
        if file.endswith((".py", ".md", ".txt")):
          target_files.append(os.path.normpath(os.path.join(root, file)))
    return sorted(target_files)

  def _parse_single_file(self, fp: str) -> list[dict]:
    zone, subtopic = infer_zone_and_subtopic(fp, self.knowledge_dir)
    parsed_chunks: list[dict] = []
    if fp.endswith(".py"):
      parsed_chunks = CodeParser(fp).parse()
    elif fp.endswith((".md", ".txt")):
      parsed_chunks = DocParser(fp).parse()

    for ch in parsed_chunks:
      ch.setdefault("zone", zone)
      ch.setdefault("subtopic", subtopic)
    return parsed_chunks

  def _chunks_to_texts(self, chunks: list[dict]) -> list[str]:
    """
    送去向量化的文字。刻意不放檔案路徑與 Zone 之類每個區塊都一樣的標頭，
    否則所有區塊的向量都會被共同的標頭拉近，相似度分數失去鑑別力。
    """
    texts = []
    for chunk in chunks:
      head = f"{chunk.get('type', '')} {chunk.get('name', '')}".strip()
      doc = chunk.get("docstring", "")
      body = chunk.get("code_snippet", "")
      text = "\n".join(p for p in (head, doc, body) if p)
      texts.append(text[:EMBED_TEXT_CHARS])
    return texts

  def _encode(self, texts: list[str]) -> np.ndarray:
    return np.asarray(
        self.model.encode(texts, show_progress_bar=False), dtype=np.float32
    )

  # ---------- manifest ----------
  def _manifest_path(self) -> str:
    return os.path.join(self.cache_dir, "manifest.json")

  def _load_manifest(self) -> dict:
    path = self._manifest_path()
    if os.path.exists(path):
      try:
        with open(path, "r", encoding="utf-8") as f:
          data = json.load(f)
          if isinstance(data, dict):
            return data
      except Exception:
        pass
    return {}

  def _save_manifest(self, mtimes: dict) -> None:
    path = self._manifest_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
      json.dump(mtimes, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

  # ---------- 同步 ----------
  def initialize_memory(self):
    """啟動增量同步：處理刪除檔、新增/修改檔，並同步至向量庫"""
    with self._lock:
      # 換了 embedding 模型：舊向量不能和新向量混用，整個重建
      stored_model = self.db.meta.get("model_name")
      if self.db.records and stored_model != self.model_name:
        print(
            f"🔁 Embedding 模型由 {stored_model or '未知'} 改為 {self.model_name}，"
            "重建整個向量庫"
        )
        self.db.clear(persist=True)
        self._save_manifest({})

      has_db = self.db.vectors is not None and len(self.db.records) > 0
      # 向量庫是空的或剛重建時，manifest 的紀錄不可信，全部重新索引
      old_manifest = self._load_manifest() if has_db else {}

      current_files = self.scan_knowledge_folder()
      current_mtimes = {fp: os.path.getmtime(fp) for fp in current_files}

      files_to_index = [
          fp for fp in current_files if old_manifest.get(fp) != current_mtimes[fp]
      ]
      deleted_files = set(old_manifest) - set(current_files)

      if has_db and not files_to_index and not deleted_files:
        print(
            f"✅ 記憶已是最新狀態，共 {len(self.db.records)} 個區塊，無需重新向量化！"
        )
        return

      changed = False
      for del_fp in deleted_files:
        if self.db.delete_by_file_path(del_fp, persist=False) > 0:
          changed = True

      parsed: dict[str, list[dict]] = {}
      failed: set[str] = set()
      if files_to_index:
        print(f"📂 偵測到 {len(files_to_index)} 個新增或已修改檔案，正在解析...")
      for fp in files_to_index:
        try:
          parsed[fp] = self._parse_single_file(fp)
        except Exception as e:
          # 例如編輯到一半的 .py 有語法錯誤：保留舊紀錄，下次啟動再試，不影響其他檔案
          print(f"⚠️ 解析失敗，略過 {fp}：{type(e).__name__}: {e}")
          failed.add(fp)

      new_chunks = [ch for fp in parsed for ch in parsed[fp]]
      try:
        embeddings = None
        if new_chunks:
          texts = self._chunks_to_texts(new_chunks)
          # 內容沒變的區塊（同檔案、同標題、同內文）沿用舊向量，只重算真正新的
          ids = [self.db.chunk_id(c) for c in new_chunks]
          reuse = self.db.vectors_for_ids(set(ids))
          todo = [i for i, rid in enumerate(ids) if rid not in reuse]
          print(
              f"🔄 正在將 {len(todo)} 個新/更新區塊轉為向量"
              f"（{len(new_chunks) - len(todo)} 個內容未變，沿用舊向量）..."
          )
          enc = self._encode([texts[i] for i in todo]) if todo else None
          dim = enc.shape[1] if enc is not None else next(iter(reuse.values())).shape[0]
          embeddings = np.empty((len(new_chunks), dim), dtype=np.float32)
          for k, i in enumerate(todo):
            embeddings[i] = enc[k]
          for i, rid in enumerate(ids):
            if rid in reuse:
              embeddings[i] = reuse[rid]

        # 最後一步才換資料：刪舊紀錄（含「新版沒有任何區塊」的檔案）與寫入新紀錄在同一把鎖內完成，
        # 背景同步時搜尋不會看到「檔案暫時消失」的狀態
        with self.db._lock:
          for fp in parsed:
            if self.db.delete_by_file_path(fp, persist=False) > 0:
              changed = True
          if new_chunks:
            stats = self.db.upsert_records(
                chunks=new_chunks, embeddings=embeddings, persist=False
            )
            changed = True
            print(
                f"💾 向量庫更新完成：新增 {stats['inserted']} 筆、更新 {stats['replaced']} 筆"
                f"（目前共 {len(self.db.records)} 個區塊）"
            )
      except Exception as e:
        # 向量化失敗：記憶體中的庫可能已被改動，重新從磁碟載入，manifest 維持原樣，下次重試
        print(f"❌ 向量化失敗：{type(e).__name__}: {e}；本次不更新向量庫")
        self.db.load()
        return

      self.db.meta["model_name"] = self.model_name
      self.db.meta["last_updated_files"] = len(current_files)
      if changed or not os.path.exists(self._manifest_path()):
        self.db.save()
      # 解析失敗的檔案不寫進 manifest，下次啟動會再試
      manifest = {fp: m for fp, m in current_mtimes.items() if fp not in failed}
      self._save_manifest(manifest)

  # ---------- 單筆寫入 ----------
  def add_knowledge_chunk(
      self,
      content: str,
      name: str,
      file_path: str,
      zone: str = "web",
      subtopic: str = "default",
      chunk_type: str = "web_note",
      docstring: str = "",
  ) -> dict:
    """
    外部（網路知識存檔、記憶寫入）直接追加一筆。
    只新增或更新這一筆，不會動到同檔案的其他區塊，也不改 manifest：
    該檔案之後若被修改，下次啟動時會整個重新索引並取代這筆。
    """
    chunk = {
        "file_path": os.path.normpath(file_path),
        "type": chunk_type,
        "name": name,
        "docstring": docstring or f"{zone} knowledge ({subtopic})",
        "code_snippet": content,
        "zone": zone,
        "subtopic": subtopic,
    }
    with self._lock:
      vec = self._encode(self._chunks_to_texts([chunk]))
      stats = self.db.upsert_records(
          chunks=[chunk], embeddings=vec, persist=False, replace_file=False
      )
      self.db.meta["model_name"] = self.model_name
      self.db.save()
      return stats

  # ---------- 搜尋 ----------
  def search(
      self,
      query: str,
      top_k: int = 3,
      zone: str | None = None,
      subtopic: str | None = None,
      min_score: float | None = None,
  ) -> list[dict]:
    if self.db.vectors is None or len(self.db.records) == 0:
      return []
    if min_score is None:
      min_score = self.default_min_score
    query_vector = self._encode([query])[0]
    return self.db.search(
        query_vec=query_vector,
        top_k=top_k,
        zone=zone,
        subtopic=subtopic,
        min_score=min_score,
    )