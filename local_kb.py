import os
import re
from datetime import date
from typing import Optional

from kb_common import URL_PATTERN, canonical_url

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".json", ".csv", ".log"}
_NON_CJK_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+(?:\.[a-z0-9_]+)*")
_CJK_BLOCK_PATTERN = re.compile(r"[\u4e00-\u9fff]+")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_TRAILING_QUESTION_RE = re.compile(
    r"(?:怎麼算的|怎麼做的|怎麼用|是什麼|什麼是|負責什麼|幹嘛|幹麼|的原理|的步驟|有哪些|嗎|呢|呀)$"
)
_STOPWORDS = {
    "什麼",
    "怎麼",
    "如何",
    "為什麼",
    "哪裡",
    "哪些",
    "這個",
    "那個",
    "可以",
    "請問",
    "一下",
    "用途",
    "功能",
    "幹嘛",
    "幹麼",
    "意思",
    "目前",
    "現在",
}


# 時間敏感詞：代表「想看最新的」，是軟偏好，不是字面上的「只限當天」。
# 時間意圖交給「日期視窗」處理，不再拿來做關鍵字比對。
# 「最近(?!鄰)」避免誤傷「最近鄰搜尋」這類向量檢索詞彙。
_TIME_WORDS_RE = re.compile(
    r"今日|今天|今早|今晚|本日|最新|最近(?!鄰)|近期|近日|剛剛|剛才|這幾天|這兩天"
)
# 片段開頭的發布日期，例如 【2026-11-30】 或 [2026-12-02]
_CHUNK_DATE_RE = re.compile(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})")
_CHUNK_DATE_SCAN_CHARS = 80  # 只看開頭，避免誤抓內文裡提到的其他日期
# 視窗以「距今天數」表示：當日 → 近 48 小時（今天+昨天）→ 近 7 天
DEFAULT_RECENCY_WINDOWS_DAYS = (0, 1, 7)

# kb_ingest 寫入的網路資料區塊（暫存檔與分類後的主題檔都是這個格式）：
#   <!-- kb_sig:xxxx -->
#   ## [YYYY-MM-DD] 標題
#   - 來源：網址 / - 摘要：內文
_KB_SIG_SPLIT_RE = re.compile(r"<!--\s*kb_sig:([a-zA-Z0-9_-]+)\s*-->")
_ENTRY_HEAD_RE = re.compile(r"^##\s*\[(20\d{2}-\d{2}-\d{2})\]\s*(.*)$", re.MULTILINE)
_ENTRY_SRC_RE = re.compile(r"^-\s*來源：\s*(.+)$", re.MULTILINE)
_ENTRY_SUMMARY_RE = re.compile(r"^-\s*摘要：\s*(.+)$", re.MULTILINE)
_SKIP_DIRS = {"classify_reports"}  # proactive_kb 產生的分類整理報告
_SKIP_FILES = {"topics.json"}  # 分類主題設定
_ENTRY_PIECE_CHARS = 380  # 文章摘要每段長度（另外會在每段前面帶上標題與日期）
_ENTRY_TITLE_CHARS = 80



def _extract_tokens(text: str) -> list[str]:
  """提取查詢或片段中的關鍵詞彙（保留檔名、英文詞彙與中文字詞/短片語）"""
  if not text:
    return []

  lower_text = text.lower()
  tokens: list[str] = []
  seen: set[str] = set()

  def _add(tok: str) -> None:
    t = tok.strip()
    if not t or t in _STOPWORDS or t in seen:
      return
    seen.add(t)
    tokens.append(t)

  # 1. 保留英文詞彙、數字與帶副檔名的檔名（如 code_parser.py、numpy）
  for raw in _NON_CJK_TOKEN_PATTERN.findall(lower_text):
    if len(raw) >= 2 or "." in raw:
      _add(raw)

  # 2. 處理連續中文字區塊：先去掉常見問句尾巴，再產生 2~4 字片語與單字保底
  for block in _CJK_BLOCK_PATTERN.findall(lower_text):
    trimmed = _TRAILING_QUESTION_RE.sub("", block).strip()
    candidates = [block]
    if trimmed and trimmed != block:
      candidates.append(trimmed)

    for cand in candidates:
      if len(cand) >= 2:
        _add(cand)
      # 切出 2~3 字子詞，提高「向量檢索」這類詞彙的命中率
      for n in (3, 2):
        if len(cand) >= n:
          for i in range(len(cand) - n + 1):
            _add(cand[i : i + n])

    for ch in block:
      _add(ch)

  return tokens


