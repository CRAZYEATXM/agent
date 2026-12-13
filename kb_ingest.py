from datetime import datetime
import hashlib
import os
import re

from kb_common import URL_PATTERN, WEB_AUTO_LOCK, canonical_url

_DATE_PATTERNS = [
    re.compile(r"\[(20\d{2}[-/.](?:0?[1-9]|1[0-2])[-/.](?:0?[1-9]|[12]\d|3[01]))\]"),
    re.compile(r"\b(20\d{2}[-/.](?:0?[1-9]|1[0-2])[-/.](?:0?[1-9]|[12]\d|3[01]))\b"),
    re.compile(r"(20\d{2})\s*年\s*(0?[1-9]|1[0-2])\s*月\s*(0?[1-9]|[12]\d|3[01])\s*日"),
]
# 網址結尾排除全形標點，避免把「）：內文摘錄：標題」吃進來源欄位（見 kb_common）
_URL_PATTERN = URL_PATTERN
_BRACKET_DATE_PREFIX = re.compile(r"^[-*•\s]*\[[^\]]+\]\s*")
_PROMO_LINE_RE = re.compile(r"[🎁🎉🔥💰].*?(?:領走|簽到|試手氣|優惠|折扣|抽獎).*")
_RELATIVE_TIME_RE = re.compile(
    r"(今天|今日|最新|目前|現在|最近|近期|本週|這週|上周|上週|昨天|昨日|明日|明天)"
)
_NOISE_DOMAINS = (
    "pinterest.",
    "facebook.com/login",
    "accounts.google.com",
    "doubleclick.",
    "googlesyndication.",
)


def _extract_date(text: str) -> str:
  """從文字中擷取明確日期；找不到則回傳空字串"""
  if not text:
    return ""
  for pat in _DATE_PATTERNS:
    m = pat.search(text)
    if m:
      if len(m.groups()) == 3:
        y, mo, d = m.groups()
        return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
      return m.group(1).replace("/", "-").replace(".", "-")
  return ""


def _clean_promo_noise(text: str) -> str:
  """清掉明顯的活動簽到、領獎促銷雜訊"""
  cleaned = _PROMO_LINE_RE.sub(" ", text)
  cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
  return cleaned


def _normalize_topic(topic: str) -> str:
  """將查詢主題去蕪存菁，移除相對時間詞，避免未來重複查詢時誤命中舊資料"""
  raw = re.sub(r"\s+", " ", (topic or "")).strip()
  if not raw:
    return "外部資料"

  cleaned = _RELATIVE_TIME_RE.sub("", raw)
  cleaned = re.sub(r"(有什麼|有哪些|幫我查|查一下|大事|快訊|動態|新聞)", " ", cleaned)
  cleaned = re.sub(r"\s+", " ", cleaned).strip(" ：:|-，,。?？!！")

  if cleaned:
    return cleaned[:40]
  if "科技" in raw or "AI" in raw.upper() or "晶片" in raw or "半導體" in raw:
    return "科技新聞"
  return "外部資料"


def _extract_title_and_source(line: str) -> tuple[str, str]:
  """從單行摘要擷取精簡標題與乾淨來源（支援網址或出處名稱）"""
  m_url = _URL_PATTERN.search(line)
  url_src = m_url.group(0).rstrip(".,;）：:)]}>") if m_url else ""

  header_part = line.split("內文摘錄：", 1)[0] if "內文摘錄：" in line else line
  header_part = _BRACKET_DATE_PREFIX.sub("", header_part).strip()
  header_part = re.sub(
      r"[（(]\s*來源網址\s*[:：][^）)]*[）)]", "", header_part
  ).strip()

  source = url_src
  if not source and " - " in header_part:
    right_part = header_part.rsplit(" - ", 1)[-1].strip()
    if right_part and len(right_part) <= 40:
      source = right_part

  source = source.strip(" ：:|-（）()")
  title = header_part.strip(" ：:|-")
  if len(title) > 65:
    title = title[:65].rstrip(" ：:|-（(") + "..."

  return title, source


def _is_noisy_source(source: str, body: str) -> bool:
  """過濾明顯無效或雜訊來源"""
  low_src = (source or "").lower()
  if any(bad in low_src for bad in _NOISE_DOMAINS):
    return True
  if any(
      k in body
      for k in ("請先登入", "啟用 JavaScript", "403 Forbidden", "404 Not Found")
  ):
    return True
  return False


