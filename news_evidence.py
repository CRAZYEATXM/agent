"""
新聞類問題的證據卡片。

把「網路搜尋結果」與「本地知識庫的近期文章」合併成同一組卡片，
讓 7B 只負責逐張卡片寫重點，其餘確定性的事交給程式：

- 依正規化網址（沒有網址就用標題）去重，同一篇只留一張
- 日期視窗逐級放寬：當日 → 近 48 小時 → 近 7 天，湊滿 min_cards 張為止
- 距今天數、「含推測/評論」「AI輔助撰寫」標記由程式算好
- 沒有當日報導的說明、資料來源清單由程式在回覆前後附加，不靠模型記得
"""

from dataclasses import dataclass, field
from datetime import date
import re
from typing import Optional
from urllib.parse import urlsplit

from kb_common import canonical_url

DEFAULT_WINDOWS_DAYS = (0, 1, 7)

# 出現這些詞，代表內文可能含有分析、預期等非已確認事實的內容
_OPINION_HINTS = (
    "法人", "分析師", "本文認為", "專家", "有望", "可望", "看好", "預估", "預期",
)
# 論壇、網友討論類：整篇是網友的看法，不能寫成已確認的事實
_FORUM_HINTS = ("網友", "PTT", "股板", "貼文", "留言", "鄉民", "論壇", "Dcard")
_AI_WRITTEN_RE = re.compile(r"AI\s*輔助撰寫")
# 內文開頭常見的網頁雜訊：播放鈕文字、發布時間與瀏覽數
_BOILERPLATE_PREFIX_RE = re.compile(r"^(?:(?:聽新聞|點擊播放|點擊收聽)\s*)+")
_FURNITURE_RE = re.compile(r"^20\d{2}-\d{2}-\d{2}\s+\d{1,2}:\d{2}(?:\s+\d+)?\s*")
_TITLE_CHARS = 70
# 含數字與單位的句子，由程式挑出來放在卡片最前面，避免 7B 摘要時漏掉
_FACT_RE = re.compile(
    r"\d[\d,\.]*\s*(?:%|％|億|萬|兆|奈米|nm|倍|美元|元|家|座|名|人|項|筆|檔)"
)
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？])")

_RULES = (
    "【整理規則】\n"
    "1. 每則新聞的日期、標題、內容重點與來源，系統會自動逐條列出，你不要重寫逐條摘要。\n"
    "2. 你只負責寫「整體觀察」：用 1～2 句（不超過 120 字）點出這些新聞最重要的共同脈絡或最值得注意的一件事，"
    "不要標註來源編號，也不要在開頭加「整體觀察：」之類的標題。\n"
    "3. 只依上列卡片內容；卡片沒寫的細節、數字、人名、時程不要自行補充，也不要寫網址。"
    "全程使用繁體中文，不可使用簡體字。\n"
    "4. 標記「網友意見」的卡片是網友看法，不是已確認的事實，不可當成事實引用；"
    "標記「含推測/評論」的卡片，推測部分要寫成「法人認為…」「分析指出…」。\n"
    "5. 不同卡片是不同新聞，不要硬把它們合併成同一事件。\n"
)

# 這類標題通常是人物專訪、徵才、頒獎、活動，不是「大事」；只在名額夠時才保留
_LOW_VALUE_TITLE_RE = re.compile(
    r"專訪|人物採訪|人物專訪|系列報導|傑出.{0,6}(?:獎|人才)|頒獎|徵才|人才招募|"
    r"報名|講座|研討會|招生|開課"
)
# 內文尾端的網站導覽、作者資訊、相關文章等模板文字，從第一個出現處截掉
_TAIL_MARKERS = (
    "作者資訊", "此作者最新相關文章", "相關文章", "相關新聞", "延伸閱讀",
    "更多新聞", "責任編輯", "免責聲明", "版權所有", "訂閱電子報", "熱門新聞",
    "推薦閱讀", "你可能也喜歡", "【免責", "本文由 AI 輔助撰寫",
)
_EMPTY_FIELDS_RE = re.compile(r"(?:(?:發布|發佈|更新)時間\s*[:：]\s*)+(?!\d)")
_BYLINE_RE = re.compile(r"^[^\s。]{1,16}[｜|][^\s。]{1,16}[／/][^\s。]{1,10}報導\s*")
_OUTLET_SPLIT_RE = re.compile(r"\s+[-–—]\s+|\s*[|｜]\s*")