def _split_chunks(content: str, max_chunk_chars: int = 450) -> list[str]:
  """將文件內容依空行或條列切分成小片段，避免整份檔案塞爆上下文"""
  without_comments = _HTML_COMMENT_RE.sub("", content)
  normalized = without_comments.replace("\r\n", "\n").strip()
  if not normalized:
    return []

  raw_blocks = re.split(r"\n\s*\n+", normalized)
  chunks: list[str] = []
  for block in raw_blocks:
    b = block.strip()
    if not b:
      continue
    if len(b) <= max_chunk_chars:
      chunks.append(b)
      continue
    current = ""
    for line in b.splitlines():
      candidate = f"{current}\n{line}".strip() if current else line.strip()
      if len(candidate) <= max_chunk_chars:
        current = candidate
      else:
        if current:
          chunks.append(current)
        current = line.strip()[:max_chunk_chars]
    if current:
      chunks.append(current)
  return chunks


def _score_chunk(query_lower: str, tokens: list[str], chunk: str) -> float:
  """計算查詢與筆記片段的相關度分數"""
  chunk_lower = chunk.lower()
  score = 0.0

  cleaned_query = re.sub(r"[?？!！。，、\s]+$", "", query_lower).strip()
  if cleaned_query and cleaned_query in chunk_lower:
    score += 5.0

  for tok in tokens:
    if tok in chunk_lower:
      if "." in tok or re.fullmatch(r"[a-z0-9_]{2,}", tok):
        score += 3.0
      elif len(tok) >= 3:
        score += 2.5
      elif len(tok) == 2:
        score += 2.0
      else:
        score += 0.25

  return score


def _is_time_sensitive(query: str) -> bool:
  """查詢是否帶有「今日／最新／最近」這類時間偏好"""
  return bool(_TIME_WORDS_RE.search(query))


def _strip_time_words(query: str) -> str:
  """移除時間詞，只留主題詞做關鍵字比對（全是時間詞時保留原句）"""
  stripped = _TIME_WORDS_RE.sub("", query).strip()
  return stripped or query


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
  try:
    return date(y, m, d)
  except ValueError:
    return None


def _parse_chunk_date(chunk: str) -> Optional[date]:
  """從片段開頭解析發布日期；解析不到回傳 None（視為無日期的筆記）"""
  m = _CHUNK_DATE_RE.search(chunk[:_CHUNK_DATE_SCAN_CHARS])
  if not m:
    return None
  return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _age_label(age_days: int) -> str:
  if age_days <= 0:
    return "今日"
  if age_days == 1:
    return "昨日"
  return f"{age_days}天前"


def _split_long_text(text: str, limit: int) -> list[str]:
  """依句號等標點切成不超過 limit 字的片段；單句過長才硬切。不丟棄任何內容"""
  text = text.strip()
  if not text:
    return []
  if len(text) <= limit:
    return [text]

  pieces: list[str] = []
  cur = ""
  for sent in re.split(r"(?<=[。！？!?；;])", text):
    while len(sent) > limit:
      if cur:
        pieces.append(cur)
        cur = ""
      pieces.append(sent[:limit])
      sent = sent[limit:]
    if len(cur) + len(sent) <= limit:
      cur += sent
    else:
      if cur:
        pieces.append(cur)
      cur = sent
  if cur:
    pieces.append(cur)
  return pieces


def _parse_kb_entries(content: str) -> Optional[tuple[str, list[dict]]]:
  """
  把含 kb_sig 區塊的檔案拆成 (一般文字, [文章條目])。
  沒有 kb_sig 區塊回傳 None；格式不符的區塊併入一般文字，不會憑空消失。
  """
  parts = _KB_SIG_SPLIT_RE.split(content)
  if len(parts) < 3:
    return None

  plain_parts = [parts[0]]
  entries: list[dict] = []
  for i in range(1, len(parts) - 1, 2):
    sig, body = parts[i], parts[i + 1]
    head = _ENTRY_HEAD_RE.search(body)
    summ = _ENTRY_SUMMARY_RE.search(body)
    if not head and not summ:
      plain_parts.append(body)
      continue

    url = ""
    src = _ENTRY_SRC_RE.search(body)
    if src:
      m = URL_PATTERN.search(src.group(1))
      url = m.group(0).rstrip(".,;:") if m else ""

    d = None
    if head:
      y, mo, dd = head.group(1).split("-")
      d = _safe_date(int(y), int(mo), int(dd))

    entries.append({
        "sig": sig,
        "date": d,
        "title": head.group(2).strip() if head else "",
        "url": url,
        "summary": summ.group(1).strip() if summ else "",
        # 同一篇文章（含複製到多個主題檔、或舊版重複收錄）用網址歸成同一個鍵
        "key": canonical_url(url) or f"sig:{sig}",
    })

  return "\n\n".join(plain_parts), entries


