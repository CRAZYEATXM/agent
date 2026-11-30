import json
import os
from code_parser import CodeParser
from doc_parser import DocParser
import numpy as np
from sentence_transformers import SentenceTransformer
from vector_db import LocalVectorDB, infer_zone_and_subtopic


class CodeRetriever:
  """知識檢索器：負責掃描 knowledge/ 三大區（web / code / memory）並交由 LocalVectorDB 管理"""

  def __init__(
      self,
      knowledge_dir: str = "knowledge",
      cache_dir: str = ".agent_memory",
      model_name: str = "all-MiniLM-L6-v2",
      similarity_threshold: float = 0.85,
  ):
    self.knowledge_dir = os.path.normpath(knowledge_dir)
    self.cache_dir = os.path.normpath(cache_dir)
    print(f"正在載入本地 Embedding 模型: {model_name} ...")
    self.model = SentenceTransformer(model_name)

    os.makedirs(self.knowledge_dir, exist_ok=True)
    for zone_name in ("web", "code", "memory"):
      os.makedirs(os.path.join(self.knowledge_dir, zone_name), exist_ok=True)

    self.db = LocalVectorDB(
        cache_dir=self.cache_dir,
        knowledge_dir=self.knowledge_dir,
        similarity_threshold=similarity_threshold,
    )

  @property
  def chunks(self) -> list[dict]:
    return self.db.records

  def scan_knowledge_folder(self) -> list[str]:
    target_files = []
    for root, _, files in os.walk(self.knowledge_dir):
      for file in files:
        if file.endswith((".py", ".md", ".txt")):
          full_path = os.path.normpath(os.path.join(root, file))
          target_files.append(full_path)
    return sorted(target_files)

  def _parse_single_file(self, fp: str) -> list[dict]:
    zone, subtopic = infer_zone_and_subtopic(fp, self.knowledge_dir)
    parsed_chunks = []
    if fp.endswith(".py"):
      parsed_chunks = CodeParser(fp).parse()
    elif fp.endswith((".md", ".txt")):
      parsed_chunks = DocParser(fp).parse()

    for ch in parsed_chunks:
      ch.setdefault("zone", zone)
      ch.setdefault("subtopic", subtopic)
    return parsed_chunks

  def _chunks_to_texts(self, chunks: list[dict]) -> list[str]:
    texts = []
    for chunk in chunks:
      zone = chunk.get("zone", "code")
      subtopic = chunk.get("subtopic", "default")
      text = (
          f"Zone: {zone} | Subtopic: {subtopic}\n"
          f"File: {chunk['file_path']}\nType: {chunk['type']}\nName:"
          f" {chunk['name']}\nDocstring: {chunk['docstring']}\nContent:\n{chunk['code_snippet']}"
      )
      texts.append(text)
    return texts

  def _load_manifest(self) -> dict:
    manifest_path = os.path.join(self.cache_dir, "manifest.json")
    if os.path.exists(manifest_path):
      try:
        with open(manifest_path, "r", encoding="utf-8") as f:
          data = json.load(f)
          if isinstance(data, dict):
            return data
      except Exception:
        pass
    return {}

  def _save_manifest(self, mtimes: dict) -> None:
    manifest_path = os.path.join(self.cache_dir, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
      json.dump(mtimes, f, ensure_ascii=False, indent=2)

  def initialize_memory(self):
    """啟動增量同步：處理刪除檔、新增/修改檔，並同步至自有向量庫"""
    old_manifest = self._load_manifest()
    has_db = self.db.vectors is not None and len(self.db.records) > 0

    current_files = self.scan_knowledge_folder()
    current_mtimes = {fp: os.path.getmtime(fp) for fp in current_files}

    unchanged_files = {
        fp
        for fp, mtime in current_mtimes.items()
        if fp in old_manifest and old_manifest[fp] == mtime
    }
    files_to_index = [fp for fp in current_files if fp not in unchanged_files]
    deleted_files = set(old_manifest.keys()) - set(current_files)

    if has_db and not files_to_index and not deleted_files:
      print(
          f"✅ 記憶已是最新狀態，共 {len(self.db.records)} 個區塊，無需重新向量化！"
      )
      return

    changed_flag = False
    for del_fp in deleted_files:
      removed = self.db.delete_by_file_path(del_fp, persist=False)
      if removed > 0:
        changed_flag = True

    new_chunks = []
    if files_to_index:
      print(f"📂 偵測到 {len(files_to_index)} 個新增或已修改檔案，正在解析...")
      for fp in files_to_index:
        new_chunks.extend(self._parse_single_file(fp))

    if new_chunks:
      texts_to_embed = self._chunks_to_texts(new_chunks)
      print(f"🔄 正在將 {len(texts_to_embed)} 個新/更新區塊轉為向量...")
      new_emb_list = self.model.encode(texts_to_embed, show_progress_bar=False)
      new_embeddings = np.asarray(new_emb_list, dtype=np.float32)

      # 對同一批新檔案中同 file_path 的多塊，避免互相誤替換；不同檔案則比對相似度替換
      stats = self.db.upsert_records(
          chunks=new_chunks,
          embeddings=new_embeddings,
          replace_similar=True,
          persist=False,
      )
      changed_flag = True
      print(
          f"💾 向量庫更新完成：新增 {stats['inserted']} 筆、替換 {stats['replaced']} 筆"
          f"（目前共 {len(self.db.records)} 個區塊）"
      )
    elif changed_flag:
      self.db.save()

    if changed_flag or not os.path.exists(
        os.path.join(self.cache_dir, "manifest.json")
    ):
      self.db.meta["last_updated_files"] = len(current_files)
      self.db.save()
      self._save_manifest(current_mtimes)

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
    """提供外部（例如網路知識存檔或記憶寫入）直接寫入並自動做相似替換"""
    chunk = {
        "file_path": os.path.normpath(file_path),
        "type": chunk_type,
        "name": name,
        "docstring": docstring or f"{zone} knowledge ({subtopic})",
        "code_snippet": content,
        "zone": zone,
        "subtopic": subtopic,
    }
    text = self._chunks_to_texts([chunk])[0]
    vec = np.asarray(self.model.encode([text])[0], dtype=np.float32)
    stats = self.db.upsert_records(
        chunks=[chunk],
        embeddings=vec,
        replace_similar=True,
        persist=True,
    )
    if os.path.exists(chunk["file_path"]):
      mtimes = self._load_manifest()
      mtimes[chunk["file_path"]] = os.path.getmtime(chunk["file_path"])
      self._save_manifest(mtimes)
    return stats

  def search(
      self,
      query: str,
      top_k: int = 3,
      zone: str | None = None,
      subtopic: str | None = None,
  ) -> list[dict]:
    if self.db.vectors is None or len(self.db.records) == 0:
      return []
    query_vector = self.model.encode([query])[0].astype(np.float32)
    return self.db.search(
        query_vec=query_vector,
        top_k=top_k,
        zone=zone,
        subtopic=subtopic,
    )