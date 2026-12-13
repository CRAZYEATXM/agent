from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import re
from urllib.parse import quote_plus, urljoin, urlparse
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import requests

try:
  from playwright.sync_api import sync_playwright

  HAS_PLAYWRIGHT = True
except ImportError:
  HAS_PLAYWRIGHT = False

try:
  import trafilatura

  HAS_TRAFILATURA = True
except ImportError:
  HAS_TRAFILATURA = False

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

BLOCK_MARKERS = (
    "系統偵測到您的電腦網路發出異常流量",
    "recaptcha",
    "請回答 reCAPTCHA 問題",
    "unusual traffic from your computer network",
)


def _clean_text(raw: str) -> str:
  text = re.sub(r"<[^>]+>", " ", raw or "")
  text = html.unescape(text)
  return re.sub(r"\s+", " ", text).strip()


def _trim_to_limit(text: str, max_chars: int) -> str:
  """盡量在句尾或標點處截斷，避免在字詞中間硬切"""
  cleaned = (text or "").strip()
  if max_chars <= 0 or len(cleaned) <= max_chars:
    return cleaned

  window = cleaned[:max_chars]
  for punct in ("。", "！", "？", "；", ".", "!", "?", ";"):
    idx = window.rfind(punct)
    if idx >= int(max_chars * 0.65):
      return window[: idx + 1].strip()

  for sep in ("，", "、", ",", " "):
    idx = window.rfind(sep)
    if idx >= int(max_chars * 0.75):
      return window[:idx].strip() + "..."

  return window.rstrip() + "..."


def _is_blocked_page_text(text: str) -> bool:
  low = (text or "").lower()
  return any(marker.lower() in low for marker in BLOCK_MARKERS)


def _build_search_queries(user_text: str) -> list[str]:
  """將口語或泛稱問法轉為較利於 RSS 檢索的查詢清單（依序嘗試，最多 3 組）"""
  raw = (user_text or "").strip()
  if not raw:
    return []

  cleaned = re.sub(
      r"(今天|今日|最近|近期|目前|現在|有什麼|有哪些|幫我查|查一下|科技大事|大事|快訊|最新動態|動態|新聞)",
      " ",
      raw,
  )
  cleaned = re.sub(r"\s+", " ", cleaned).strip()

  queries: list[str] = [raw]
  if cleaned and cleaned != raw:
    topic_q = f"{cleaned} 新聞"
    if topic_q not in queries:
      queries.append(topic_q)

  if any(k in raw for k in ("科技", "AI", "晶片", "半導體", "模型")):
    for fallback_q in ("科技 新聞", "AI 科技 新聞"):
      if fallback_q not in queries:
        queries.append(fallback_q)

  return queries[:3]