def _entry_chunks(entry: dict) -> list[str]:
  """一篇文章切成多個片段；每個片段都帶標題、日期與網址，完整保留摘要"""
  title = entry["title"][:_ENTRY_TITLE_CHARS]
  d = entry["date"]
  head = f"## [{d.isoformat()}] {title}" if d else f"## {title}"
  if entry["url"]:
    head += f"\n- 來源：{entry['url']}"
  pieces = _split_long_text(entry["summary"], _ENTRY_PIECE_CHARS) or [""]
  return [f"{head}\n- 摘要：{p}".rstrip() for p in pieces]


def _iter_records(knowledge_dir: str):
  """走訪知識庫，產生可評分的片段紀錄：path / text / date / key / entry"""
  for root, dirs, files in os.walk(knowledge_dir):
    # 分類報告、主題設定、隱藏檔不是知識內容：報告每行都帶日期與標題，
    # 不排除的話會被當成一篇「沒有網址的新聞」混進結果
    dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
    for filename in sorted(files):
      if filename.startswith(".") or filename in _SKIP_FILES:
        continue
      ext = os.path.splitext(filename)[1].lower()
      if ext not in SUPPORTED_EXTENSIONS:
        continue
      file_path = os.path.join(root, filename)
      try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
          content = f.read()
      except Exception as e:
        print(f"[KB_DEBUG] read err {file_path}: {e!r}", flush=True)
        continue

      parsed = _parse_kb_entries(content)
      plain, entries = (content, []) if parsed is None else parsed

      for chunk in _split_chunks(plain):
        yield {
            "path": file_path,
            "text": chunk,
            "date": _parse_chunk_date(chunk),
            "key": None,
            "entry": None,
        }
      for entry in entries:
        for text in _entry_chunks(entry):
          yield {
              "path": file_path,
              "text": text,
              "date": entry["date"],
              "key": entry["key"],
              "entry": entry,
          }


def _scan_records(search_text: str, knowledge_dir: str):
  """對所有片段評分，回傳 (tokens, 依分數由高到低的紀錄)"""
  query_lower = search_text.lower()
  tokens = _extract_tokens(search_text)
  scored: list[dict] = []
  for rec in _iter_records(knowledge_dir):
    score = _score_chunk(query_lower, tokens, rec["text"])
    if score > 0:
      rec["score"] = score
      scored.append(rec)
  scored.sort(key=lambda r: r["score"], reverse=True)
  return tokens, scored


def _select_recent(
    scored: list[dict],
    today: date,
    top_k: int,
    windows: tuple[int, ...],
    min_relevance: float,
) -> tuple[list[tuple[dict, int]], Optional[int]]:
  """
  依日期視窗逐級放寬：先看當日，不足 top_k 篇就放寬到下一級，直到湊滿或用完所有視窗。

  - 以「文章」計數：同一篇的多個片段、複製在多個檔案的同一篇、重複收錄的同一網址都只算一篇。
  - 只有帶日期且相關度 >= min_relevance 的候選會被計入，
    避免只沾到單一單字的片段把視窗灌滿。
  - 回傳 ([(紀錄, 距今天數)], 實際使用的視窗天數)，已排成「越新越前、同日分數高者在前」。
  - 完全沒有帶日期的候選時回傳 ([], None)，由呼叫端退回原本的排序方式；
    有帶日期的候選但全都超出最大視窗時回傳 ([], 最大視窗)。
  """
  windows = tuple(sorted(set(windows))) or DEFAULT_RECENCY_WINDOWS_DAYS

  best: dict[str, dict] = {}  # scored 已依分數排序，先出現的就是該篇最佳片段
  for rec in scored:
    if rec["score"] < min_relevance or rec["date"] is None:
      continue
    key = rec["key"] or f"text:{rec['text']}"
    if key not in best:
      best[key] = rec

  if not best:
    return [], None

  # 未來日期（時鐘或時區誤差）視為今日
  dated = [(rec, max(0, (today - rec["date"]).days)) for rec in best.values()]

  chosen: list[tuple[dict, int]] = []
  used_window = windows[-1]
  for w in windows:
    chosen = [item for item in dated if item[1] <= w]
    used_window = w
    if len(chosen) >= top_k:
      break

  chosen.sort(key=lambda item: (item[1], -item[0]["score"]))
  return chosen, used_window


