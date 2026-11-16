# -*- coding: utf-8 -*-
"""
Created on Mon Nov  9 13:49:17 2026

@author: User
"""

import os
import time
import webbrowser
import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types
from google.genai.errors import ServerError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# -------------------------------------------------------------------------
# 統一設定區：加入更精準的過濾規則
# -------------------------------------------------------------------------
TARGET_SOURCES = [
    {
        "name": "O'Reilly Radar",
        "list_url": "https://www.oreilly.com/radar/",
        "link_keyword": "/radar/",  # 文章網址必須包含這個
        "exclude_keywords": ["/tag/", "/author/", "/page/", "/topics/"],  # 排除分類與作者頁
        "domain": "https://www.oreilly.com"
    },
    {
        "name": "iT 邦幫忙",
        "list_url": "https://ithelp.ithome.com.tw/",
        "link_keyword": "/articles/",
        "exclude_keywords": ["/user/", "/tags/", "/questions/"],
        "domain": "https://ithelp.ithome.com.tw"
    }
]


def fetch_links_from_source(source_config, max_items=2):
    """改進版列表頁爬蟲：排除分類與導覽連結，精準鎖定文章內頁網址"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36"
    }
    article_list = []
    name = source_config["name"]
    list_url = source_config["list_url"]
    keyword = source_config["link_keyword"]
    excludes = source_config["exclude_keywords"]
    domain = source_config["domain"]

    try:
        print(f"\n正在從 [{name}] 列表頁精準過濾文章: {list_url}")
        response = requests.get(list_url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        links = soup.find_all('a', href=True)
        
        count = 0
        for tag in links:
            href = tag['href']
            title = tag.get_text().strip()
            
            if keyword in href and len(title) > 10 and not any(ex in href for ex in excludes):
                if href.startswith('http'):
                    full_link = href
                elif href.startswith('/'):
                    full_link = domain + href
                else:
                    full_link = domain + '/' + href
                
                if not any(d['link'] == full_link for d in article_list):
                    article_list.append({
                        "title": title,
                        "link": full_link
                    })
                    count += 1
                    if count >= max_items:
                        break
                        
        print(f"-> 成功從 [{name}] 擷取 {len(article_list)} 篇真正的文章內頁網址。")
        for art in article_list:
            print(f"   - 標題: {art['title'][:30]}...")
            print(f"     網址: {art['link']}")
            
    except Exception as e:
        print(f"爬取 [{name}] 列表頁失敗: {e}")
        
    return article_list


def scrape_full_content(url):
    """步驟二：使用網頁爬蟲深入抓取該網址的完整內文（確保抓到真正的文章段落）"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        print(f"正在深入抓取內頁全文: {url}")
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        for element in soup(["script", "style", "nav", "footer", "header", "aside", "form"]):
            element.decompose()
            
        article_body = soup.find('article')
        if article_body:
            paragraphs = article_body.find_all(['p', 'h2', 'h3'])
        else:
            paragraphs = soup.find_all('p')
            
        content = "\n".join([p.get_text().strip() for p in paragraphs if p.get_text().strip() and len(p.get_text().strip()) > 10])
        
        return content if len(content) > 100 else "無法解析足夠內文"
    except Exception as e:
        print(f"爬取內文失敗 {url}: {e}")
        return "爬取失敗"


@retry(
    stop=stop_after_attempt(3), 
    wait=wait_exponential(multiplier=2, min=2, max=10),
    retry=retry_if_exception_type(ServerError),
    reraise=True
)
def call_gemini_with_retry(client, prompt):
    print("正在呼叫 AI 進行全文深度摘要...")
    response = client.models.generate_content(
        model='gemini-3.8-flash',
        contents=prompt,
    )
    return response.text


def summarize_articles_with_ai(articles_data):
    """步驟三：將真實的內文餵給 AI"""
    client = genai.Client(api_key="AQ.Ab8RN6Jb7l-cbbC6Bg3e4hXYF9TP4C0cOFeCDxMGhMpPufH_5w")
    
    combined_text = ""
    for i, art in enumerate(articles_data, 1):
        trimmed_content = art['content'][:4000]
        combined_text += f"[{i}] 標題: {art['title']}\n網址: {art['link']}\n完整文章內容:\n{trimmed_content}\n\n"

    prompt = f"""
    你是一位專業的個人技術資訊助理。以下是透過網頁爬蟲實際深入文章內頁抓取到的**完整技術文章內文**：

    {combined_text}

    請幫我進行以下處理：
    1. 用流暢的**繁體中文**進行核心重點摘要。
    2. 針對每篇文章精煉出精華，深入說明其核心技術細節、架構、趨勢或對我有什麼實質價值。
    3. 語氣保持簡潔、專業，直擊重點。
    """

    return call_gemini_with_retry(client, prompt)


def generate_visual_newspaper(briefing_text):
    """讀取外部的 template.html，將 AI 內容填入並生成視覺化早報網頁"""
    template_filename = "newspaper.html"
    output_filename = "daily_briefing.html"
    
    try:
        with open(template_filename, "r", encoding="utf-8") as f:
            html_template = f.read()
            
        final_html = html_template.replace("{{briefing_content}}", briefing_text)
        
        with open(output_filename, "w", encoding="utf-8") as f:
            f.write(final_html)
            
        print(f"\n✨ 視覺化早報網頁已生成！正在為您開啟瀏覽器...")
        webbrowser.open('file://' + os.path.abspath(output_filename))
        return True
        
    except FileNotFoundError:
        print(f"\n[錯誤] 找不到樣板檔案 '{template_filename}'！")
        return False


def run_news_pipeline():
    """整合入口：給桌寵背景執行緒呼叫的主函式"""
    all_links = []
    for source in TARGET_SOURCES:
        links = fetch_links_from_source(source, max_items=2)
        all_links.extend(links)
    
    if not all_links:
        return "今日未抓取到任何文章網址。"
        
    scraped_articles = []
    for item in all_links:
        full_text = scrape_full_content(item['link'])
        scraped_articles.append({
            "title": item['title'],
            "link": item['link'],
            "content": full_text
        })
        
    if scraped_articles:
        try:
            briefing = summarize_articles_with_ai(scraped_articles)
            generate_visual_newspaper(briefing)
            return "✨ 技術早報已生成並自動開啟瀏覽器！"
        except ServerError as e:
            return f"AI 伺服器高負載 (503): {e}"
        except Exception as e:
            return f"處理過程發生錯誤: {e}"
    else:
        return "沒有成功抓取到任何文章內文。"


if __name__ == "__main__":
    run_news_pipeline()