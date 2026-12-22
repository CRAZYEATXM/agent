"""
每天開電腦時的簡報。

分工：
- 程式：挑文章（過去 24 小時自主學習存下來的；某主題沒有新文章才補查一次）、排序
  （和使用者最近問過的事相關的優先，其次是比較新的）、排除前幾天簡報出現過的文章，
  並照搬每篇的標題、來源、日期、連結和原本的摘要（一個字都不經過模型，事實不會被改錯）。
- 7b：只寫最上面一兩句開場，只能根據簡報裡的標題；寫壞了就不放。
設定在 briefing.json（主題、每個主題幾篇、要不要開場），使用者可以直接改。
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Callable
from urllib.parse import urlparse

from kb_classify import DEFAULT_TOPICS_PATH, _parse_entries, load_topic_definitions
from kb_common import URL_PATTERN
from news_evidence import looks_simplified

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "briefing.json")
BRIEF_DIR = os.path.join(BASE_DIR, "briefing")
WEB_DIR = os.path.join(BASE_DIR, "knowledge", "web")
DEFAULT_CONFIG = {"topics": ["科技", "財經", "國際與政策"], "per_topic": 2, "opener": True}
FRESH_HOURS = 24          # 只放過去幾小時內收錄的文章
NO_REPEAT_DAYS = 3        # 前幾天簡報出現過的文章不再放
SUMMARY_CHARS = 80        # 摘要顯示前幾個字
OPENER_MAX_CHARS = 80

_INGEST_RE = re.compile(r"收錄時間[:：]\s*(\d{4}-\d{2}-\d{2}(?:\s+\d{1,2}:\d{2})?)")
_SOURCE_RE = re.compile(r"^-\s*來源[:：]\s*(.+)$", re.M)
_SIMPLIFIED_BITS = re.compile(r"至于|由于|对于|关于|终于|于是|[这们说时为发会还过经观么样让从门东车马头买卖实现问题应该觉学习维计数据库处输语]")
_LINK_RE = re.compile(r"🔗\s*(\S+)")


# ───────────────────────── 設定 ─────────────────────────
def load_config(path: str = CONFIG_PATH) -> dict:
  cfg = dict(DEFAULT_CONFIG)
  try:
    with open(path, encoding="utf-8-sig") as f:
      data = json.load(f)
    if isinstance(data, dict):
      cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
  except (OSError, ValueError):
    pass
  if not isinstance(cfg["topics"], list):
    cfg["topics"] = list(DEFAULT_CONFIG["topics"])
  try:
    cfg["per_topic"] = max(1, min(5, int(cfg["per_topic"])))
  except (TypeError, ValueError):
    cfg["per_topic"] = DEFAULT_CONFIG["per_topic"]
  cfg["opener"] = bool(cfg["opener"])
  return cfg


def ensure_config(path: str = CONFIG_PATH) -> None:
  if not os.path.exists(path):
    with open(path, "w", encoding="utf-8") as f:
      json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)


# ───────────────────────── 挑文章（程式） ─────────────────────────
def _ingested_at(raw: str) -> datetime | None:
  m = _INGEST_RE.search(raw or "")
  if not m:
    return None
  s = m.group(1)
  try:
    return datetime.strptime(s, "%Y-%m-%d %H:%M") if " " in s else datetime.strptime(s, "%Y-%m-%d")
  except ValueError:
    return None


def _url_of(raw: str) -> str:
  m = _SOURCE_RE.search(raw or "")
  u = URL_PATTERN.search(m.group(1)) if m else None
  return u.group(0) if u else ""


def _site(url: str) -> str:
  host = urlparse(url).netloc.lower()
  return host[4:] if host.startswith("www.") else host


def topic_files(topic: str, topics_path: str = DEFAULT_TOPICS_PATH) -> list[str]:
  """一個主題的知識檔：自主學習的 auto_<slug>.md，和使用者確認分類過的 <slug>.md"""
  _, files = load_topic_definitions(topics_path)
  slug = files.get(topic)
  return [f"auto_{slug}.md", f"{slug}.md"] if slug else []


def fresh_entries(topic: str, now: datetime, web_dir: str = WEB_DIR, topics_path: str = DEFAULT_TOPICS_PATH,
                  hours: int = FRESH_HOURS) -> list[dict]:
  """這個主題過去 hours 小時內收錄、有網址的文章 [{title, summary, url, date, ingested}]，同一網址只留一篇"""
  out, seen = [], set()
  since = now - timedelta(hours=hours)
  for name in topic_files(topic, topics_path):
    path = os.path.join(web_dir, name)
    if not os.path.exists(path):
      continue
    with open(path, encoding="utf-8", errors="ignore") as f:
      entries = _parse_entries(f.read())
    for e in entries:
      t = _ingested_at(e.get("raw", ""))
      url = _url_of(e.get("raw", ""))
      key = e.get("url_key") or url
      if not (t and t >= since and url and e.get("title")) or key in seen:
        continue
      seen.add(key)
      out.append({"title": e["title"], "summary": e.get("summary", ""), "url": url,
                  "date": e.get("ref_date", ""), "ingested": t, "key": key})
  return out


def shown_before(today: date, brief_dir: str = BRIEF_DIR, days: int = NO_REPEAT_DAYS) -> set[str]:
  """前幾天簡報出現過的連結"""
  urls = set()
  for i in range(1, days + 1):
    p = os.path.join(brief_dir, f"{(today - timedelta(days=i)).isoformat()}.md")
    if os.path.exists(p):
      with open(p, encoding="utf-8") as f:
        urls |= set(_LINK_RE.findall(f.read()))
  return urls


def _bigrams(text: str) -> set[str]:
  t = re.sub(r"\s+", "", text or "").lower()
  return {t[i:i + 2] for i in range(len(t) - 1) if not re.fullmatch(r"[\W_]+", t[i:i + 2])}


def rank(entries: list[dict], recent_user_texts: list[str]) -> list[dict]:
  """和使用者最近問過的事相關的排前面（標題二字詞重疊），其次是新聞日期、收錄時間比較新的"""
  asked = set().union(*(_bigrams(t) for t in recent_user_texts)) if recent_user_texts else set()
  return sorted(entries, key=lambda e: (len(_bigrams(e["title"]) & asked), e.get("date", ""), e["ingested"]),
                reverse=True)


def pick(entries: list[dict], recent_user_texts: list[str], shown: set[str], n: int) -> list[dict]:
  return [e for e in rank(entries, recent_user_texts) if e["url"] not in shown][:n]


def build_sections(cfg: dict, now: datetime, recent_user_texts: list[str], *, web_dir: str = WEB_DIR,
                   topics_path: str = DEFAULT_TOPICS_PATH, brief_dir: str = BRIEF_DIR,
                   refresh: Callable[[str], None] | None = None, log=print) -> list[tuple[str, list[dict]]]:
  """[(主題, [文章])]。某主題沒有可放的文章時，呼叫 refresh(主題) 補查一次再挑"""
  shown = shown_before(now.date(), brief_dir)
  out = []
  for topic in cfg["topics"]:
    arts = pick(fresh_entries(topic, now, web_dir, topics_path), recent_user_texts, shown, cfg["per_topic"])
    if not arts and refresh is not None:
      log(f"[BRIEF] {topic} 過去 {FRESH_HOURS} 小時沒有新文章，補查一次")
      try:
        refresh(topic)
      except Exception as e:   # 斷網：這個主題就空著
        log(f"[BRIEF_ERR] {topic}: {e!r}")
      arts = pick(fresh_entries(topic, now, web_dir, topics_path), recent_user_texts, shown, cfg["per_topic"])
    shown |= {a["url"] for a in arts}
    out.append((topic, arts))
  return out


# ───────────────────────── 開場（7b） ─────────────────────────
def opener_prompt(persona: str, sections: list[tuple[str, list[dict]]], today: date) -> str:
  titles = "\n".join(f"- （{topic}）{a['title'][:50]}" for topic, arts in sections for a in arts)
  return (
      f"{persona}\n"
      f"今天是 {today.isoformat()}，使用者剛打開電腦。你幫他整理了今天的新聞簡報（下面是標題），"
      "要在簡報最上面跟他打招呼，用一到兩句話帶一下今天你覺得最值得看的一則。\n"
      "只能根據標題，不要補充標題裡沒有的數字或細節。只寫要說的話，不要條列。全程繁體中文，60 字以內。\n\n"
      f"【今天的簡報】\n{titles}\n"
  )


def clean_opener(text: str, max_chars: int = OPENER_MAX_CHARS) -> str:
  t = re.sub(r"```\w*", "", text or "").replace("```", "").strip()
  if not t or t.startswith("LLM 呼叫失敗") or looks_simplified(t) or _SIMPLIFIED_BITS.search(t):
    return ""
  t = re.sub(r"^(?:Evernight|開場|回覆)\s*[:：]\s*", "", t)
  t = " ".join(l.strip() for l in t.splitlines() if l.strip()).strip("「」\"'")
  return "" if len(t) > max_chars else t


# ───────────────────────── 組成與存檔 ─────────────────────────
def render(today: date, sections: list[tuple[str, list[dict]]], opener: str = "") -> str:
  lines = [f"📰 {today:%m/%d} 的簡報"]
  if opener:
    lines += ["", opener]
  for topic, arts in sections:
    lines += ["", f"【{topic}】"]
    if not arts:
      lines.append("（今天沒有新文章）")
      continue
    for i, a in enumerate(arts, 1):
      meta = "，".join(x for x in (_site(a["url"]), a.get("date", "")) if x)
      lines.append(f"{i}. {a['title']}" + (f"（{meta}）" if meta else ""))
      s = re.sub(r"\s+", " ", a.get("summary", "")).strip()
      if s:
        lines.append(f"   {s[:SUMMARY_CHARS]}{'…' if len(s) > SUMMARY_CHARS else ''}")
      lines.append(f"   🔗 {a['url']}")
  return "\n".join(lines)


def has_articles(sections: list[tuple[str, list[dict]]]) -> bool:
  return any(arts for _, arts in sections)


def save(today: date, text: str, brief_dir: str = BRIEF_DIR) -> str:
  os.makedirs(brief_dir, exist_ok=True)
  path = os.path.join(brief_dir, f"{today.isoformat()}.md")
  with open(path, "w", encoding="utf-8") as f:
    f.write(text + "\n")
  return path


def read(today: date, brief_dir: str = BRIEF_DIR) -> str:
  p = os.path.join(brief_dir, f"{today.isoformat()}.md")
  if not os.path.exists(p):
    return ""
  with open(p, encoding="utf-8") as f:
    return f.read().strip()


def make(today_now: datetime, llm: Callable | None, persona: str, recent_user_texts: list[str], *,
         cfg: dict | None = None, web_dir: str = WEB_DIR, topics_path: str = DEFAULT_TOPICS_PATH,
         brief_dir: str = BRIEF_DIR, refresh: Callable[[str], None] | None = None, log=print) -> dict:
  """產生並存下今天的簡報。回傳 {text, opener, has_articles, path}；一篇文章都沒有就不存（呼叫端改成一般打招呼）"""
  cfg = cfg or load_config()
  sections = build_sections(cfg, today_now, recent_user_texts, web_dir=web_dir, topics_path=topics_path,
                            brief_dir=brief_dir, refresh=refresh, log=log)
  if not has_articles(sections):
    return {"text": "", "opener": "", "has_articles": False, "path": ""}
  opener = ""
  if cfg["opener"] and llm is not None:
    for t in (0.7, 0.9):   # 寫壞了換個溫度再試一次，還是不行就不放
      opener = clean_opener(llm(opener_prompt(persona, sections, today_now.date()), temperature=t, num_predict=150))
      if opener:
        break
  text = render(today_now.date(), sections, opener)
  path = save(today_now.date(), text, brief_dir)
  return {"text": text, "opener": opener, "has_articles": True, "path": path}