def _parse_pub_date(pub_raw: str) -> tuple[str, int | None]:
  """解析 RSS pubDate，回傳 (YYYY-MM-DD, 距離現在幾天)"""
  if not pub_raw:
    return "", None
  try:
    dt = parsedate_to_datetime(pub_raw)
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    age_days = max(0, int((now - dt).total_seconds() // 86400))
    return dt.astimezone().strftime("%Y-%m-%d"), age_days
  except Exception:
    return "", None


def _pub_timestamp(pub_raw: str) -> float | None:
  """RSS pubDate 轉成時間戳（用來由新到舊排序）；解析不了回傳 None"""
  if not pub_raw:
    return None
  try:
    dt = parsedate_to_datetime(pub_raw)
    if dt.tzinfo is None:
      dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()
  except Exception:
    return None


def _is_google_news_url(url: str) -> bool:
  if not url:
    return False
  host = (urlparse(url).netloc or "").lower()
  return "news.google.com" in host or ("google.com" in host and "/rss/" in url)


def _extract_target_url_from_html(html_str: str, base_url: str) -> str:
  """從跳轉頁 HTML 裡嘗試找出真實外部新聞網址"""
  if not html_str:
    return ""
  soup = BeautifulSoup(html_str, "html.parser")

  canon = soup.find("link", rel=lambda v: v and "canonical" in v)
  if canon and canon.get("href"):
    href = urljoin(base_url, canon["href"].strip())
    if href.startswith("http") and not _is_google_news_url(href):
      return href

  meta_ref = soup.find(
      "meta", attrs={"http-equiv": re.compile(r"refresh", re.I)}
  )
  if meta_ref and meta_ref.get("content"):
    m = re.search(r"url\s*=\s*['\"]?([^'\";>\s]+)", meta_ref["content"], re.I)
    if m:
      href = urljoin(base_url, m.group(1).strip())
      if href.startswith("http") and not _is_google_news_url(href):
        return href

  for a_tag in soup.find_all("a", href=True):
    href = urljoin(base_url, a_tag["href"].strip())
    if href.startswith("http") and not _is_google_news_url(href):
      return href

  return ""


def _resolve_real_url_requests(url: str) -> str:
  """先用 requests 追蹤轉址，盡量取得最終目標網址"""
  if not url or not url.startswith("http"):
    return ""
  try:
    resp = requests.get(
        url, headers=HEADERS, timeout=6, allow_redirects=True, stream=True
    )
    final_url = resp.url or url
    peek_html = ""
    if _is_google_news_url(final_url):
      try:
        peek_html = resp.text[:30000]
      except Exception:
        peek_html = ""
    resp.close()

    if _is_google_news_url(final_url) and peek_html:
      extracted = _extract_target_url_from_html(peek_html, final_url)
      if extracted:
        return extracted
    return final_url
  except Exception:
    return url


def _extract_text_from_html(
    html_str: str, url: str, max_chars: int = 1200
) -> str:
  """從 HTML 抽出主文（優先 trafilatura，沒裝則退回 BeautifulSoup），並過濾驗證頁"""
  if not html_str:
    return ""

  if HAS_TRAFILATURA:
    extracted = trafilatura.extract(
        html_str,
        url=url,
        include_comments=False,
        include_tables=False,
        favor_recall=True,
    )
    cleaned = _clean_text(extracted or "")
    if len(cleaned) >= 35 and not _is_blocked_page_text(cleaned):
      return _trim_to_limit(cleaned, max_chars)

  soup = BeautifulSoup(html_str, "html.parser")
  for tag in soup([
      "script",
      "style",
      "nav",
      "footer",
      "header",
      "aside",
      "form",
      "noscript",
  ]):
    tag.decompose()

  container = soup.find("article") or soup.find("main") or soup
  paragraphs = [
      _clean_text(p.get_text()) for p in container.find_all(["p", "h2", "h3"])
  ]
  meaningful = [p for p in paragraphs if len(p) > 15]
  text = " ".join(meaningful[:12])
  if len(text) < 30 or _is_blocked_page_text(text):
    return ""
  return _trim_to_limit(text, max_chars)


# 個股即時行情稿（股價、盤中、代號）：問「科技大事」這類泛問題時不是想看的內容
_MARKET_NOISE_TITLE_RE = re.compile(
    r"\(\d{4}\)|\d{4,6}\.(?:SH|SZ|HK)|股價|盤中|收盤|跌停|漲停|成交量|籌碼|【即時新聞】"
    r"|野村|高盛|大摩|小摩|瑞銀|目標價|評等|外資"
)
_TECH_QUERY_RE = re.compile(r"科技|AI|人工智慧|晶片|半導體|技術")
_FINANCE_QUERY_RE = re.compile(r"股|財經|大盤|投資|行情|基金|ETF|匯率|殖利率")


def _demote_market_noise(items: list[dict], query: str) -> list[dict]:
  """科技類泛問題：把個股行情稿排到後面（不刪除，只是不佔前幾篇抓內文的名額）"""
  if not (_TECH_QUERY_RE.search(query) and not _FINANCE_QUERY_RE.search(query)):
    return items
  good = [it for it in items if not _MARKET_NOISE_TITLE_RE.search(it.get("title", ""))]
  noisy = [it for it in items if _MARKET_NOISE_TITLE_RE.search(it.get("title", ""))]
  return good + noisy


def _search_google_rss(
    query: str, max_results: int = 5, max_age_days: int = 7
) -> list[dict]:
  """用 Google News RSS 搜尋近期新聞與網址"""
  url = (
      "https://news.google.com/rss/search"
      f"?q={quote_plus(query)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
  )
  try:
    resp = requests.get(url, headers=HEADERS, timeout=6)
    resp.raise_for_status()
    root = ET.fromstring(resp.text)
  except Exception:
    return []

  # RSS 的順序不等於時間順序，而後面只會抓前幾篇的內文。
  # 所以先依 RSS 原順序收一個較大的候選池，再依發布時間由新到舊排序後取前 max_results 篇，
  # 避免「今日／最新」問題因為舊文章排在前面而抓不到今天的新聞。
  pool_size = max_results * 3
  items_out = []
  for item in root.findall("./channel/item"):
    if len(items_out) >= pool_size:
      break
    pub_raw = item.findtext("pubDate") or ""
    pub_str, age_days = _parse_pub_date(pub_raw)
    if age_days is not None and age_days > max_age_days:
      continue

    title = _clean_text(item.findtext("title") or "")
    link = _clean_text(item.findtext("link") or "")
    desc = _clean_text(item.findtext("description") or "")
    if title and desc.startswith(title):
      desc = desc[len(title) :].lstrip(" ：:-—|")

    if title or desc:
      items_out.append({
          "date": pub_str,
          "title": title,
          "url": link,
          "real_url": link,
          "snippet": desc,
          "has_body": False,
          "ts": _pub_timestamp(pub_raw),
      })

  # 穩定排序：同一時間點維持 RSS 原順序；沒有發布時間的排最後
  items_out.sort(key=lambda it: (it["ts"] is None, -(it["ts"] or 0)))
  items_out = _demote_market_noise(items_out, query)
  return items_out[:max_results]


def _scrape_page_with_requests(item: dict, max_chars: int = 1200) -> str:
  """第一線先轉正網址，再用 requests 抓靜態 HTML 並抽內文"""
  raw_url = item.get("url") or ""
  real_url = _resolve_real_url_requests(raw_url)
  if real_url:
    item["real_url"] = real_url
  if not real_url or not real_url.startswith("http"):
    return ""
  try:
    resp = requests.get(
        real_url, headers=HEADERS, timeout=6, allow_redirects=True
    )
    resp.raise_for_status()
    if resp.url:
      item["real_url"] = resp.url
      real_url = resp.url
    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "html" not in content_type and "xml" not in content_type:
      return ""
    resp.encoding = resp.apparent_encoding or "utf-8"
    return _extract_text_from_html(resp.text, real_url, max_chars=max_chars)
  except Exception:
    return ""


def _resolve_and_scrape_with_playwright(
    items: list[dict], max_chars: int = 1200, timeout_ms: int = 12000
) -> dict[str, str]:
  """
  用 Playwright 打開仍未轉正或抓不到內文的連結：
1. 等跳轉與 JS 渲染完成，把轉正後的網址寫回 item["real_url"]
2. 直接從渲染後的 HTML 抽內文
  """
  if not HAS_PLAYWRIGHT or not items:
    return {}

  results: dict[str, str] = {}
  try:
    with sync_playwright() as p:
      browser = p.chromium.launch(headless=True)
      context = browser.new_context(
          user_agent=HEADERS["User-Agent"],
          locale="zh-TW",
      )
      page = context.new_page()

      for item in items:
        target = item.get("real_url") or item.get("url") or ""
        if not target or not target.startswith("http"):
          continue
        try:
          page.goto(target, wait_until="domcontentloaded", timeout=timeout_ms)
          try:
            page.wait_for_load_state("networkidle", timeout=4000)
          except Exception:
            page.wait_for_timeout(2000)

          final_url = page.url or target
          html_str = page.content()

          if _is_google_news_url(final_url):
            alt_url = _extract_target_url_from_html(html_str, final_url)
            if alt_url and alt_url != final_url:
              page.goto(
                  alt_url, wait_until="domcontentloaded", timeout=timeout_ms
              )
              try:
                page.wait_for_load_state("networkidle", timeout=4000)
              except Exception:
                page.wait_for_timeout(1500)
              final_url = page.url or alt_url
              html_str = page.content()

          item["real_url"] = final_url
          text = _extract_text_from_html(
              html_str, final_url, max_chars=max_chars
          )
          if text:
            results[item.get("url") or target] = text
        except Exception:
          continue

      context.close()
      browser.close()
  except Exception:
    return results

  return results


def _fetch_valid_lines_for_query(
    q: str,
    max_results: int = 5,
    scrape_top_n: int = 3,
    max_pw_scrape: int = 3,
    article_max_chars: int = 1200,
) -> list[str]:
  """針對單一查詢詞抓 RSS 並抽正文，只回傳有成功抽到正文的項目"""
  candidates = _search_google_rss(q, max_results=max_results, max_age_days=7)
  if not candidates:
    return []

  scraped_count = 0
  pw_targets: list[dict] = []

  for item in candidates:
    if scraped_count >= scrape_top_n:
      break
    if not item.get("url"):
      continue
    extra = _scrape_page_with_requests(item, max_chars=article_max_chars)
    if extra:
      item["snippet"] = f"內文摘錄：{extra}"
      item["has_body"] = True
      scraped_count += 1
    else:
      pw_targets.append(item)

  pw_targets.sort(
      key=lambda it: 0 if _is_google_news_url(it.get("real_url", "")) else 1
  )
  need_pw = max(0, scrape_top_n - scraped_count)
  pw_limit = min(need_pw, max_pw_scrape, len(pw_targets))

  if pw_limit > 0 and HAS_PLAYWRIGHT:
    selected = pw_targets[:pw_limit]
    pw_results = _resolve_and_scrape_with_playwright(
        selected, max_chars=article_max_chars, timeout_ms=12000
    )
    for item in selected:
      key = item.get("url") or item.get("real_url") or ""
      extra = pw_results.get(key, "")
      if extra:
        item["snippet"] = f"內文摘錄：{extra}"
        item["has_body"] = True
        scraped_count += 1

  lines = []
  for item in candidates:
    if not item.get("has_body"):
      continue
    date_tag = f"[{item['date']}] " if item.get("date") else ""
    title = item.get("title") or "(無標題)"
    real_url = item.get("real_url") or ""
    url_tag = (
        f"（來源網址：{real_url}）"
        if real_url.startswith("http") and not _is_google_news_url(real_url)
        else ""
    )
    body = item.get("snippet") or ""
    lines.append(f"- {date_tag}{title}{url_tag}：{body}")
  return lines


def search_web_snippets(
    query: str,
    max_results: int = 5,
    max_chars: int = 4000,
    scrape_top_n: int = 3,
    max_pw_scrape: int = 3,
    article_max_chars: int = 1200,
) -> str:
  """
  動態搜尋入口（含泛稱查詢自動重試，且只保留成功抓到正文的項目）
  """
  queries = _build_search_queries(query)
  if not queries:
    return ""

  lines: list[str] = []
  for q in queries:
    lines = _fetch_valid_lines_for_query(
        q,
        max_results=max_results,
        scrape_top_n=scrape_top_n,
        max_pw_scrape=max_pw_scrape,
        article_max_chars=article_max_chars,
    )
    if lines:
      break

  if not lines:
    return ""

  combined = "\n".join(lines)
  if len(combined) > max_chars:
    combined = _trim_to_limit(combined, max_chars)
  return combined