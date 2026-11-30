import re
import time
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

try:
  import trafilatura

  HAS_TRAFILATURA = True
except ImportError:
  HAS_TRAFILATURA = False


def clean_text(raw: str) -> str:
  return re.sub(r"\s+", " ", raw or "").strip()


def extract_main_text(html: str, url: str) -> tuple[str, str]:
  """優先用 trafilatura 抽正文，沒裝則用 BeautifulSoup 保底"""
  if HAS_TRAFILATURA:
    extracted = trafilatura.extract(
        html,
        url=url,
        include_comments=False,
        include_tables=False,
        favor_recall=True,
    )
    if extracted and len(clean_text(extracted)) >= 50:
      return "trafilatura", clean_text(extracted)

  soup = BeautifulSoup(html, "html.parser")
  for tag in soup(
      ["script", "style", "nav", "footer", "header", "aside", "noscript"]
  ):
    tag.decompose()
  container = soup.find("article") or soup.find("main") or soup
  paras = [
      clean_text(p.get_text())
      for p in container.find_all(["p", "h2", "h3"])
      if len(clean_text(p.get_text())) > 20
  ]
  return "bs4", " ".join(paras[:8])


def fetch_with_playwright(urls: list[str], timeout_ms: int = 12000):
  with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        locale="zh-TW",
    )
    page = context.new_page()

    for idx, url in enumerate(urls, 1):
      t0 = time.perf_counter()
      print(f"\n=== [{idx}] {url} ===")
      try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        # 稍微等一下讓動態內容/轉址跑完，但不死等所有背景請求
        page.wait_for_timeout(1500)
        final_url = page.url
        html = page.content()
        method, text = extract_main_text(html, final_url)
        elapsed = time.perf_counter() - t0
        print(f"最終網址: {final_url}")
        print(f"耗時: {elapsed:.2f}s | 抽取方式: {method} | 字數: {len(text)}")
        print("內文預覽:", text[:400] + ("..." if len(text) > 400 else ""))
      except Exception as e:
        elapsed = time.perf_counter() - t0
        print(f"抓取失敗 ({elapsed:.2f}s): {e!r}")

    browser.close()


if __name__ == "__main__":
  test_urls = [
      "https://technews.tw/",
      # 把你想測的新聞或網頁網址貼在這裡
  ]
  fetch_with_playwright(test_urls)