def search_local_knowledge(
    query: str,
    knowledge_dir: str = "knowledge",
    top_k: int = 3,
    max_chars: int = 700,
    today: Optional[date] = None,
    recency_windows_days: tuple[int, ...] = DEFAULT_RECENCY_WINDOWS_DAYS,
    min_relevance: float = 2.0,
) -> str:
  """
  獨立查詢本地知識庫（預設讀取 knowledge/ 下的文字/Markdown 檔案），
  不依賴 CodeAgent 的寫程式任務流程。

  查詢帶有「今日／最新／最近」等時間詞時，改走日期視窗逐級放寬
  （recency_windows_days，預設當日 → 今昨兩天 → 近 7 天，以文章計數），
  並在每筆結果加上【新鮮度】標籤；其餘查詢行為與原本相同。
  today 可注入固定日期方便測試，預設為本機今天。
  """
  q = (query or "").strip()
  if not q or not os.path.isdir(knowledge_dir):
    print(
        "[KB_DEBUG] missing query or dir:",
        repr(q),
        os.path.abspath(knowledge_dir),
        "exists=",
        os.path.isdir(knowledge_dir),
        flush=True,
    )
    return ""

  time_sensitive = _is_time_sensitive(q)
  # 時間意圖交給日期視窗處理，關鍵字比對只用剩下的主題詞
  search_text = _strip_time_words(q) if time_sensitive else q
  tokens, scored = _scan_records(search_text, knowledge_dir)
  print(
      "[KB_DEBUG]",
      os.path.abspath(knowledge_dir),
      "tokens=",
      tokens[:10],
      "top_score=",
      scored[0]["score"] if scored else 0,
      flush=True,
  )

  if not scored:
    return ""

  # (檔案, 片段, 距今天數)；距今天數為 None 代表不套用日期視窗
  ranked: list[tuple[str, str, Optional[int]]] = [
      (r["path"], r["text"], None) for r in scored
  ]
  if time_sensitive:
    chosen, used_window = _select_recent(
        scored,
        today or date.today(),
        top_k,
        recency_windows_days,
        min_relevance,
    )
    print(
        "[KB_DEBUG][RECENCY] window_days=",
        used_window,
        "hits=",
        len(chosen),
        flush=True,
    )
    # 知識庫裡有帶日期的候選 → 以日期視窗結果為準（視窗內沒有就回空，交給網路搜尋）；
    # 完全沒有帶日期的候選（純筆記）→ 維持原本的分數排序
    if used_window is not None:
      ranked = [(r["path"], r["text"], age) for r, age in chosen]

  parts: list[str] = []
  used_chars = 0
  seen_chunks: set[str] = set()

  for file_path, chunk, age in ranked[: top_k * 2]:
    if chunk in seen_chunks:
      continue
    seen_chunks.add(chunk)
    if age is None:
      entry = f"[{file_path}]\n{chunk}"
    else:
      entry = f"[{file_path}]\n【新鮮度：{_age_label(age)}】\n{chunk}"
    if parts and used_chars + len(entry) + 2 > max_chars:
      break
    parts.append(entry[:max_chars])
    used_chars += len(entry) + 2
    if len(parts) >= top_k:
      break

  return "\n\n".join(parts).strip()


def search_recent_entries(
    query: str,
    knowledge_dir: str = "knowledge",
    top_k: int = 8,
    today: Optional[date] = None,
    recency_windows_days: tuple[int, ...] = (7,),
    min_relevance: float = 2.0,
) -> list[dict]:
  """
  回傳「文章層級」的近期結果（給需要自行組合證據的呼叫端，例如新聞證據卡片）。
  每筆含 date / age_days / title / url / summary / path / key / score；
  只回傳帶日期的文章，同一篇只出現一次，依「越新越前」排序。
  預設一次取回 7 天內的候選，日期視窗的逐級放寬交給呼叫端在合併其他來源後再做。
  """
  q = (query or "").strip()
  if not q or not os.path.isdir(knowledge_dir):
    return []

  _, scored = _scan_records(_strip_time_words(q), knowledge_dir)
  chosen, used_window = _select_recent(
      scored,
      today or date.today(),
      top_k,
      recency_windows_days,
      min_relevance,
  )
  print(
      "[KB_DEBUG][RECENT_ENTRIES] window_days=",
      used_window,
      "hits=",
      len(chosen),
      flush=True,
  )

  results: list[dict] = []
  for rec, age in chosen[:top_k]:
    entry = rec["entry"]
    if entry:
      title, url, summary = entry["title"], entry["url"], entry["summary"]
    else:  # 沒有 kb_sig 格式的一般筆記：用第一行當標題
      summary = rec["text"]
      title = summary.splitlines()[0][:_ENTRY_TITLE_CHARS] if summary else ""
      url = ""
    results.append({
        "date": rec["date"],
        "age_days": age,
        "title": title,
        "url": url,
        "summary": summary,
        "path": rec["path"],
        "key": rec["key"],
        "score": rec["score"],
    })
  return results