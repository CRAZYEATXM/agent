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


def _is_blocked_page_text(text: str) -> bool:
  low = (text or "").lower()
  return any(marker.lower() in low for marker in BLOCK_MARKERS)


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

  # 1. canonical link
  canon = soup.find("link", rel=lambda v: v and "canonical" in v)
  if canon and canon.get("href"):
    href = urljoin(base_url, canon["href"].strip())
    if href.startswith("http") and not _is_google_news_url(href):
      return href

  # 2. meta refresh
  meta_ref = soup.find(
      "meta", attrs={"http-equiv": re.compile(r"refresh", re.I)}
  )
  if meta_ref and meta_ref.get("content"):
    m = re.search(r"url\s*=\s*['\"]?([^'\";>\s]+)", meta_ref["content"], re.I)
    if m:
      href = urljoin(base_url, m.group(1).strip())
      if href.startswith("http") and not _is_google_news_url(href):
        return href

  # 3. 頁面內第一個非 Google 的外部 http(s) 連結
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


def _extract_text_from_html(html_str: str, url: str, max_chars: int = 420) -> str:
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
      return cleaned[:max_chars].rstrip() + (
          "..." if len(cleaned) > max_chars else ""
      )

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
  text = " ".join(meaningful[:6])
  if len(text) < 30 or _is_blocked_page_text(text):
    return ""
  return text[:max_chars].rstrip() + ("..." if len(text) > max_chars else "")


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

  items_out = []
  for item in root.findall("./channel/item"):
    if len(items_out) >= max_results:
      break
    pub_str, age_days = _parse_pub_date(item.findtext("pubDate") or "")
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
      })
  return items_out


def _scrape_page_with_requests(item: dict, max_chars: int = 420) -> str:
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
    items: list[dict], max_chars: int = 420, timeout_ms: int = 12000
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

          # 若還在 Google News 頁面上，再試著從 DOM 抓外部新聞連結並跟過去一次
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


def search_web_snippets(
    query: str,
    max_results: int = 5,
    max_chars: int = 1800,
    scrape_top_n: int = 3,
    max_pw_scrape: int = 3,
) -> str:
  """
  動態搜尋入口（只保留成功抓到正文的項目）：
  1. 用 Google News RSS 抓近期新聞候選
  2. 先用 requests 轉正網址並抓前幾筆內文
  3. 仍未轉正或抓不到內文的候選，交由 Playwright 轉正並抓渲染後內文
  4. 僅輸出成功抓到正文的項目
  """
  q = (query or "").strip()
  if not q:
    return ""

  candidates = _search_google_rss(q, max_results=max_results, max_age_days=7)
  if not candidates:
    return ""

  scraped_count = 0
  pw_targets: list[dict] = []

  # 1. 第一線先用 requests 嘗試轉正網址並抓內文
  for item in candidates:
    if scraped_count >= scrape_top_n:
      break
    if not item.get("url"):
      continue
    extra = _scrape_page_with_requests(item, max_chars=420)
    if extra:
      item["snippet"] = f"內文摘錄：{extra}"
      item["has_body"] = True
      scraped_count += 1
    else:
      pw_targets.append(item)

  # 2. 優先把「網址還沒轉正（仍在 Google News）」的放前面，再用 Playwright 轉正＋抓內文
  pw_targets.sort(
      key=lambda it: 0 if _is_google_news_url(it.get("real_url", "")) else 1
  )
  need_pw = max(0, scrape_top_n - scraped_count)
  pw_limit = min(need_pw, max_pw_scrape, len(pw_targets))

  if pw_limit > 0 and HAS_PLAYWRIGHT:
    selected = pw_targets[:pw_limit]
    pw_results = _resolve_and_scrape_with_playwright(
        selected, max_chars=420, timeout_ms=12000
    )
    for item in selected:
      key = item.get("url") or item.get("real_url") or ""
      extra = pw_results.get(key, "")
      if extra:
        item["snippet"] = f"內文摘錄：{extra}"
        item["has_body"] = True
        scraped_count += 1

  # 3. 只保留真正有抓到正文的條目，純標題／沒抓到正文的直接略過
  lines = []
  for item in candidates:
    if not item.get("has_body"):
      continue
    date_tag = f"[{item['date']}] " if item.get("date") else ""
    title = item.get("title") or "(無標題)"
    body = (item.get("snippet") or "")[:450]
    lines.append(f"- {date_tag}{title}：{body}")

  if not lines:
    return ""

  combined = "\n".join(lines)
  if len(combined) > max_chars:
    combined = combined[:max_chars].rstrip() + "...（已截斷）"
  return combined