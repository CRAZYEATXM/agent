"""
對話紀錄存檔：一天一個 .jsonl 檔，每行一筆。

- kind="chat"：使用者與桌寵的對話（role = user / assistant）
- kind="task"：寫程式任務的結果（role = event，附 goal、test_passed、target_file）
- kind="learn"：自主學習的結果（role = event，附 topics、total）

放在 .agent_memory/chat_logs/，不在 knowledge/ 底下：原始對話很雜，不直接當成知識被搜尋，
之後由日記整理過才放進記憶。聊天執行緒、學習執行緒、主執行緒都會寫，所以寫檔要上鎖。
"""
from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, ".agent_memory", "chat_logs")
KEEP_DAYS = 90          # 對話紀錄保留幾天
RESTORE_MESSAGES = 12   # 重開桌寵時載入今天最後幾句

_LOCK = threading.Lock()


def _path(day: date, log_dir: str) -> str:
  return os.path.join(log_dir, f"{day.isoformat()}.jsonl")


def append(role: str, text: str = "", kind: str = "chat", extra: dict | None = None,
           now: datetime | None = None, log_dir: str = LOG_DIR) -> None:
  """記一筆；寫檔失敗不影響桌寵運作"""
  t = now or datetime.now()
  rec = {"time": t.strftime("%Y-%m-%d %H:%M:%S"), "role": role, "kind": kind, "text": text or ""}
  if extra:
    rec.update({k: v for k, v in extra.items() if k not in rec})
  try:
    with _LOCK:
      os.makedirs(log_dir, exist_ok=True)
      with open(_path(t.date(), log_dir), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
  except OSError as e:
    print(f"[CHAT_LOG_ERR] {e!r}", flush=True)


def read_day(day: date, log_dir: str = LOG_DIR) -> list[dict]:
  """讀某一天的全部紀錄（壞掉的行略過）"""
  path = _path(day, log_dir)
  if not os.path.exists(path):
    return []
  out = []
  with _LOCK:
    try:
      with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    except OSError:
      return []
  for line in lines:
    try:
      rec = json.loads(line)
      if isinstance(rec, dict):
        out.append(rec)
    except ValueError:
      continue
  return out


def recent_chat(n: int = RESTORE_MESSAGES, day: date | None = None,
                log_dir: str = LOG_DIR) -> list[tuple[str, str]]:
  """某一天（預設今天）最後 n 句對話，格式同桌寵的 chat_history：[(role, content)]"""
  recs = [r for r in read_day(day or date.today(), log_dir)
          if r.get("kind") == "chat" and r.get("role") in ("user", "assistant")]
  return [(r["role"], r.get("text", "")) for r in recs[-n:]] if n > 0 else []


def days_with_logs(log_dir: str = LOG_DIR) -> list[date]:
  """有紀錄的日期（由舊到新）"""
  if not os.path.isdir(log_dir):
    return []
  days = []
  for name in os.listdir(log_dir):
    if name.endswith(".jsonl"):
      try:
        days.append(date.fromisoformat(name[:-6]))
      except ValueError:
        continue
  return sorted(days)


def prune(keep_days: int = KEEP_DAYS, today: date | None = None, log_dir: str = LOG_DIR) -> int:
  """刪掉超過 keep_days 天的紀錄檔，回傳刪了幾個"""
  limit = (today or date.today()) - timedelta(days=keep_days)
  removed = 0
  for d in days_with_logs(log_dir):
    if d < limit:
      try:
        os.remove(_path(d, log_dir))
        removed += 1
      except OSError:
        pass
  return removed
