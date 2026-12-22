"""
主動說話：學到東西主動分享、每天打招呼、太久沒互動就開話題。

規則（程式判斷，不交給模型）：
- 主動訊息之間至少隔 COOLDOWN_MINUTES（打招呼一天一次，不算進冷卻時間）
- 上一句主動訊息使用者還沒回，就不再主動說下一句（避免使用者離開時累積一整排）
- 使用者 QUIET_AFTER_USER_MINUTES 內才剛說過話、或桌寵在忙，不打擾
模型只負責把一兩句話寫出來；寫壞了（空白、簡體、太長）就不說。
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from news_evidence import looks_simplified

COOLDOWN_MINUTES = 60          # 主動訊息之間至少隔多久
QUIET_AFTER_USER_MINUTES = 20  # 使用者剛說過話的這段時間內不主動開口
IDLE_MINUTES = 60              # 使用者多久沒互動，就主動開話題
MAX_CHARS = 150                # 主動訊息的長度上限


def why_not_talk(now: datetime, *, busy: bool, last_proactive: datetime | None, last_user: datetime | None,
                 last_counted: datetime | None = ..., cooldown_min: int = COOLDOWN_MINUTES,
                 quiet_min: int = QUIET_AFTER_USER_MINUTES) -> str:
  """不能主動說話的原因；可以說就回空字串。
  last_proactive：上一句主動訊息（任何種類，用來判斷「還沒被回」）
  last_counted：上一句「算進冷卻時間」的主動訊息（打招呼不算）；沒給就等於 last_proactive"""
  if last_counted is ...:
    last_counted = last_proactive
  if busy:
    return "桌寵正在忙"
  if last_proactive and (last_user is None or last_user < last_proactive):
    return "上一句主動說的話你還沒回"
  if last_counted and now - last_counted < timedelta(minutes=cooldown_min):
    return f"距離上次主動說話才 {int((now - last_counted).total_seconds() // 60)} 分鐘（要隔 {cooldown_min} 分鐘）"
  if last_user and now - last_user < timedelta(minutes=quiet_min):
    return f"你 {int((now - last_user).total_seconds() // 60)} 分鐘前才說過話（{quiet_min} 分鐘內不打擾）"
  return ""


def can_talk(now: datetime, **kw) -> bool:
  return not why_not_talk(now, **kw)


def should_open_topic(now: datetime, last_user: datetime | None, idle_min: int = IDLE_MINUTES) -> bool:
  """使用者超過 idle_min 分鐘沒互動（從沒互動過也算，從開機時間起算由呼叫端決定）"""
  return last_user is not None and now - last_user >= timedelta(minutes=idle_min)


def _bigrams(text: str) -> set[str]:
  t = re.sub(r"\s+", "", text or "").lower()
  out = {t[i:i + 2] for i in range(len(t) - 1)}
  return {b for b in out if not re.fullmatch(r"[\W_]+", b)}


def choose_share(articles: list[dict], recent_user_texts: list[str]) -> dict | None:
  """從這輪新學的文章裡，挑和使用者最近問過的話最相關的一篇（看標題的二字詞重疊）；都不相關就挑追蹤話題或第一篇"""
  if not articles:
    return None
  asked = set().union(*(_bigrams(t) for t in recent_user_texts)) if recent_user_texts else set()

  def score(a: dict) -> tuple:
    return (len(_bigrams(a.get("title", "")) & asked), a.get("topic") == "追蹤話題")
  return max(articles, key=score)


def clean_reply(text: str, max_chars: int = MAX_CHARS) -> str:
  """模型寫的主動訊息：去掉引號、標籤、多餘的行；空白、簡體或失敗訊息回空字串"""
  t = re.sub(r"```\w*", "", text or "").replace("```", "").strip()
  if not t or t.startswith("LLM 呼叫失敗") or looks_simplified(t):
    return ""
  t = re.sub(r"^(?:Evernight|助手|回覆|訊息)\s*[:：]\s*", "", t)
  t = " ".join(l.strip() for l in t.splitlines() if l.strip())
  t = t.strip("「」\"'")
  if len(t) > max_chars:
    cut = t[:max_chars]
    last = max(cut.rfind(c) for c in "。！？!?")
    t = cut[:last + 1] if last >= 20 else cut + "…"
  return t


def share_prompt(persona: str, article: dict, recent_user_texts: list[str]) -> str:
  asked = "；".join(t[:40] for t in recent_user_texts[-5:]) or "（最近沒聊什麼）"
  body = re.sub(r"\s+", " ", article.get("body", ""))[:300]
  return (
      f"{persona}\n"
      "你剛剛自己上網看到一篇文章，想主動跟使用者說。用一到兩句話：說你看到了什麼、你自己的一點想法，"
      "如果和使用者最近問過的事有關就順便提一下，最後可以問他要不要聽更多。\n"
      "只寫要說的話，不要開場白、不要條列。內容只能來自下面的文章，不要編造。全程繁體中文，100 字以內。\n\n"
      f"【文章】{article.get('title', '')}\n{body}\n\n"
      f"【使用者最近問過】{asked}\n"
  )


def greet_prompt(persona: str, yesterday_diary: str, yesterday_user_texts: list[str], today: date) -> str:
  material = ""
  if yesterday_diary:
    material += f"【你昨天的日記】\n{yesterday_diary[:500]}\n"
  if yesterday_user_texts:
    material += "【使用者昨天問過】" + "；".join(t[:40] for t in yesterday_user_texts[-5:]) + "\n"
  return (
      f"{persona}\n"
      f"今天是 {today.isoformat()}，使用者剛打開電腦，你要主動跟他打招呼。用一到兩句話，"
      "可以順著昨天的事接一句（只能用下面材料裡有的事，沒有就單純打招呼）。\n"
      "只寫要說的話，不要開場白、不要條列。全程繁體中文，80 字以內。\n\n"
      f"{material or '（沒有昨天的紀錄）'}"
  )


def topic_prompt(persona: str, recent_titles: list[str], recent_user_texts: list[str]) -> str:
  material = ""
  if recent_titles:
    material += "【你最近自己看過的文章】\n" + "\n".join(f"- {t[:40]}" for t in recent_titles[:6]) + "\n"
  if recent_user_texts:
    material += "【使用者最近問過】" + "；".join(t[:40] for t in recent_user_texts[-5:]) + "\n"
  return (
      f"{persona}\n"
      "使用者已經一陣子沒跟你說話了。你想主動開個話題：從你的興趣、最近看過的文章，或使用者最近在意的事挑一個，"
      "用一到兩句話開口，最好帶一個輕鬆的問題讓他好回答。\n"
      "只寫要說的話，不要開場白、不要條列。事情只能來自下面的材料，不要編造。全程繁體中文，80 字以內。\n\n"
      f"{material or '（沒有材料，就聊聊你自己的興趣）'}"
  )
