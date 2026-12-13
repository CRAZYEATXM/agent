"""kb_ingest / local_kb / news_evidence 共用的小工具：網址抽取與正規化"""

import re
import threading
from urllib.parse import parse_qsl, urlencode, urlsplit

# web_auto.md 會同時被兩邊讀寫：聊天執行緒（附加新收錄的文章）與主執行緒的巡檢
# （清理過期資料時會把整個檔案重寫）。兩邊重疊時，後寫入的一方會蓋掉另一方的變更，
# 所以任何「讀取後再寫回 web_auto.md」的操作都要先拿這把鎖。
WEB_AUTO_LOCK = threading.RLock()

# 網址結尾不含全形標點與括號，避免把「）：內文摘錄：標題」整段吃進網址
URL_PATTERN = re.compile(r"https?://[^\s)\]>）」』】〕，。；：、]+", re.IGNORECASE)

_TRACKING_KEYS = {"fbclid", "gclid", "igshid", "mc_cid", "mc_eid"}


def canonical_url(url: str) -> str:
  """
  網址正規化，作為「同一篇文章」的穩定鍵：
  統一 https、小寫主機、去掉 www.、fragment、追蹤參數與結尾斜線。
  非 http(s) 網址原樣回傳。
  """
  u = (url or "").strip().rstrip(".,;:)]}>）」』】")
  if not u:
    return ""
  try:
    parts = urlsplit(u)
  except ValueError:
    return u
  if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
    return u

  host = parts.netloc.lower()
  if host.startswith("www."):
    host = host[4:]
  query = sorted(
      (k, v)
      for k, v in parse_qsl(parts.query, keep_blank_values=True)
      if not (k.lower().startswith("utm_") or k.lower() in _TRACKING_KEYS)
  )
  result = f"https://{host}{parts.path.rstrip('/')}"
  if query:
    result += "?" + urlencode(query)
  return result