# 「科技」類問題的主題詞；標題命中權重大於內文
_TECH_TERMS = (
    "AI", "人工智慧", "晶片", "半導體", "輝達", "NVIDIA", "台積電", "伺服器", "機器人",
    "雲端", "資安", "軟體", "演算法", "量子", "無人機", "自駕", "蘋果", "微軟", "谷歌",
    "Google", "OpenAI", "特斯拉", "出口管制", "算力", "GPU", "記憶體", "電動車", "衛星",
    "太空", "製程", "晶圓", "大模型", "資料中心", "5G", "6G",
    "黃仁勳", "管制", "聽證", "國安", "禁令", "收購", "併購",
)
_TECH_QUERY_RE = re.compile(r"科技|AI|人工智慧|技術|晶片|半導體")
_FINANCE_QUERY_RE = re.compile(r"股|財經|大盤|投資|行情|基金|ETF|匯率|殖利率")
_MARKET_NOISE_RE = re.compile(
    r"\(\d{4}\)|\d{4,6}\.(?:SH|SZ|HK)|股價|盤中|收盤|跌停|漲停|成交量|籌碼|【即時新聞】"
    r"|野村|高盛|大摩|小摩|瑞銀|目標價|評等|外資"
)
_QUERY_STOP_RE = re.compile(
    r"今日|今天|最近|近期|最新|新聞|大事|重點|有什麼|有哪些|幫我|請問|查|的|是|嗎|呢|吧|一下"
    r"|問題|狀況|情況|怎麼樣|怎樣|如何|消息|動靜|進展|相關|發生|什麼|哪些|有沒有"
)


def _query_terms(query: str) -> list[str]:
  q = _QUERY_STOP_RE.sub(" ", query or "")
  terms = [t for t in re.split(r"[\s，。！？、,.!?]+", q) if len(t) >= 2]
  # 沒有空格的中文長詞（例如「晶圓廠」）：再拆成相鄰兩字，標題寫「晶圓代工」也對得上
  for t in list(terms):
    if len(t) >= 3 and re.fullmatch(r"[\u4e00-\u9fff]+", t):
      terms += [t[i:i + 2] for i in range(len(t) - 1)]
  if _TECH_QUERY_RE.search(query or ""):
    terms += list(_TECH_TERMS)
  return terms


def _relevance(title: str, body: str, query: str) -> int:
  """依問題主題給分：標題命中 +3（上限 9）、內文前段命中 +1（上限 4）；
  科技類問題遇到個股行情稿 -5。沒有 query 時一律 0（維持原排序）。"""
  if not query:
    return 0
  terms = _query_terms(query)
  head = body[:300]
  t_hits = sum(1 for t in terms if t.lower() in title.lower())
  b_hits = sum(1 for t in terms if t.lower() in head.lower())
  score = min(t_hits * 3, 9) + min(b_hits, 4)
  if (
      _TECH_QUERY_RE.search(query)
      and not _FINANCE_QUERY_RE.search(query)
      and _MARKET_NOISE_RE.search(title + " " + body[:120])
  ):
    score -= 5
  return score


@dataclass
class NewsCard:
  idx: int
  date: Optional[date]
  age_days: Optional[int]
  title: str
  source: str  # 網址或出處名稱
  body: str
  origin: str  # "web" 或 "local"
  facts: list[str] = field(default_factory=list)
  outlet: str = ""  # 媒體名稱（從標題尾端「 - 公視新聞」之類取出）
  flags: list[str] = field(default_factory=list)


