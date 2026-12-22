"""
自主時間：桌寵閒著的時候，自己決定要做什麼。

分工（照「程式做確定的事、7b 只做窄任務」）：
- 程式：整理現況（時間、使用者多久沒說話、今天做過什麼、最近學了什麼、哪些程式沒寫好），
  決定「現在可以做哪些事」（每天次數上限、使用者在用電腦時不做重的事），執行、記錄。
- 7b：從可以做的事裡挑一件，寫出要查什麼／練什麼，加一句內心獨白。
  格式讀不懂、選了不能做的事、題目不安全 → 這次就休息。

行動清單是固定的，7b 不能自己下指令。
練習寫程式只寫在 practice/ 裡，不碰專案檔案和 generated_py/；
練習結果不存進解法庫和 lessons（7b 自己出的題目規格不一定對，避免污染跑分）。
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from typing import Callable

import chat_log
from news_evidence import looks_simplified

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUTONOMY_MINUTES = 30                 # 閒著時多久一次自主時間
DAILY_LIMITS = {"search": 6, "practice": 3, "notes": 2}   # 每天最多幾次（聊天照主動說話的規則）
HEAVY = {"practice"}                  # 重的事：使用者在用電腦時不做
USER_ACTIVE_MINUTES = 20              # 使用者這段時間內說過話，就當他在用電腦
RETRY_DAYS = 7                        # 重練：看最近幾天沒寫好的程式
NOTE_DAYS = 3                         # 整理筆記：看最近幾天學的文章
MAX_THOUGHT_CHARS = 40

PRACTICE_DIR = os.path.join(BASE_DIR, "practice")
PRACTICE_CODE_DIR = os.path.join(PRACTICE_DIR, "code")
PRACTICE_TEST_DIR = os.path.join(PRACTICE_DIR, "tests")
PRACTICE_FAIL_LOG = os.path.join(PRACTICE_DIR, "practice_failures.txt")
NOTES_DIR = os.path.join(BASE_DIR, "knowledge", "memory", "notes")
SELF_SEARCH_FILE = "auto_self.md"     # 自己想查的文章（auto_ 開頭：14 天後自動清掉、不進分類）
SELF_SEARCH_LABEL = "自己想查的"

ACTIONS = {
    "search": "查有興趣的東西",
    "practice": "練習寫程式",
    "notes": "整理筆記",
    "chat": "找使用者聊天",
    "rest": "休息",
}
_ACTION_WORDS = [("practice", r"練習|寫程式"), ("notes", r"筆記"), ("search", r"查"),
                 ("chat", r"聊天|找使用者"), ("rest", r"休息")]
# 自己出的練習題只能是純計算：碰檔案、網路、系統、無窮迴圈的一律不練
_UNSAFE = re.compile(
    r"檔案|文件|資料夾|目錄|路徑|刪除|移除檔|網路|網頁|網址|下載|上傳|爬蟲|爬取|系統|指令|命令列|終端機|"
    r"subprocess|\bos\b|shutil|socket|requests|urllib|open\s*\(|eval|exec|sleep|無限|無窮|執行緒|thread|"
    r"視窗|GUI|滑鼠|鍵盤|螢幕|資料庫|sql", re.I)
_CODE_TASK = re.compile(r"函式|類別|function|class|def\s", re.I)
# 自己出的題目要附一個具體例子（「例如 f([1, 2, 3]) → 2.0」），型別才不會模糊
_HAS_EXAMPLE = re.compile(r"例如.*?(?:→|->|=>|回傳|得到|結果是?)", re.S)
OWN_PRACTICE_MAX_FAILS = 2            # 自己出的題目失敗幾次就不再重練（多半是題目本身有歧義）


# ───────────────────────── 現況（程式整理） ─────────────────────────
def records_since(today: date, days: int, log_dir: str = chat_log.LOG_DIR) -> list[dict]:
  out = []
  for i in range(days - 1, -1, -1):
    out += chat_log.read_day(today - timedelta(days=i), log_dir)
  return out


def auto_records(recs: list[dict]) -> list[dict]:
  return [r for r in recs if r.get("kind") == "autonomy"]


def counts_today(today_recs: list[dict]) -> dict[str, int]:
  c: dict[str, int] = {}
  for r in auto_records(today_recs):
    c[r.get("action", "")] = c.get(r.get("action", ""), 0) + 1
  return c


def available_actions(now: datetime, counts: dict[str, int], last_user: datetime | None, *,
                      can_chat: bool, has_note_topics: bool) -> list[str]:
  user_active = last_user is not None and now - last_user < timedelta(minutes=USER_ACTIVE_MINUTES)
  out = []
  for a in ("search", "practice", "notes"):
    if counts.get(a, 0) >= DAILY_LIMITS[a]:
      continue
    if a in HEAVY and user_active:
      continue
    if a == "notes" and not has_note_topics:
      continue
    out.append(a)
  if can_chat:
    out.append("chat")
  out.append("rest")
  return out


def _norm(s: str) -> str:
  return re.sub(r"[\s\W_]+", "", s or "").lower()


def retry_candidates(recs: list[dict], limit: int = 3) -> list[str]:
  """最近沒寫好、之後也沒寫好過的程式題目（桌寵裡交辦的任務＋自己的練習；不含批次測試題，避免污染跑分），新的在前"""
  status: dict[str, tuple[str, bool]] = {}
  own_fails: dict[str, int] = {}
  user_goals: set[str] = set()
  for r in recs:   # 照時間順序，後面的結果蓋掉前面的
    if r.get("kind") == "task":
      goal, ok = r.get("goal") or r.get("text", ""), bool(r.get("test_passed"))
      user_goals.add(_norm(goal))
    elif r.get("kind") == "autonomy" and r.get("action") == "practice":
      goal, ok = r.get("content", ""), bool(r.get("ok"))
      if not ok:
        own_fails[_norm(goal)] = own_fails.get(_norm(goal), 0) + 1
    else:
      continue
    if goal:
      status.pop(_norm(goal), None)
      status[_norm(goal)] = (goal, ok)
  failed = [g for g, ok in status.values()
            if not ok and not _UNSAFE.search(g)   # 碰檔案／網路的不自己重練
            and (_norm(g) in user_goals or own_fails.get(_norm(g), 0) < OWN_PRACTICE_MAX_FAILS)]
  return list(reversed(failed))[:limit]


def recent_searches(recs: list[dict]) -> list[str]:
  return [r.get("content", "") for r in auto_records(recs) if r.get("action") == "search" and r.get("content")]


def note_topics(learned: list[tuple[str, str, str]], recs: list[dict], min_articles: int = 2) -> dict[str, list]:
  """可以整理成筆記的主題：最近學了至少 min_articles 篇、而且最近還沒整理過的。{主題: [(標題, 摘要)]}"""
  done = {r.get("content", "") for r in auto_records(recs) if r.get("action") == "notes"}
  by: dict[str, list] = {}
  for topic, title, summary in learned:
    by.setdefault(topic, []).append((title, summary))
  return {t: arts for t, arts in by.items() if len(arts) >= min_articles and t not in done}


def _period(now: datetime) -> str:
  h = now.hour
  return "深夜" if h < 5 else "早上" if h < 11 else "中午" if h < 13 else "下午" if h < 18 else "晚上"


def state_text(now: datetime, last_user: datetime | None, counts: dict[str, int], today_recs: list[dict],
               retry: list[str], topics: dict[str, list], searched: list[str], recent_titles: list[str]) -> str:
  lines = [f"- 現在是{_period(now)} {now:%H:%M}"]
  if last_user is None:
    lines.append("- 使用者今天還沒跟你說過話")
  else:
    mins = int((now - last_user).total_seconds() // 60)
    lines.append(f"- 使用者 {mins} 分鐘前跟你說過話" + ("（他可能正在用電腦）" if mins < USER_ACTIVE_MINUTES else ""))
  done = [r for r in auto_records(today_recs) if r.get("action") != "rest"][-4:]
  if done:
    lines.append("- 你今天稍早自己做過：" + "；".join(
        f"{ACTIONS.get(r.get('action'), '')}{('「' + r['content'][:20] + '」') if r.get('content') else ''}"
        for r in done))
  if recent_titles:
    lines.append("- 你最近看過的文章：" + "；".join(t[:30] for t in recent_titles[:5]))
  if searched:
    lines.append("- 最近已經自己查過（不要重複）：" + "；".join(s[:20] for s in searched[-6:]))
  if retry:
    lines.append("- 最近沒寫好的程式：\n" + "\n".join(f"  {i}. {g[:80]}" for i, g in enumerate(retry, 1)))
  if topics:
    lines.append("- 可以整理成筆記的主題：\n" + "\n".join(
        f"  {i}. {t}（{len(a)} 篇）" for i, (t, a) in enumerate(topics.items(), 1)))
  return "\n".join(lines)


# ───────────────────────── 7b 做選擇 ─────────────────────────
_HOW = {
    "search": "內容寫你想上網查的關鍵字（2～20 字，最好和你的興趣或最近看過的東西有關）",
    "practice": "內容寫「重練 編號」重練上面沒寫好的程式；或自己出一個小題目，格式像"
                "「寫一個函式 average，輸入數字串列，回傳平均值。例如 average([1, 2, 3]) → 2.0」，"
                "一定要寫清楚輸入的型別，並附一個「例如 … → …」；只能是字串、數字、串列這類純計算，不能碰檔案、網路、系統",
    "notes": "內容寫上面主題的編號",
    "chat": "內容寫「無」",
    "rest": "內容寫「無」",
}


def choose_prompt(persona: str, state: str, avail: list[str]) -> str:
  opts = "\n".join(f"- {ACTIONS[a]}：{_HOW[a]}" for a in avail)
  return (
      f"{persona}\n"
      "現在是你的自由時間，沒有人叫你做事。看看下面的現況，照你自己的興趣和心情，決定接下來要做什麼。\n\n"
      f"【現況】\n{state}\n\n"
      f"【你現在可以做的事】\n{opts}\n\n"
      "只照下面的格式輸出三行，不要多寫：\n"
      "行動：<上面其中一件事的名稱>\n"
      "內容：<照那件事的說明寫>\n"
      "想法：<一句內心獨白，說你為什麼想做這件事，20 字以內，口語>\n"
      "全程繁體中文。"
  )


def _field(text: str, name: str) -> str:
  m = re.search(rf"^\s*[-*]?\s*{name}\s*[:：]\s*(.*)$", text or "", re.M)
  return m.group(1).strip().strip("「」<>\"'") if m else ""


def _match_action(s: str) -> str | None:
  for key, label in ACTIONS.items():
    if label in s:
      return key
  for key, pat in _ACTION_WORDS:
    if re.search(pat, s):
      return key
  return None


def practice_task_ok(task: str) -> bool:
  return (15 <= len(task) <= 200 and not looks_simplified(task) and not _UNSAFE.search(task)
          and bool(_CODE_TASK.search(task)) and bool(_HAS_EXAMPLE.search(task)))


def parse_choice(text: str, avail: list[str], retry: list[str], topics: list[str],
                 searched: list[str]) -> tuple[dict | None, str]:
  """回傳 (選擇, 不採用的原因)。選擇 = {action, content, thought}"""
  action = _match_action(_field(text, "行動"))
  if action is None:
    return None, "讀不出選了哪件事"
  if action not in avail:
    return None, f"選了現在不能做的事（{ACTIONS[action]}）"
  content = _field(text, "內容")
  thought = _field(text, "想法")
  if looks_simplified(thought) or _SIMPLIFIED_BITS.search(thought):
    thought = ""
  thought = thought[:MAX_THOUGHT_CHARS]
  if action in ("chat", "rest"):
    return {"action": action, "content": "", "thought": thought}, ""
  if action == "search":
    q = re.sub(r"^(?:查|搜尋|關鍵字)\s*[:：]?\s*", "", content).strip()
    if not (2 <= len(q) <= 30) or looks_simplified(q) or q in ("無", "<", ">"):
      return None, f"查詢詞不能用：{content!r}"
    if _norm(q) in {_norm(s) for s in searched}:
      return None, f"最近已經查過：{q}"
    return {"action": action, "content": q, "thought": thought}, ""
  if action == "notes":
    m = re.search(r"\d+", content)
    pick = topics[int(m.group()) - 1] if m and 1 <= int(m.group()) <= len(topics) else \
        next((t for t in topics if t in content), None)
    if pick is None:
      return None, f"筆記主題對不上：{content!r}"
    return {"action": action, "content": pick, "thought": thought}, ""
  # practice
  m = re.match(r"^\s*重練\s*(\d+)", content)
  if m:
    n = int(m.group(1))
    if not 1 <= n <= len(retry):
      return None, f"重練編號不存在：{content!r}"
    return {"action": action, "content": retry[n - 1], "thought": thought, "retry": True}, ""
  if not practice_task_ok(content):
    return None, f"練習題目不能用（太短、太長、簡體、不是寫程式、沒附「例如 … → …」，或碰到檔案／網路／系統）：{content!r}"
  return {"action": action, "content": content, "thought": thought}, ""


# ───────────────────────── 執行 ─────────────────────────
# 筆記的「我的想法」不要的寫法：哪篇筆記都說得通的空話。出現就換個溫度重寫一次
_NOTE_BANNED = re.compile(
    r"多元化|多元發展|複雜性|揭示了?|機遇|挑戰|總之|綜上所述|總而言之|首先|其次|值得我們|"
    r"顯示了|反映了|不可忽視|息息相關")
# 零星的簡體字（整段只有一兩個字時，looks_simplified 抓不到）
_SIMPLIFIED_BITS = re.compile(r"至于|由于|对于|关于|终于|于是|[这们说时为发会还过经观么样让从门东车马头买卖实现问题应该觉学习维计数据库处输语]")


def note_banned(text: str) -> bool:
  return bool(_NOTE_BANNED.search(text) or _SIMPLIFIED_BITS.search(text))


def note_prompt(persona: str, topic: str, articles: list[tuple[str, str]]) -> str:
  src = "\n".join(f"{i}. {t[:60]}：{s}" for i, (t, s) in enumerate(articles[:6], 1))
  return (
      f"{persona}\n"
      f"你最近看了幾篇「{topic}」的文章，要在自己的筆記最後寫一段「我的想法」。\n"
      "寫法：\n"
      "- 只挑一篇你最有感覺的（開頭說是第幾篇），說它哪裡讓你在意、你自己的看法或疑問。不用把每篇都串起來。\n"
      "- 不要重述文章裡的數字、金額、人名（筆記上面已經有原文摘要了），只寫你的想法。\n"
      "- 口語、具體，不要用「多元化、複雜性、揭示、機遇與挑戰、總之」這種哪裡都能用的話。\n"
      "- 80～200 字，全程繁體中文。\n\n"
      f"【文章】\n{src}\n"
  )


def note_thought_ok(text: str) -> bool:
  t = (text or "").strip()
  return len(t) >= 40 and not t.startswith("LLM 呼叫失敗") and not looks_simplified(t) \
      and not _SIMPLIFIED_BITS.search(t)


def note_facts(articles: list[tuple[str, str]]) -> str:
  """重點整理：程式直接放每篇文章的標題和原本的摘要，一個字都不經過模型（事實不會被改錯）"""
  lines = []
  for i, (title, summary) in enumerate(articles[:6], 1):
    lines.append(f"{i}. {title.strip()}")
    if summary.strip():
      lines.append(f"   {summary.strip()}")
  return "\n".join(lines)


def save_note(day: date, topic: str, thought: str, articles: list[tuple[str, str]],
              notes_dir: str = NOTES_DIR) -> str:
  os.makedirs(notes_dir, exist_ok=True)
  slug = re.sub(r"[^\w]+", "", topic)[:20] or "note"
  path = os.path.join(notes_dir, f"{day.isoformat()}_{slug}.md")
  i = 2
  while os.path.exists(path):
    path = os.path.join(notes_dir, f"{day.isoformat()}_{slug}_{i}.md")
    i += 1
  with open(path, "w", encoding="utf-8") as f:
    f.write(f"# 我的筆記：{topic}（{day.isoformat()}）\n\n"
            f"【重點整理】（文章原本的摘要）\n{note_facts(articles)}\n\n"
            f"【我的想法】\n{thought.strip()}\n")
  return path


def run_practice(task: str, llm: Callable, *, bases=None, log=print,
                 code_dir: str = PRACTICE_CODE_DIR, test_dir: str = PRACTICE_TEST_DIR,
                 fail_log: str = PRACTICE_FAIL_LOG) -> dict:
  """用多腦管線練習一題，只寫在 practice/ 裡；失敗紀錄寫到 practice/practice_failures.txt（不混進 agent_failures.txt）"""
  import main
  os.makedirs(code_dir, exist_ok=True)
  os.makedirs(test_dir, exist_ok=True)
  taken = {f[:-3] for f in os.listdir(BASE_DIR) if f.endswith(".py")}
  taken |= {f[:-3] for f in getattr(main, "PROTECTED_CORE_FILES", ()) if f.endswith(".py")}
  old_log = main.FAIL_LOG_FILE
  main.FAIL_LOG_FILE = fail_log
  try:
    res = main.run_pipeline(task, llm, code_dir=code_dir, test_dir=test_dir, log=log,
                            lesson_store=None, avoid_names=taken, solutions=None, bases=bases)
  finally:
    main.FAIL_LOG_FILE = old_log
  return {"ok": bool(res.get("ok")), "module_path": res.get("module_path", ""),
          "error": res.get("error", ""),
          "failed_units": [u["name"] for u in res.get("units", []) if not u.get("passed_all")]}


def result_line(choice: dict, outcome: dict) -> str:
  """記進對話紀錄、顯示在頭上的一句結果"""
  a, c = choice["action"], choice.get("content", "")
  if a == "search":
    n = outcome.get("saved", 0)
    return f"🔍 自己查了「{c}」，" + (f"存了 {n} 篇新文章" if n else "沒有找到新文章")
  if a == "practice":
    head = "💻 重練" if choice.get("retry") else "💻 練習"
    if outcome.get("ok"):
      return f"{head}寫程式：成功 ✅"
    why = outcome.get("error") or ("、".join(outcome.get("failed_units", [])) + " 沒寫好"
                                    if outcome.get("failed_units") else "測試沒全過")
    return f"{head}寫程式：沒寫好 ❌（{why[:40]}）"
  if a == "notes":
    return f"📝 整理了「{c}」的筆記" if outcome.get("ok") else f"📝 想整理「{c}」的筆記，但沒寫好"
  if a == "chat":
    return "💬 想找你聊天"
  return "😴 休息一下"