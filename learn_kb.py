"""
自主學習：桌寵閒著的時候，照 knowledge/web/topics.json 的主題自己上網找最新文章，存進知識庫。

- 不用模型：搜尋、抓正文、過濾（要有日期與正文、去掉雜訊網站）、依網址去重，全部是程式處理，
  所以背景學習不佔顯示卡
- 每次只輪流查幾個主題；每個主題的關鍵字也輪流用，查詢詞 = 主題第一個關鍵字 + 這次輪到的關鍵字
- 存成 knowledge/web/auto_<主題檔名>.md（和使用者確認過分類的主題檔分開），只留最近 AUTO_KEEP_DAYS 天
- 已經在知識庫任何一個檔案裡的文章（同網址）不重複存
- 追蹤話題：聊天時真的查到資料的問題（chat_log 的 kind="search"），之後每輪額外追 1 個，
  看有沒有後續新聞，存成 auto_follow.md（同一個話題至少隔 FOLLOW_GAP_HOURS 小時、最多 FOLLOW_TIMES 次、
  只追最近 FOLLOW_DAYS 天內問過的）
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from typing import Callable

import chat_log
from kb_classify import (
    DEFAULT_TOPICS_PATH,
    _sanitize_slug,
    load_topic_definitions,
    prune_stale_web_cache,
)
from kb_common import URL_PATTERN, canonical_url
from kb_ingest import filter_web_entries_for_kb, save_filtered_web_to_knowledge

LEARN_INTERVAL_HOURS = 1   # 多久學一次（桌寵在忙就跳過這一輪）
TOPICS_PER_RUN = 3         # 每次學幾個主題（輪流）
FOLLOW_DAYS = 3            # 追蹤最近幾天內聊天時查過的話題
FOLLOW_GAP_HOURS = 6       # 同一個話題至少隔幾小時才再追一次
FOLLOW_TIMES = 4           # 同一個話題最多追幾次
FOLLOW_SLUG = "follow"     # 追蹤話題存成 auto_follow.md
AUTO_KEEP_DAYS = 14        # 自動學來的文章保留幾天（依文章日期）
AUTO_PREFIX = "auto_"      # 自動學習檔的檔名開頭（分類巡檢會略過這些檔）

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WEB_DIR = os.path.join(BASE_DIR, "knowledge", "web")
STATE_FILE = ".learn_state.json"


def _load_state(path: str) -> dict:
  try:
    with open(path, "r", encoding="utf-8") as f:
      data = json.load(f)
    return data if isinstance(data, dict) else {}
  except (OSError, ValueError):
    return {}


def _save_state(path: str, state: dict) -> None:
  os.makedirs(os.path.dirname(path), exist_ok=True)
  tmp = path + ".tmp"
  with open(tmp, "w", encoding="utf-8") as f:
    json.dump(state, f, ensure_ascii=False, indent=2)
  os.replace(tmp, path)


def load_topic_keywords(topics_path: str = DEFAULT_TOPICS_PATH) -> dict[str, list[str]]:
  """topics.json → {主題: [關鍵字...]}（沒有 keywords 的主題略過）"""
  try:
    with open(topics_path, "r", encoding="utf-8-sig") as f:
      data = json.load(f)
  except (OSError, ValueError):
    return {}
  out: dict[str, list[str]] = {}
  if not isinstance(data, dict):
    return out
  for topic, spec in data.items():
    kws = spec.get("keywords") if isinstance(spec, dict) else spec if isinstance(spec, list) else None
    if isinstance(kws, list):
      kws = [str(k).strip() for k in kws if str(k).strip()]
      if kws:
        out[str(topic).strip()] = kws
  return out


def build_query(keywords: list[str], idx: int) -> str:
  """主題第一個關鍵字當主軸，配上這次輪到的其他關鍵字。
  不單獨查第一個關鍵字（例如只查「物理」會抓回物理治療、物理開扁這種只是字面相同的文章）；
  只有一個關鍵字時才單獨查"""
  head, rest = keywords[0], keywords[1:]
  if not rest:
    return head
  return f"{head} {rest[idx % len(rest)]}"


def known_urls(web_dir: str) -> set[str]:
  """知識庫裡所有 .md 已經有的文章網址（正規化後）"""
  urls: set[str] = set()
  if not os.path.isdir(web_dir):
    return urls
  for name in os.listdir(web_dir):
    path = os.path.join(web_dir, name)
    if name.startswith(".") or not name.endswith(".md") or not os.path.isfile(path):
      continue
    try:
      with open(path, "r", encoding="utf-8", errors="ignore") as f:
        urls.update(canonical_url(u) for u in URL_PATTERN.findall(f.read()))
    except OSError:
      continue
  return urls


def drop_known(raw_web_text: str, known: set[str]) -> str:
  """拿掉網址已經在知識庫裡的條目（一行一篇）"""
  kept = []
  for line in (raw_web_text or "").splitlines():
    urls = {canonical_url(u) for u in URL_PATTERN.findall(line)}
    if urls and urls & known:
      continue
    kept.append(line)
  return "\n".join(kept).strip()


def follow_candidates(today: date | None = None, days: int = FOLLOW_DAYS,
                      log_dir: str = chat_log.LOG_DIR) -> list[str]:
  """最近幾天聊天時真的查到資料的問題，新的在前、去重"""
  today = today or date.today()
  out: list[str] = []
  for i in range(days):
    recs = chat_log.read_day(today - timedelta(days=i), log_dir)
    for r in reversed(recs):
      q = (r.get("text") or "").strip()
      if r.get("kind") == "search" and q and q not in out:
        out.append(q)
  return out


def pick_follow(candidates: list[str], follow_state: dict, now: datetime) -> str | None:
  """挑一個還能追的話題：追不到 FOLLOW_TIMES 次、而且距離上次追已經超過 FOLLOW_GAP_HOURS"""
  for q in candidates:
    st = follow_state.get(q) or {}
    if int(st.get("count", 0)) >= FOLLOW_TIMES:
      continue
    try:
      last = datetime.fromisoformat(st["last"]) if st.get("last") else None
    except ValueError:
      last = None
    if last and now - last < timedelta(hours=FOLLOW_GAP_HOURS):
      continue
    return q
  return None


def default_search(query: str) -> str:
  from web_search import search_web_snippets
  return search_web_snippets(query, max_results=6, max_chars=4000, scrape_top_n=3, article_max_chars=1200)


def learn_query(query: str, filename: str, label: str, search_fn: Callable[[str], str] | None = None,
                web_dir: str = DEFAULT_WEB_DIR, log=print) -> tuple[int, list[dict]]:
  """查一個詞、把新文章存進 web_dir/filename。回傳 (新存篇數, 新存的文章 [{topic, query, title, source, date, body}])"""
  search_fn = search_fn or default_search
  saved, arts = 0, []
  try:
    raw = search_fn(query) or ""
    fresh = drop_known(raw, known_urls(web_dir))
    if fresh:
      saved = save_filtered_web_to_knowledge(
          topic=query, raw_web_text=fresh, knowledge_dir=web_dir,
          filename=filename, require_date=True)
      if saved:   # 和存檔用同一個過濾，所以就是剛存進去的那幾篇
        arts = [{"topic": label, "query": query, **e}
                for e in filter_web_entries_for_kb(fresh, require_date=True)[:saved]]
  except Exception as e:   # 斷網、網站擋：這個詞算失敗，不影響其他
    log(f"[LEARN_ERR] {label} / {query!r}: {e!r}")
  log(f"[LEARN] {label} / 查詢 {query!r} → 新存 {saved} 篇（{filename}）")
  return saved, arts


def refresh_topic(topic: str, search_fn: Callable[[str], str] | None = None,
                  topics_path: str = DEFAULT_TOPICS_PATH, web_dir: str = DEFAULT_WEB_DIR, log=print,
                  today: date | None = None) -> int:
  """幫某個主題補查一次（簡報發現它沒有新文章時用）。回傳新存篇數"""
  kws = load_topic_keywords(topics_path).get(topic)
  _, files = load_topic_definitions(topics_path)
  slug = files.get(topic)
  if not kws or not slug:
    return 0
  idx = (today or date.today()).toordinal()   # 每天換一個關鍵字組合
  saved, _ = learn_query(build_query(kws, idx), f"{AUTO_PREFIX}{slug}.md", topic, search_fn, web_dir, log)
  return saved


def run_learning(
    search_fn: Callable[[str], str] | None = None,
    topics_path: str = DEFAULT_TOPICS_PATH,
    web_dir: str = DEFAULT_WEB_DIR,
    topics_per_run: int = TOPICS_PER_RUN,
    keep_days: int = AUTO_KEEP_DAYS,
    log=print,
    log_dir: str = chat_log.LOG_DIR,
    now: datetime | None = None,
) -> dict:
  """學一輪。回傳 {"topics": [(主題, 查詢詞, 新存篇數)], "total": 新存總篇數, "pruned": 清掉的過期篇數,
  "articles": [{topic, query, title, source, date, body}] 這輪新存的文章}"""
  now = now or datetime.now()
  search_fn = search_fn or default_search
  topics = load_topic_keywords(topics_path)
  _, topic_files = load_topic_definitions(topics_path)
  result = {"topics": [], "total": 0, "pruned": 0, "articles": []}
  state_path = os.path.join(web_dir, STATE_FILE)
  state = _load_state(state_path)
  follow_state: dict = state.get("follow", {}) if isinstance(state.get("follow"), dict) else {}

  def learn_one(label: str, query: str, filename: str) -> None:
    saved, arts = learn_query(query, filename, label, search_fn, web_dir, log)
    result["articles"].extend(arts)
    result["topics"].append((label, query, saved))
    result["total"] += saved

  # 先追蹤聊天時查過的話題（最多一個）
  q = pick_follow(follow_candidates(now.date(), log_dir=log_dir), follow_state, now)
  if q:
    learn_one("追蹤話題", q, f"{AUTO_PREFIX}{FOLLOW_SLUG}.md")
    st = follow_state.setdefault(q, {})
    st["count"] = int(st.get("count", 0)) + 1
    st["last"] = now.isoformat(timespec="minutes")
  # 太舊的追蹤紀錄清掉
  limit = now - timedelta(days=FOLLOW_DAYS + 1)
  for k in list(follow_state):
    try:
      if datetime.fromisoformat(follow_state[k].get("last", "")) < limit:
        del follow_state[k]
    except ValueError:
      del follow_state[k]
  state["follow"] = follow_state

  if not topics:
    log("[LEARN] topics.json 沒有可用的主題與關鍵字，這輪不學主題")
    _save_state(state_path, state)
    return result

  names = list(topics)
  start = int(state.get("topic_idx", 0)) % len(names)
  picked = [names[(start + i) % len(names)] for i in range(min(topics_per_run, len(names)))]
  kw_idx: dict = state.get("kw_idx", {}) if isinstance(state.get("kw_idx"), dict) else {}

  for topic in picked:
    kws = topics[topic]
    i = int(kw_idx.get(topic, 0))
    query = build_query(kws, i)
    kw_idx[topic] = (i + 1) % len(kws)
    slug = topic_files.get(topic) or _sanitize_slug(topic)
    learn_one(topic, query, f"{AUTO_PREFIX}{slug}.md")

  # 自動學來的檔案只留最近 keep_days 天
  for name in os.listdir(web_dir) if os.path.isdir(web_dir) else []:
    if name.startswith(AUTO_PREFIX) and name.endswith(".md"):
      stats = prune_stale_web_cache(os.path.join(web_dir, name), max_age_days=keep_days)
      result["pruned"] += stats.get("removed", 0)

  state["topic_idx"] = (start + len(picked)) % len(names)
  state["kw_idx"] = kw_idx
  _save_state(state_path, state)
  return result


def summary_text(result: dict) -> str:
  """給桌寵頭上氣泡的一句話"""
  got = [(t, n) for t, _, n in result.get("topics", []) if n]
  if not got:
    return "剛去看了一下，沒有新文章"
  return "剛學了 " + "、".join(f"{t} {n} 篇" for t, n in got)