def _parse_date(value) -> Optional[date]:
  if isinstance(value, date):
    return value
  m = re.match(r"\s*(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
  if not m:
    return None
  try:
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
  except ValueError:
    return None


def _domain(source: str) -> str:
  if source.lower().startswith("http"):
    host = urlsplit(source).netloc.lower()
    return host[4:] if host.startswith("www.") else host
  return source


def _card_key(source: str, title: str) -> str:
  if source.lower().startswith("http"):
    return "url:" + canonical_url(source)
  return "title:" + re.sub(r"\W+", "", title)[:40]


def _clip(text: str, limit: int) -> str:
  """在句子結尾截斷，避免停在半句話中間"""
  text = text.strip()
  if len(text) <= limit:
    return text
  cut = text[:limit]
  last = max(cut.rfind(c) for c in "。！？")
  if last >= limit * 0.5:
    return cut[: last + 1]
  return cut.rstrip() + "…"


_HOME_RE = re.compile(r"^(?:\S{1,8}首頁|首頁)\s+")
_RELATED_RE = re.compile(r"^(?:相關股票|相關新聞|相關文章)\s*")
_BRACKET_BYLINE_RE = re.compile(
    r"^\[[^\]]{1,16}\][^\s。，]{0,24}(?:記者|編輯|特派員)[^\s。，]{0,12}?(?:[／/][^\s。，]{0,8})?報導\s*"
)
_NEWS_SLASH_RE = re.compile(r"^新聞\s*[/／]\s*[^\s/／]{1,20}\s*[/／]\s*")
_TICKER_RE = re.compile(r"^\d{4,6}\s*[−\-+–]\s*\d+(?:\.\d+)?%\s*")
_DATELINE_RE = re.compile(r"^[^\s。，]{2,8}\d{1,2}月\d{1,2}日\s*[丨|｜]\s*")
_CHROME_RE = re.compile(r"^(?:搜尋|推播熱門報導|熱門報導|登入|會員登入|訂閱)\s+")
_STAMP_RE = re.compile(
    r"^20\d{2}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}\s*(?:[（(][^）)]{0,20}更新[）)])?\s*"
)
_CREDIT_RE = re.compile(r"^(?:採訪撰稿|採訪|撰稿|記者|文|編輯|責任編輯|攝影)\s*[:：]\s*\S{1,12}\s*")
_REPORTER_RE = re.compile(r"^(?:記者|編輯|特派員|作者)\s*\S{2,5}\s*[／/]\s*(?:編譯|綜合報導|報導|撰稿|攝影)?\s*")
_DATE_PROVIDER_RE = re.compile(r"^20\d{2}[-/]\d{1,2}[-/]\d{1,2}\s+\S{1,10}(?:提供|報導)\s*")


def _clean_body(body: str, title: str) -> str:
  """去掉內文開頭的雜訊：站名首頁、重複的標題、播放鈕、發布時間與瀏覽數、記者署名、相關股票等"""
  body = (body or "").strip()
  heads = []
  for t in (_split_outlet(title)[0], title):
    h = re.split(r"\s*[|｜]\s*", t)[0].strip().rstrip(".… ")
    if h and h not in heads:
      heads.append(h)
  prefix_pats = (
      _HOME_RE, _NEWS_SLASH_RE, _BOILERPLATE_PREFIX_RE, _FURNITURE_RE, _DATE_PROVIDER_RE,
      _TICKER_RE, _DATELINE_RE, _CHROME_RE, _STAMP_RE, _CREDIT_RE, _REPORTER_RE,
      _RELATED_RE, _BRACKET_BYLINE_RE, _BYLINE_RE,
  )
  for _ in range(8):  # 這些雜訊可能交錯出現，多掃幾輪
    before = body
    body = _EMPTY_FIELDS_RE.sub("", body).strip()
    for h in heads:
      if body.startswith(h):
        body = body[len(h):].strip()
    for pat in prefix_pats:
      body = pat.sub("", body).strip()
    if body == before:
      break
  # 截掉尾端模板文字；太靠近開頭的不截，避免誤刪正文
  cut = len(body)
  for m in _TAIL_MARKERS:
    pos = body.find(m, 120)
    if pos != -1:
      cut = min(cut, pos)
  body = body[:cut]
  body = re.sub(r"\s{2,}", " ", body).strip()
  return body


def _split_outlet(title: str) -> tuple[str, str]:
  """「標題 - 公視新聞」→ ("標題", "公視新聞")；尾段太長就不當成媒體名稱"""
  parts = _OUTLET_SPLIT_RE.split((title or "").strip())
  if len(parts) >= 2:
    tail = parts[-1].strip().rstrip(".… ")
    if 2 <= len(tail) <= 14:
      rest = [p.strip() for p in parts[:-1]]
      # 「標題|新創臺灣 - 僑新聞」這類：中間短短的是網站分類/頻道名，一併丟掉
      while len(rest) > 1 and len(rest[-1]) <= 14:
        rest.pop()
      return " - ".join(rest).strip(), tail
  return (title or "").strip(), ""


def _key_facts(body: str, limit: int = 2, max_len: int = 90) -> list[str]:
  """挑出前幾句含數字與單位的句子（依出現順序）"""
  out: list[str] = []
  for sent in _SENT_SPLIT_RE.split(body):
    sent = sent.strip()
    if 8 <= len(sent) <= max_len and _FACT_RE.search(sent) and sent not in out:
      out.append(sent)
    if len(out) >= limit:
      break
  return out


def _flags(shown_body: str, full_body: str) -> list[str]:
  flags: list[str] = []
  if any(h in shown_body for h in _OPINION_HINTS):
    flags.append("含推測/評論")
  if sum(shown_body.count(h) for h in _FORUM_HINTS) >= 2:
    flags.append("網友意見")
  if _AI_WRITTEN_RE.search(full_body):
    flags.append("AI輔助撰寫")
  return flags


def build_news_cards(
    web_entries: list[dict],
    local_entries: list[dict],
    today: date,
    min_cards: int = 3,
    max_cards: int = 5,
    windows: tuple[int, ...] = DEFAULT_WINDOWS_DAYS,
    card_max_chars: int = 800,
    query: str = "",
) -> list[NewsCard]:
  """
  web_entries：kb_ingest.filter_web_entries_for_kb 的輸出（date/source/title/body）。
  local_entries：local_kb.search_recent_entries 的輸出（date/title/url/summary）。
  同一篇文章網路版優先（較新、內文較完整）。
  """
  merged: dict[str, dict] = {}

  def add(origin: str, d, title: str, source: str, body: str) -> None:
    key = _card_key(source, title)
    if key in merged or not (body or "").strip():
      return
    merged[key] = {
        "origin": origin,
        "date": _parse_date(d),
        "title": (title or "").strip(),
        "source": (source or "").strip(),
        "body": body,
    }

  for e in web_entries:
    add("web", e.get("date"), e.get("title", ""), e.get("source", ""), e.get("body", ""))
  for e in local_entries:
    add("local", e.get("date"), e.get("title", ""), e.get("url") or "", e.get("summary", ""))

  for c in merged.values():
    c["age"] = None if c["date"] is None else max(0, (today - c["date"]).days)

  for c in merged.values():
    forum_hits = sum(c["body"].count(h) for h in _FORUM_HINTS)
    # 專訪類、網友討論稿都不算「大事」，只在名額不足時補位
    c["low"] = bool(_LOW_VALUE_TITLE_RE.search(c["title"])) or forum_hits >= 2

  dated = [c for c in merged.values() if c["age"] is not None]
  undated = [c for c in merged.values() if c["age"] is None]

  # 窗口逐級放寬時只計入「實質新聞」，人物專訪、活動類不佔名額
  windows = tuple(sorted(set(windows))) or DEFAULT_WINDOWS_DAYS
  chosen: list[dict] = []
  for w in windows:
    chosen = [c for c in dated if c["age"] <= w and not c["low"]]
    if len(chosen) >= min_cards:
      break
  for c in chosen:
    c["rel"] = _relevance(c["title"], c["body"], query)
  # 先新後舊；同一天內依相關度由高到低（沒有 query 時相關度都是 0，維持網路結果在前）
  chosen.sort(key=lambda c: (c["age"], -c["rel"]))
  if query:  # 明顯離題（相關度為負，例如個股行情稿）的卡片，只要夠湊 min_cards 就不放進來
    on_topic = [c for c in chosen if c["rel"] >= 0]
    if len(on_topic) >= min_cards:
      chosen = on_topic
  if len(chosen) < min_cards:  # 仍不足：先補日期不明，再補被降級的專訪/活動類
    chosen += undated[: min_cards - len(chosen)]
  if len(chosen) < min_cards:
    extra = sorted(
        (c for c in dated if c["low"] and c["age"] <= windows[-1]),
        key=lambda c: c["age"],
    )
    chosen += extra[: min_cards - len(chosen)]
  chosen = chosen[:max_cards]

  cards: list[NewsCard] = []
  for i, c in enumerate(chosen, start=1):
    clean_title, outlet = _split_outlet(c["title"])
    title = clean_title[:_TITLE_CHARS]
    full_body = _clean_body(c["body"], c["title"])
    shown = _clip(full_body, card_max_chars)
    cards.append(
        NewsCard(
            idx=i,
            date=c["date"],
            age_days=c["age"],
            title=title,
            source=c["source"],
            body=shown,
            origin=c["origin"],
            outlet=outlet,
            facts=[] if "網友意見" in _flags(shown, c["body"]) else _key_facts(shown),
            flags=_flags(shown, c["body"]),
        )
    )
  return cards


def freshness_label(age_days: Optional[int]) -> str:
  if age_days is None:
    return "日期未知"
  if age_days <= 0:
    return "今日"
  if age_days == 1:
    return "昨日"
  return f"{age_days}天前"


def render_news_prompt(cards: list[NewsCard], today: date) -> str:
  """組成放進 prompt 的證據卡片區塊（含整理規則）。
  標記為推測/評論、網友意見的卡片不放進 prompt：逐條列示時程式會照實標註，
  但整體觀察若參考它們，7B 容易把分析師看法寫成事實。全都被標記時才保留。"""
  facts_only = [c for c in cards if not c.flags or c.flags == ["AI輔助撰寫"]]
  cards = facts_only or cards
  lines = [
      f"\n【新聞證據卡片】（今天是 {today.isoformat()}；已依日期由新到舊排序，"
      "每張卡片是一則獨立新聞，不同卡片不要合併成同一事件）"
  ]
  for c in cards:
    date_txt = c.date.isoformat() if c.date else "日期未知"
    lines.append(
        f"[{c.idx}] {date_txt}（{freshness_label(c.age_days)}）｜{c.outlet or _domain(c.source)}｜{c.title}"
    )
    if c.flags:
      lines.append("標記：" + "、".join(c.flags))
    if c.facts:
      lines.append("重點句（必須寫進摘要）：" + " / ".join(c.facts))
    lines.append(f"內文：{c.body}")
    lines.append("")
  lines.append(_RULES)
  return "\n".join(lines)


def _lead_text(body: str, facts: list[str], target: int = 120, cap: int = 240) -> str:
  """取開頭幾句（新聞導言通常就是重點），不足再補含數字的重點句；一律在句尾截斷"""
  picked: list[str] = []
  total = 0
  for sent in _SENT_SPLIT_RE.split(body):
    sent = sent.strip()
    if len(sent) < 10:
      continue
    if total + len(sent) > cap and picked:
      break
    picked.append(sent)
    total += len(sent)
    if total >= target:
      break
  for f in facts:
    if total >= cap:
      break
    if not any(f in p or p in f for p in picked) and total + len(f) <= cap + 60:
      picked.append(f)
      total += len(f)
  text = "".join(picked)
  return _clip(text, cap) if len(text) > cap + 60 else text


def render_news_items(cards: list[NewsCard]) -> str:
  """由程式逐條列出新聞（日期、標題、媒體、導言與數字重點、來源編號）。
  內容直接取自文章，不經過 7B 改寫，所以日期與數字不會錯，長度也不會被模型壓縮。"""
  lines: list[str] = []
  for c in cards:
    date_txt = c.date.isoformat() if c.date else "日期未知"
    outlet = f"（{c.outlet}）" if c.outlet else ""
    lines.append(f"{c.idx}. 【{date_txt}】{c.title}{outlet}")
    notes = []
    if "網友意見" in c.flags:
      notes.append("網友討論，非已確認事實")
    elif "含推測/評論" in c.flags:
      notes.append("含推測/評論")
    if "AI輔助撰寫" in c.flags:
      notes.append("AI輔助撰寫")
    note = f"（{'、'.join(notes)}）" if notes else ""
    text = _lead_text(c.body, c.facts)
    lines.append(f"   {note}{text} [{c.idx}]")
    lines.append("")
  return "\n".join(lines).rstrip()


def news_answer_prefix(cards: list[NewsCard], today: date) -> str:
  """沒有任何當日卡片時，由程式在回覆開頭加註，不靠模型自己判斷"""
  if cards and not any(c.age_days == 0 for c in cards):
    return (
        f"今天（{today.isoformat()}）還沒有看到當日的新報導，"
        "以下是最近幾天的重點，日期已標在每一條：\n\n"
    )
  return ""


def _source_name(c: NewsCard) -> str:
  dom = _domain(c.source) if c.source.lower().startswith("http") else ""
  if c.outlet and dom:
    return f"{c.outlet}（{dom}）"
  return c.outlet or dom or c.source or "來源不明"


def render_sources(cards: list[NewsCard]) -> str:
  """回覆後附上簡短的資料來源（由程式產生）。完整網址不顯示，改由 source_urls_for_log 寫進 log"""
  if not cards:
    return ""
  lines = ["", "", "資料來源："]
  for c in cards:
    lines.append(f"[{c.idx}] {_source_name(c)}")
  return "\n".join(lines)


def source_urls_for_log(cards: list[NewsCard]) -> list[tuple[int, str]]:
  return [(c.idx, c.source) for c in cards if c.source.lower().startswith("http")]


_CITE_RE = re.compile(r"\[(\d{1,2})\]")
_LEAD_RE = re.compile(r"^(\s*(?:\d+[\.、)]|[-*•])\s*)?")


def inject_dates(answer: str, cards: list[NewsCard]) -> str:
  """
  由程式替每一條新聞補上【日期】：模型常忽略日期格式，日期不能靠它記得。
  以段落（空行分隔）為單位，段落內只引用一張卡片時，才在段首補日期；
  已經有該卡片日期或「【…】」開頭的段落不重複補。
  """
  by_idx = {c.idx: c for c in cards}
  blocks = re.split(r"(\n\s*\n)", answer)
  out: list[str] = []
  for blk in blocks:
    cited = {int(n) for n in _CITE_RE.findall(blk)} & set(by_idx)
    if len(cited) == 1 and not blk.lstrip().startswith("資料來源"):
      card = by_idx[next(iter(cited))]
      label = card.date.isoformat() if card.date else "日期未知"
      if label not in blk.split("[", 1)[0] and "【" not in blk[:12]:
        m = _LEAD_RE.match(blk)
        lead = m.group(0) if m else ""
        blk = f"{lead}【{label}】" + blk[len(lead):].lstrip()
    out.append(blk)
  return "".join(out)


_LIST_LINE_RE = re.compile(r"^\s*(?:\d+[\.、)]|[-*•])\s*")
_URL_RE = re.compile(r"https?://\S+")


_SIMPLIFIED_ONLY = set("这个们国产进厂圆导对时为与来说发现开关经机动业问题价买资项区网术报务实际会还从让给应该后种边头样东车线乐书写读华义总环将极体处别压层复础")


def looks_simplified(text: str) -> bool:
  """7B 偶爾會漂成簡體；出現兩個以上「只有簡體才有」的字就判定為簡體"""
  return sum(1 for ch in text if ch in _SIMPLIFIED_ONLY) >= 2


def tidy_overview(text: str, max_chars: int = 120) -> str:
  """模型不一定守規則：丟掉它自己重列的條列、資料來源與網址，
  不引用含「網友」的句子（網友看法不能當成整體結論），再硬性限制長度"""
  keep: list[str] = []
  for line in (text or "").splitlines():
    line = line.strip()
    if not line:
      continue
    if line.startswith(("資料來源", "本次參考", "參考資料")):
      break
    if _LIST_LINE_RE.match(line) or re.match(r"^\s*【?20\d{2}-\d{2}-\d{2}", line):
      continue
    if re.match(r"^(今日|最近|以下).{0,12}(如下|重點)[:：]?$", line):
      continue
    keep.append(_URL_RE.sub("", line).strip())
  out = "".join(keep).replace("**", "").strip()
  # 模型常自己加標籤，而且來源編號對不上（綜合性的話不屬於單一來源）：標籤與編號一律拿掉
  out = re.sub(r"^(?:整體觀察|整體來看|總結|綜合來看)\s*[:：，,]?\s*", "", out)
  out = re.sub(r"\s*(?:\[\d{1,2}\])+", "", out).strip()
  if looks_simplified(out):  # 簡體輸出整段不採用（逐條內容是程式列的，不受影響）
    return ""
  # 把每則新聞又串一遍＝複述清單（分號串接，或「包括A、B、C」），逐條內容已經列出，直接不要
  if len(re.findall(r"[；;]", out)) >= 2:
    return ""
  if re.search(r"(?:包括|包含|有).{0,40}、.{0,40}、", out) or out.count("、") >= 3:
    return ""
  # 句子層級過濾：含網友/論壇字眼的整句拿掉（分號也當成分句）
  parts = re.split(r"(?<=[。！？；;])", out)
  parts = [p for p in parts if p.strip() and not any(h in p for h in _FORUM_HINTS)]
  out = "".join(parts).strip()
  if len(out) > max_chars:
    cut = out[:max_chars]
    last = max(cut.rfind(c) for c in "。！？；;")
    if last >= 30:
      out = cut[:last].rstrip("；;，、") + "。"
    else:
      out = cut.rstrip() + "…"
  return out


def vector_hits_to_entries(
    hits: list[dict],
    all_chunks: list[dict],
    today: date,
    max_age_days: int = 7,
) -> list[dict]:
  """
  把向量搜尋結果轉成和 local_kb.search_recent_entries 相同的「文章」格式。
  向量搜尋命中的只是某一段，這裡用同一篇（同網址）的所有段落還原成完整內文；
  沒有日期、或超過 max_age_days 的不收（向量搜尋不知道「今天」，不能讓舊文章靠語意混進來）。
  """
  entries: list[dict] = []
  seen: set[str] = set()
  for h in hits:
    rec = h.get("chunk", {})
    d = _parse_date(rec.get("date"))
    if d is None:
      continue
    age = max(0, (today - d).days)
    if age > max_age_days:
      continue
    title = re.sub(r"\s+#\d+$", "", rec.get("name", "")).strip()
    url = rec.get("url", "") or ""
    key = ("u:" + canonical_url(url)) if url else ("t:" + title)
    if key in seen:
      continue
    seen.add(key)

    def same_article(c: dict) -> bool:
      if url:
        return c.get("url") == url
      return (
          c.get("zone") == rec.get("zone")
          and re.sub(r"\s+#\d+$", "", c.get("name", "")).strip() == title
      )

    pieces: dict[str, tuple[int, str]] = {}
    for c in all_chunks:
      if not same_article(c):
        continue
      m = re.search(r"#(\d+)$", c.get("name", ""))
      idx = int(m.group(1)) if m else 1
      snippet = c.get("code_snippet", "")
      if snippet.startswith(title):
        snippet = snippet[len(title):].lstrip("\n ")
      pieces.setdefault(c.get("content_hash") or snippet[:60], (idx, snippet))
    body = " ".join(t for _, t in sorted(pieces.values(), key=lambda x: x[0])) or rec.get(
        "code_snippet", ""
    )
    entries.append({
        "date": d,
        "age_days": age,
        "title": title,
        "url": url,
        "summary": body,
        "path": rec.get("file_path", ""),
        "key": key,
        "score": h.get("score", 0.0),
    })
  return entries