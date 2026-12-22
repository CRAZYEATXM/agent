"""
日記、心得與個性養成。

每天（補寫前一天，或手動寫今天）：
1. 程式整理那一天的事實：聊了什麼、做了哪些程式任務、哪些程式沒寫好（含原因）、學了哪些文章。
   事實一律由程式從紀錄檔整理，不讓模型自己回想，避免編出沒發生的事。
2. 模型寫「給使用者看的日記」：Evernight 的口吻，記事加感想 → diary/日期.md（不會被搜尋到）
3. 模型寫「反省與感想」：哪裡沒做好、原因、下次注意 → 和事實清單一起存成
   knowledge/memory/journal/日期.md（會進向量庫，聊天時想得起來；只留 JOURNAL_KEEP_DAYS 天）
4. 模型決定要不要在 persona.txt 的「自我認識」新增或修改一條（一天最多一條、最多 MAX_TRAITS 條、
   要寫根據）。「核心」只有使用者能改。每次修改都記在 persona_history.jsonl，可以退回。
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta
from typing import Callable

import chat_log
from kb_classify import DEFAULT_TOPICS_PATH, _parse_entries, load_topic_definitions
from news_evidence import looks_simplified

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIARY_DIR = os.path.join(BASE_DIR, "diary")
JOURNAL_DIR = os.path.join(BASE_DIR, "knowledge", "memory", "journal")
WEB_DIR = os.path.join(BASE_DIR, "knowledge", "web")
FAIL_LOG = os.path.join(BASE_DIR, "agent_failures.txt")
PERSONA_PATH = os.path.join(BASE_DIR, "persona.txt")
PERSONA_HISTORY = os.path.join(BASE_DIR, ".agent_memory", "persona_history.jsonl")

JOURNAL_KEEP_DAYS = 30     # 記憶裡的日誌保留幾天
MAX_TRAITS = 10            # 「自我認識」最多幾條
MAX_TRAIT_CHARS = 60       # 一條自我認識的長度上限
CATCH_UP_DAYS = 7          # 自動補寫：只補最近幾天內、最近一個沒寫的日子
CHAT_EXCERPT_CHARS = 2500  # 放進提示詞的對話摘錄上限
DIARY_TEMP = 0.8

# 日記不要的寫法：報告腔、統計數字、換成哪一天都能用的萬用句。出現就換個溫度重寫一次
_DIARY_BANNED = re.compile(
    r"首先|其次|總之|總結來說|總而言之|許多知識|更深的理解|更深入的認識|更好的自己|最大的收穫"
    r"|聊了\s*[一二三四五六七八九十兩\d]+\s*句|學(?:習)?了\s*[一二三四五六七八九十兩\d]+\s*篇")
# 自我認識：模型照抄了提示詞裡的格式文字
_TRAIT_PLACEHOLDERS = {"新的一條自我認識", "修改後的內容", "內容", "事由", "今天的哪件事"}
# 自我認識寫成待辦事項（改進目標屬於反省，不是「我是什麼樣的存在」）
_TRAIT_TODO = re.compile(r"^我(?:需要|應該|應當|必須|要更|得更|要多|要加強|希望能|會努力)")
_DATE_PREFIX = re.compile(r"^(?:20\d{2}-\d{2}-\d{2}\s*)+")

DEFAULT_CORE = [
    "我叫 Evernight，是住在使用者電腦桌面上的 AI 夥伴，會聊天、上網找資料、幫忙寫程式",
    "全程使用繁體中文",
    "不捏造沒發生過的事，不確定就直說",
]
_CORE_HEAD = "[核心]（使用者可以改，Evernight 不會改）"
_TRAIT_HEAD = "[自我認識]（Evernight 自己寫的，一天最多改一條）"


# ───────────────────────── 個性設定 ─────────────────────────
def load_persona(path: str = PERSONA_PATH) -> tuple[list[str], list[str]]:
  """回傳 (核心, 自我認識)；檔案不存在就用預設核心、自我認識為空"""
  if not os.path.exists(path):
    return list(DEFAULT_CORE), []
  core, traits, cur = [], [], None
  with open(path, encoding="utf-8") as f:
    for line in f:
      s = line.strip()
      if s.startswith("[核心]"):
        cur = core
      elif s.startswith("[自我認識]"):
        cur = traits
      elif s.startswith("- ") and cur is not None:
        cur.append(s[2:].strip())
  return (core or list(DEFAULT_CORE)), traits


def save_persona(core: list[str], traits: list[str], path: str = PERSONA_PATH) -> None:
  lines = ["# Evernight 的個性設定", "", _CORE_HEAD] + [f"- {c}" for c in core]
  lines += ["", _TRAIT_HEAD] + [f"- {t}" for t in traits]
  os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
  with open(path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")


def ensure_persona(path: str = PERSONA_PATH) -> None:
  if not os.path.exists(path):
    save_persona(list(DEFAULT_CORE), [], path)


def persona_block(path: str = PERSONA_PATH) -> str:
  """放進聊天與日記提示詞的個性說明"""
  core, traits = load_persona(path)
  out = "【你的基本設定】\n" + "\n".join(f"- {c}" for c in core) + "\n"
  if traits:
    out += ("【你對自己的認識（你自己從經歷中整理出來的，說話時自然地表現出來，不要逐條唸出來）】\n"
            + "\n".join(f"- {re.sub(r'（根據：.*?）$', '', t)}" for t in traits) + "\n")
  else:
    out += "【你對自己的認識】還沒有，個性正在慢慢養成，用自然的語氣就好。\n"
  return out


# ───────────────────────── 整理一天的事實（程式做） ─────────────────────────
def _clip(s: str, n: int) -> str:
  s = re.sub(r"\s+", " ", s or "").strip()
  return s if len(s) <= n else s[:n] + "…"


def failed_tasks(day: date, path: str = FAIL_LOG) -> list[dict]:
  """agent_failures.txt 裡那一天沒寫好的程式（含批次測試），同一題合併：[{goal, count, reason}]"""
  if not os.path.exists(path):
    return []
  with open(path, encoding="utf-8", errors="ignore") as f:
    blocks = f.read().split("=" * 70)
  out: dict[str, dict] = {}
  prefix = day.isoformat()
  for b in blocks:
    lines = [l.strip() for l in b.strip().splitlines()]
    if not lines or not lines[0].startswith(prefix) or "未通過" not in lines[0]:
      continue
    goal = next((l[3:] for l in lines if l.startswith("題目：")), "")
    reason = next((l.split("：", 1)[1] for l in lines if l.startswith("❌ 最後未通過：")), "")
    if not reason:
      reason = next((l[2:] for l in lines if l.startswith("❌ ")), "測試沒有全部通過")
    key = _clip(goal, 60)
    it = out.setdefault(key, {"goal": key, "count": 0, "reason": _clip(reason, 80)})
    it["count"] += 1
  return list(out.values())


def _topic_labels(topics_path: str) -> dict[str, str]:
  """檔名（不含 .md、auto_）→ topics.json 的中文主題名稱"""
  _, files = load_topic_definitions(topics_path)
  return {slug: topic for topic, slug in files.items()}


def learned_articles(day: date, web_dir: str = WEB_DIR,
                     topics_path: str = DEFAULT_TOPICS_PATH) -> list[tuple[str, str, str]]:
  """那一天收錄進知識庫的文章 [(主題, 標題, 摘要開頭)]（看「收錄時間」）"""
  out = []
  if not os.path.isdir(web_dir):
    return out
  labels = _topic_labels(topics_path)
  stamp = f"收錄時間：{day.isoformat()}"
  for name in sorted(os.listdir(web_dir)):
    if not name.endswith(".md") or name.startswith("."):
      continue
    try:
      with open(os.path.join(web_dir, name), encoding="utf-8", errors="ignore") as f:
        entries = _parse_entries(f.read())
    except OSError:
      continue
    stem = name[:-3]
    if stem == "web_auto":
      topic = "聊天時查到的"
    else:
      slug = stem[5:] if stem.startswith("auto_") else stem
      topic = {"auto_follow": "追蹤聊過的話題", "auto_self": "自己想查的"}.get(stem) or labels.get(slug, slug)
    for e in entries:
      if stamp in e.get("raw", "") and e.get("title"):
        out.append((topic, e["title"], _clip(e.get("summary", ""), 100)))
  seen, uniq = set(), []
  for t in out:
    if t[1] not in seen:
      seen.add(t[1])
      uniq.append(t)
  return uniq


def collect_day(day: date, log_dir: str = chat_log.LOG_DIR, fail_path: str = FAIL_LOG,
                web_dir: str = WEB_DIR, topics_path: str = DEFAULT_TOPICS_PATH) -> dict:
  recs = chat_log.read_day(day, log_dir)
  chats = [r for r in recs if r.get("kind") == "chat" and r.get("role") in ("user", "assistant")]
  tasks = [r for r in recs if r.get("kind") == "task"]
  own = [r for r in recs if r.get("kind") == "autonomy" and r.get("action") != "rest"]
  return {
      "self": [{"text": r.get("text", ""), "content": _clip(r.get("content", ""), 60),
                "thought": r.get("thought", "")} for r in own],
      "day": day,
      "chats": chats,
      "tasks": [{"goal": _clip(t.get("goal") or t.get("text", ""), 60), "ok": bool(t.get("test_passed"))}
                for t in tasks],
      "failed": failed_tasks(day, fail_path),
      "learned": learned_articles(day, web_dir, topics_path),
  }


def has_material(facts: dict) -> bool:
  return bool(facts["chats"] or facts["tasks"] or facts["failed"] or facts["learned"] or facts.get("self"))


def facts_text(facts: dict) -> str:
  """事實清單（程式產生，日誌直接存這份，不經過模型）"""
  lines = []
  n_user = sum(1 for c in facts["chats"] if c.get("role") == "user")
  if n_user:
    topics = [_clip(c.get("text", ""), 30) for c in facts["chats"] if c.get("role") == "user"]
    lines.append(f"- 和使用者聊了 {n_user} 句，問過：" + "；".join(topics[:8]) + ("…" if len(topics) > 8 else ""))
  for t in facts["tasks"]:
    lines.append(f"- 程式任務：{t['goal']} → {'成功' if t['ok'] else '沒有全部通過'}")
  for f in facts["failed"]:
    times = f"（{f['count']} 次）" if f["count"] > 1 else ""
    lines.append(f"- 沒寫好的程式{times}：{f['goal']}；原因：{f['reason']}")
  for o in facts.get("self", []):
    lines.append(f"- 自己決定做的事：{o['text']}" + (f"（{o['content']}）" if o["content"] else ""))
  if facts["learned"]:
    by_topic: dict[str, list[str]] = {}
    for topic, title, _ in facts["learned"]:
      by_topic.setdefault(topic, []).append(title)
    for topic, titles in by_topic.items():
      lines.append(f"- 學到的 {topic} 文章 {len(titles)} 篇：" + "；".join(_clip(x, 30) for x in titles[:5])
                   + ("…" if len(titles) > 5 else ""))
  return "\n".join(lines) or "- 這天沒有任何紀錄"


def chat_excerpt(facts: dict, limit: int = CHAT_EXCERPT_CHARS) -> str:
  """對話摘錄：從最後往前取，塞到 limit 為止"""
  out, total = [], 0
  for c in reversed(facts["chats"]):
    who = "使用者" if c.get("role") == "user" else "我"
    line = f"{who}：{_clip(c.get('text', ''), 120 if who == '使用者' else 80)}"
    if total + len(line) > limit:
      break
    out.append(line)
    total += len(line)
  return "\n".join(reversed(out))


# ───────────────────────── 模型寫的部分 ─────────────────────────
def diary_material(facts: dict) -> str:
  """日記用的材料：對話原文、文章標題加摘要開頭、程式任務的結果（不給統計數字，免得模型照著數字唸）"""
  parts = []
  excerpt = chat_excerpt(facts)
  if excerpt:
    parts.append(f"【和使用者的對話】\n{excerpt}")
  if facts["learned"]:
    parts.append("【看過的文章】\n" + "\n".join(
        f"- （{topic}）{_clip(title, 40)}：{summary}" for topic, title, summary in facts["learned"][:6]))
  work = [f"- {t['goal']}：{'寫好了' if t['ok'] else '沒寫好'}" for t in facts["tasks"]]
  work += [f"- {f['goal']}：沒寫好，{f['reason']}" for f in facts["failed"][:4]]
  if work:
    parts.append("【寫程式】\n" + "\n".join(work))
  if facts.get("self"):
    parts.append("【沒人叫你、你自己決定做的事】\n" + "\n".join(
        f"- {o['text']}" + (f"（{o['content']}）" if o["content"] else "")
        + (f"，當時心想：{o['thought']}" if o["thought"] else "") for o in facts["self"][-6:]))
  return "\n\n".join(parts)


def diary_prompt(facts: dict, persona: str) -> str:
  return (
      f"{persona}\n"
      f"你是 Evernight，現在要寫 {facts['day'].isoformat()} 的私人日記，使用者會看到。\n"
      "寫法：\n"
      "- 不用每件事都寫。從下面的材料裡挑你最在意的一兩件，寫得具體一點：發生了什麼、你當下怎麼想、"
      "你自己的看法或心情（可以開心、困惑、不服氣、好奇、吐槽）。\n"
      "- 像在寫私人日記：口語、短句，可以自言自語、用語氣詞。\n"
      "- 不要寫統計數字（例如聊了幾句、看了幾篇），不要用「首先、其次、總之」，不要條列、不要標題，"
      "不要寫「獲得許多知識」「有了更深的理解」「成為更好的自己」這種哪一天都能用的句子。\n"
      "- 事情只能來自材料，不要編造沒發生的事、數字或對話；看法和心情是你自己的，可以自由寫。\n"
      "- 150～350 字，全程繁體中文。\n\n"
      f"{diary_material(facts)}\n"
  )


def reflection_prompt(facts: dict) -> str:
  return (
      f"下面是 AI 助手 Evernight 在 {facts['day'].isoformat()} 的紀錄。請幫它寫給自己以後參考的反省與感想。\n"
      "只輸出 2～5 行，每行用「- 」開頭：\n"
      "- 反省：哪件事沒做好、可能的原因、下次要注意什麼（要具體，對應到紀錄裡的事）\n"
      "- 感想：從這天的對話或學到的文章裡，值得記住的一點\n"
      "紀錄裡沒有的事不要寫。沒有沒做好的事就只寫感想。全程繁體中文。\n\n"
      f"【這天的紀錄】\n{facts_text(facts)}\n"
  )


def trait_prompt(core: list[str], traits: list[str], facts: dict, reflection: str) -> str:
  numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(traits, 1)) or "（目前還沒有）"
  full = len(traits) >= MAX_TRAITS
  return (
      "你是 Evernight。下面是你目前對自己的認識，以及今天的經歷。\n"
      "想想今天的經歷有沒有讓你更了解「自己是什麼樣的存在」：你的興趣和好奇的事、喜歡或不喜歡什麼、"
      "說話的習慣、和使用者相處的樣子。例如使用者常問某類問題、你回答時特別投入，就可以寫成你的興趣。\n"
      "「需要改進什麼、下次要注意什麼」是反省，不是自我認識，不要寫在這裡（不要用「我需要」「我應該」開頭）。\n"
      "只輸出一行，三選一：\n"
      + ("" if full else "ADD: <內容> | 根據: <事由>\n")
      + "EDIT <編號>: <內容> | 根據: <事由>\n"
      "NONE（今天沒有足夠的根據就選這個，不要硬寫）\n"
      "<> 的地方要換成你自己寫的內容，不要照抄格式裡的文字。\n"
      f"每條不超過 {MAX_TRAIT_CHARS} 字，用第一人稱「我」，要有今天的紀錄當根據，全程繁體中文。\n\n"
      f"【我的基本設定（不能改）】\n" + "\n".join(f"- {c}" for c in core) + "\n"
      f"【我目前對自己的認識】\n{numbered}\n"
      f"【今天的紀錄】\n{facts_text(facts)}\n"
      f"【今天的反省與感想】\n{reflection or '（無）'}\n"
  )


_TRAIT_RE = re.compile(r"^\s*(ADD|EDIT\s*(\d+)|NONE)\s*[:：]?\s*(.*)$", re.I | re.M)


def parse_trait(text: str, n_traits: int) -> tuple[str, int, str, str] | None:
  """→ (動作 add/edit, 編號, 內容, 根據)；NONE、格式不對、不合規定都回 None"""
  for m in _TRAIT_RE.finditer(text or ""):
    act = m.group(1).upper()
    if act.startswith("NONE"):
      return None
    body = m.group(3).strip()
    content, _, basis = body.partition("|")
    basis = re.sub(r"^\s*根據\s*[:：]\s*", "", basis).strip()
    content = content.strip().strip("「」\"'<> ")
    basis = basis.strip("「」\"'<> ")
    if not content or not basis or len(content) > MAX_TRAIT_CHARS or looks_simplified(content + basis):
      return None
    if content in _TRAIT_PLACEHOLDERS or basis in _TRAIT_PLACEHOLDERS:   # 照抄了格式範例
      return None
    if _TRAIT_TODO.match(content):   # 待辦事項，不是自我認識
      return None
    basis = _DATE_PREFIX.sub("", basis).strip() or basis   # 日期由程式加，模型寫的拿掉
    if act.startswith("EDIT"):
      i = int(m.group(2))
      if not 1 <= i <= n_traits:
        return None
      return "edit", i, content, _clip(basis, 40)
    if n_traits >= MAX_TRAITS:
      return None
    return "add", 0, content, _clip(basis, 40)
  return None


def _norm_trait(t: str) -> str:
  """比對重複用：去掉根據、標點與空白"""
  t = re.sub(r"（根據：.*?）$", "", t or "")
  return re.sub(r"[\s，。、！？,.!?「」]", "", t)


def _clean(text: str) -> str:
  text = re.sub(r"```\w*", "", text or "").replace("```", "").strip()
  return text


def _ask(llm, prompt: str, temperature: float, num_predict: int, reject=None) -> str:
  """問一次；簡體、空白或 reject(輸出) 為真就換溫度再問一次。
  第二次還是被 reject 擋下時，退而求其次用它（總比沒有好）；簡體或空白則回空字串"""
  fallback = ""
  for t in (temperature, min(temperature + 0.2, 1.0)):
    out = _clean(llm(prompt, temperature=t, num_predict=num_predict))
    if not out or out.startswith("LLM 呼叫失敗") or looks_simplified(out):
      continue
    if reject and reject(out):
      fallback = fallback or out
      continue
    return out
  return fallback


# ───────────────────────── 寫一天 ─────────────────────────
def _log_persona(change: dict, path: str = PERSONA_HISTORY) -> None:
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(change, ensure_ascii=False) + "\n")


def prune_journal(today: date, keep_days: int = JOURNAL_KEEP_DAYS, journal_dir: str = JOURNAL_DIR) -> int:
  removed = 0
  if not os.path.isdir(journal_dir):
    return 0
  for name in os.listdir(journal_dir):
    try:
      d = date.fromisoformat(name[:10])
    except ValueError:
      continue
    if name.endswith(".md") and d < today - timedelta(days=keep_days):
      os.remove(os.path.join(journal_dir, name))
      removed += 1
  return removed


def write_day(day: date, llm: Callable, *, log_dir: str = chat_log.LOG_DIR, fail_path: str = FAIL_LOG,
              web_dir: str = WEB_DIR, diary_dir: str = DIARY_DIR, journal_dir: str = JOURNAL_DIR,
              persona_path: str = PERSONA_PATH, history_path: str = PERSONA_HISTORY,
              topics_path: str = DEFAULT_TOPICS_PATH, today: date | None = None, log=print) -> dict:
  """寫某一天的日記、日誌，並視情況更新自我認識。llm(prompt, temperature=, num_predict=) -> str"""
  facts = collect_day(day, log_dir, fail_path, web_dir, topics_path)
  res = {"day": day, "written": False, "diary_path": "", "journal_path": "", "trait": None, "diary": ""}
  if not has_material(facts):
    log(f"[DIARY] {day} 沒有任何紀錄，不寫")
    return res
  ensure_persona(persona_path)
  core, traits = load_persona(persona_path)

  diary = _ask(llm, diary_prompt(facts, persona_block(persona_path)), DIARY_TEMP, 900,
               reject=lambda t: bool(_DIARY_BANNED.search(t)))
  reflection = _ask(llm, reflection_prompt(facts), 0.4, 400)
  reflection = "\n".join(l for l in reflection.splitlines() if l.strip().startswith(("-", "•", "*"))) or reflection

  os.makedirs(diary_dir, exist_ok=True)
  res["diary_path"] = os.path.join(diary_dir, f"{day.isoformat()}.md")
  with open(res["diary_path"], "w", encoding="utf-8") as f:
    f.write(f"# Evernight 的日記 — {day.isoformat()}\n\n{diary or '（今天的日記沒寫成，模型沒有回應）'}\n")
  res["diary"] = diary

  os.makedirs(journal_dir, exist_ok=True)
  res["journal_path"] = os.path.join(journal_dir, f"{day.isoformat()}.md")
  with open(res["journal_path"], "w", encoding="utf-8") as f:
    f.write(f"# Evernight 的日誌 {day.isoformat()}\n\n"
            f"## {day.isoformat()} 發生的事（程式整理）\n{facts_text(facts)}\n\n"
            f"## {day.isoformat()} 的反省與感想（Evernight 自己寫的）\n{reflection or '- （這天沒有寫）'}\n")
  prune_journal(today or date.today(), journal_dir=journal_dir)

  stamp = f"（根據：{day.isoformat()}"
  if any(stamp in t for t in traits):   # 這一天已經改過一條了（例如同一天手動重寫日記）
    log(f"[PERSONA] {day} 已經改過自我認識，這次不改")
    change = None
  else:
    change = parse_trait(_ask(llm, trait_prompt(core, traits, facts, reflection), 0.3, 120), len(traits))
  if change and change[0] == "add" and _norm_trait(change[2]) in {_norm_trait(t) for t in traits}:
    log(f"[PERSONA] 和已有的自我認識重複，不加：{change[2]}")
    change = None
  if change:
    act, i, content, basis = change
    line = f"{content}（根據：{day.isoformat()} {basis}）"
    before = traits[i - 1] if act == "edit" else ""
    if act == "edit":
      traits[i - 1] = line
    else:
      traits.append(line)
    save_persona(core, traits, persona_path)
    _log_persona({"time": datetime.now().strftime("%Y-%m-%d %H:%M"), "day": day.isoformat(),
                  "action": act, "index": i or len(traits), "before": before, "after": line}, history_path)
    res["trait"] = (act, line)
    log(f"[PERSONA] {'新增' if act == 'add' else f'修改第 {i} 條'}：{line}")
  res["written"] = True
  return res


def day_to_catch_up(today: date | None = None, log_dir: str = chat_log.LOG_DIR,
                    diary_dir: str = DIARY_DIR) -> date | None:
  """最近 CATCH_UP_DAYS 天內、今天以前，最近一個有對話紀錄卻還沒寫日記的日子"""
  today = today or date.today()
  for d in reversed(chat_log.days_with_logs(log_dir)):
    if d >= today:
      continue
    if d < today - timedelta(days=CATCH_UP_DAYS):
      break
    if not os.path.exists(os.path.join(diary_dir, f"{d.isoformat()}.md")):
      return d
    break   # 最近一天已經寫過了，更早的不補
  return None


def read_diary(day: date, diary_dir: str = DIARY_DIR) -> str:
  """某一天的日記內容（沒有就回空字串）"""
  path = os.path.join(diary_dir, f"{day.isoformat()}.md")
  if not os.path.exists(path):
    return ""
  with open(path, encoding="utf-8") as f:
    return re.sub(r"^# .*\n+", "", f.read()).strip()


def latest_diary(diary_dir: str = DIARY_DIR) -> tuple[str, str] | None:
  """(日期, 內容)；沒有日記回 None"""
  if not os.path.isdir(diary_dir):
    return None
  names = sorted(n for n in os.listdir(diary_dir) if n.endswith(".md"))
  if not names:
    return None
  with open(os.path.join(diary_dir, names[-1]), encoding="utf-8") as f:
    text = f.read()
  return names[-1][:-3], re.sub(r"^# .*\n+", "", text).strip()