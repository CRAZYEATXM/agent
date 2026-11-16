# -*- coding: utf-8 -*-
"""
Created on Mon Nov  9 13:49:17 2026

@author: User
"""

import os
import time
import feedparser
import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types
from google.genai.errors import ServerError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# 1. 設定你的 RSS 來源清單
RSS_FEEDS = [
    "https://feeds.feedburner.com/oreilly/radar/atom",  # O'Reilly 科技趨勢
    "https://ithelp.ithome.com.tw/rss",                # iT 邦幫忙
]

def fetch_latest_links(feed_urls, max_items_per_feed=3):
    """步驟一：自動從 RSS 取得最新文章的標題與網址"""
    article_list = []
    for url in feed_urls:
        print(f"\n正在檢查 RSS 更新: {url}")
        feed = feedparser.parse(url)
        print(f"-> 此 RSS 回傳的原始文章總數: {len(feed.entries)}")
        
        count = 0
        for entry in feed.entries[:max_items_per_feed]:
            article_list.append({
                "title": entry.get("title", "無標題"),
                "link": entry.get("link", "#")
            })
            count += 1
        print(f"-> 成功從此來源提取 {count} 篇")
        
    return article_list

def scrape_full_content(url):
    """步驟二：使用網頁爬蟲深入抓取該網址的完整內文"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        print(f"正在使用爬蟲抓取全文: {url}")
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        for element in soup(["script", "style", "nav", "footer", "header", "aside"]):
            element.decompose()
            
        paragraphs = soup.find_all('p')
        content = "\n".join([p.get_text().strip() for p in paragraphs if p.get_text().strip()])
        
        return content if content else "無法解析內文"
    except Exception as e:
        print(f"爬取網頁失敗 {url}: {e}")
        return "爬取失敗"

@retry(
    stop=stop_after_attempt(3), 
    wait=wait_exponential(multiplier=2, min=2, max=10),
    retry=retry_if_exception_type(ServerError),
    reraise=True
)
def call_gemini_with_retry(client, prompt):
    print("正在呼叫 AI 進行智慧過濾與摘要...")
    response = client.models.generate_content(
        model='gemini-3.8-flash',
        contents=prompt,
    )
    return response.text

def evaluate_and_summarize_with_ai(articles_data):
    """步驟三（Agent 化）：讓 Gemini 扮演智慧過濾與評分助理"""
    client = genai.Client(api_key="AQ.Ab8RN6Jb7l-cbbC6Bg3e4hXYF9TP4C0cOFeCDxMGhMpPufH_5w")
    
    combined_text = ""
    for i, art in enumerate(articles_data, 1):
        trimmed_content = art['content'][:2500]  # 取前 2500 字進行判斷
        combined_text += f"[{i}] 標題: {art['title']}\n網址: {art['link']}\n文章內文摘要:\n{trimmed_content}\n\n"

    # 💡 賦予 AI 「技術過濾官」的角色與評分機制
    prompt = f"""
    你是一位嚴格且專業的個人技術資訊助理（AI Agent）。以下是透過自動化爬蟲抓取到的最新技術文章：

    {combined_text}

    請幫我執行以下 Agent 任務：
    1. **智慧過濾與評估**：針對每一篇文章，評估其對一位專注於「演算法、系統架構、效能優化、後端工程」的工程師是否有實質價值。
    2. **標註價值等級**：
       - 若該文章技術深度足夠、有參考價值，請標註為 **[HIGH VALUE]**。
       - 若內容較為泛泛、水文或無關緊要，請標註為 **[LOW VALUE]**。
    3. **精煉亮點**：對於被評定為 [HIGH VALUE] 的文章，請用**一句話（20字以內）**點出最核心的技術亮點或實質價值。
    4. **最終產出**：以簡潔清晰的繁體中文呈現，讓我可以一眼看出今天哪些文章值得點開。
    """

    return call_gemini_with_retry(client, prompt)

def run_news_pipeline():
    """提供給桌寵背景執行緒呼叫的主入口函式"""
    latest_links = fetch_latest_links(RSS_FEEDS, max_items_per_feed=2)
    if not latest_links:
        return "今日未檢索到任何 RSS 文章。"
        
    scraped_articles = []
    for item in latest_links:
        full_text = scrape_full_content(item['link'])
        scraped_articles.append({
            "title": item['title'],
            "link": item['link'],
            "content": full_text
        })
        
    if scraped_articles:
        try:
            briefing = evaluate_and_summarize_with_ai(scraped_articles)
            return briefing
        except ServerError as e:
            return f"AI 伺服器高負載 (503): {e}"
        except Exception as e:
            return f"處理過程發生錯誤: {e}"
    else:
        return "沒有成功抓取到任何文章內容。"

if __name__ == "__main__":
    # 單獨測試時的執行進入點
    result = run_news_pipeline()
    print("=" * 50)
    print(" 🤖 AI Agent 智慧過濾早報結果")
    print("=" * 50)
    print(result)