def filter_web_entries_for_kb(
    raw_web_text: str,
    require_date: bool = True,
    min_body_len: int = 40,
) -> list[dict]:
  """
  將網頁搜尋/摘要文字拆成條目並過濾來源與日期。
  支援單行 `- [YYYY-MM-DD] 標題...：內文摘錄：...` 與多行段落格式。
  """
  if not raw_web_text:
    return []

  raw_chunks: list[str] = []
  for block in re.split(r"\n\s*\n+", raw_web_text.strip()):
    b = block.strip()
    if not b:
      continue
    lines = [ln.strip() for ln in b.splitlines() if ln.strip()]
    body_lines = [ln for ln in lines if "內文摘錄：" in ln]
    if len(body_lines) > 1:
      raw_chunks.extend(body_lines)
    else:
      raw_chunks.append(b)

  entries: list[dict] = []
  for chunk in raw_chunks:
    if "內文摘錄：" in chunk:
      body = chunk.split("內文摘錄：", 1)[1].strip()
      body = re.sub(r"^[：:\-\s]+", "", body).strip()
    else:
      body = chunk.strip()

    body = _clean_promo_noise(body)
    if len(body) < min_body_len:
      continue

    title, source = _extract_title_and_source(chunk)
    date_str = _extract_date(chunk)

    if not source:
      continue
    if require_date and not date_str:
      continue
    if _is_noisy_source(source, body):
      continue

    entries.append({
        "date": date_str,
        "source": source,
        "title": title or "外部參考條目",
        "body": body,
    })

  return entries


def _entry_sig(item: dict, url_key: str = "") -> str:
  """
  同一篇文章的穩定指紋。有網址就只看正規化網址：
  內文開頭常帶瀏覽數、時間等會變動的字（同一篇抓兩次只差 308 / 326），
  不能拿來算指紋，否則同一篇會被當成新文章重複存入、重複分類。
  沒有網址（出處只有站名）才退回「日期＋出處＋標題」。
  """
  if url_key:
    raw = f"url|{url_key}"
  else:
    raw = f"{item['date']}|{item['source']}|{item['title']}"
  return hashlib.md5(raw.encode("utf-8")).hexdigest()[:10]


def save_filtered_web_to_knowledge(
    topic: str,
    raw_web_text: str,
    knowledge_dir: str = "knowledge/web",
    filename: str = "web_auto.md",
    require_date: bool = True,
) -> int:
  """
  將通過來源與日期過濾的網頁資料自動寫入 knowledge/web/（自動去重），
  回傳本次新寫入的筆數。
  「讀取既有內容 → 去重 → 附加寫入」整段上鎖，避免與巡檢的清理重寫同時進行而互相覆蓋。
  """
  with WEB_AUTO_LOCK:
    return _save_filtered_web_to_knowledge_unlocked(
        topic, raw_web_text, knowledge_dir, filename, require_date
    )


def _save_filtered_web_to_knowledge_unlocked(
    topic: str,
    raw_web_text: str,
    knowledge_dir: str,
    filename: str,
    require_date: bool,
) -> int:
  """實際的寫入邏輯（呼叫端需已持有 WEB_AUTO_LOCK）"""
  valid_entries = filter_web_entries_for_kb(
      raw_web_text=raw_web_text,
      require_date=require_date,
  )
  if not valid_entries:
    return 0

  os.makedirs(knowledge_dir, exist_ok=True)
  out_path = os.path.join(knowledge_dir, filename)
  existing_text = ""
  if os.path.exists(out_path):
    try:
      with open(out_path, "r", encoding="utf-8", errors="ignore") as f:
        existing_text = f.read()
    except Exception:
      existing_text = ""

  now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
  clean_topic = _normalize_topic(topic)
  new_blocks: list[str] = []
  # 舊格式資料的 sig 算法不同，所以另外用網址比對一次，避免升級後重複收錄
  seen_urls = {
      canonical_url(u) for u in _URL_PATTERN.findall(existing_text)
  }
  seen_sigs: set[str] = set()

  for item in valid_entries:
    is_url = item["source"].lower().startswith("http")
    url_key = canonical_url(item["source"]) if is_url else ""
    if url_key and url_key in seen_urls:
      continue

    sig = _entry_sig(item, url_key)
    if sig in seen_sigs or f"<!-- kb_sig:{sig} -->" in existing_text:
      continue
    seen_sigs.add(sig)
    if url_key:
      seen_urls.add(url_key)

    new_blocks.append(
        f"<!-- kb_sig:{sig} -->\n"
        f"## [{item['date']}] {item['title']}\n"
        f"- 查詢主題：{clean_topic}\n"
        f"- 來源：{item['source']}\n"
        f"- 收錄時間：{now_str}\n"
        f"- 摘要：{item['body']}\n"
    )

  if not new_blocks:
    return 0

  with open(out_path, "a", encoding="utf-8") as f:
    f.write("\n".join(new_blocks) + "\n")

  return len(new_blocks)