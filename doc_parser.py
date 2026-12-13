import os
import re

# 單一區塊的目標長度（字元）。embedding 模型只讀得到前面一段，區塊太長後半段就搜不到。
MAX_CHUNK_CHARS = 400

# 網路知識存檔格式：## [YYYY-MM-DD] 標題
_ENTRY_RE = re.compile(r"(?m)^##\s*\[(\d{4}-\d{2}-\d{2})\]\s*(.+?)\s*$")
_SIG_COMMENT_RE = re.compile(r"<!--\s*kb_sig:[^>]*-->")
_URL_LINE_RE = re.compile(r"-\s*來源[:：]\s*(\S+)")
_TOPIC_LINE_RE = re.compile(r"-\s*查詢主題[:：]\s*(.+)")
_SUMMARY_RE = re.compile(r"-\s*摘要[:：]\s*", re.S)
_HEADING_RE = re.compile(r"(?m)^(#{1,3})\s+(.+?)\s*$")
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\n])")


def split_text(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
  """依句子邊界切成不超過 limit 的片段（單一句子過長才硬切）"""
  text = text.strip()
  if len(text) <= limit:
    return [text] if text else []
  pieces: list[str] = []
  cur = ""
  for sent in _SENT_SPLIT_RE.split(text):
    if not sent.strip():
      continue
    while len(sent) > limit:  # 沒有標點的超長句
      if cur:
        pieces.append(cur.strip())
        cur = ""
      pieces.append(sent[:limit].strip())
      sent = sent[limit:]
    if len(cur) + len(sent) > limit and cur:
      pieces.append(cur.strip())
      cur = ""
    cur += sent
  if cur.strip():
    pieces.append(cur.strip())
  return pieces


class DocParser:

  def __init__(self, filepath: str):
    self.filepath = filepath

  def _chunk(self, name, doc, snippet, ctype="document", **extra) -> dict:
    chunk = {
        "file_path": self.filepath,
        "type": ctype,
        "name": name,
        "docstring": doc,
        "code_snippet": snippet,
    }
    chunk.update({k: v for k, v in extra.items() if v})
    return chunk

  def _parse_kb_entries(self, content: str) -> list[dict]:
    """網路知識存檔：每篇報導一個（或數個）區塊，並保留日期與網址"""
    matches = list(_ENTRY_RE.finditer(content))
    chunks: list[dict] = []
    for i, m in enumerate(matches):
      end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
      block = content[m.end():end]
      block = _SIG_COMMENT_RE.sub("", block)
      date, title = m.group(1), m.group(2).strip()
      url_m = _URL_LINE_RE.search(block)
      topic_m = _TOPIC_LINE_RE.search(block)
      sm = _SUMMARY_RE.search(block)
      body = block[sm.end():] if sm else block
      body = re.sub(r"\s+", " ", body).strip()
      pieces = split_text(body) or [title]
      doc = f"{date} {topic_m.group(1).strip()}" if topic_m else date
      for k, piece in enumerate(pieces):
        name = title if k == 0 else f"{title} #{k + 1}"
        chunks.append(
            self._chunk(
                name, doc, f"{title}\n{piece}", "news_entry",
                date=date, url=url_m.group(1) if url_m else "",
            )
        )
    return chunks

  def _parse_sections(self, content: str) -> list[dict]:
    """一般 Markdown／文字筆記：依標題切段，再依長度切片"""
    base = os.path.basename(self.filepath)
    heads = list(_HEADING_RE.finditer(content))
    sections: list[tuple[str, str]] = []
    if not heads:
      sections.append((base, content))
    else:
      if content[: heads[0].start()].strip():
        sections.append((base, content[: heads[0].start()]))
      for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(content)
        sections.append((h.group(2).strip(), content[h.end():end]))
    chunks: list[dict] = []
    for title, text in sections:
      for k, piece in enumerate(split_text(re.sub(r"[ \t]+", " ", text))):
        name = title if k == 0 else f"{title} #{k + 1}"
        chunks.append(
            self._chunk(name, f"{base} 的段落", f"{title}\n{piece}")
        )
    return chunks

  def parse(self) -> list:
    """讀取文件並切成區塊；讀取失敗時丟出例外，由呼叫端決定要不要保留舊紀錄"""
    with open(self.filepath, "r", encoding="utf-8") as f:
      content = f.read()
    if not content.strip():
      return []
    if _ENTRY_RE.search(content):
      return self._parse_kb_entries(content)
    return self._parse_sections(content)