import json
import os
import re


RETIRE_AFTER = 3   # 被用了這麼多次都沒幫上忙的經驗，自動淘汰


def real_error_type(text: str) -> str | None:
  """管線驗證結果裡「真的例外」的類型（error X: / raised X:）；答案不對、沒有例外就回傳 None"""
  m = re.search(r"\b(?:error|raised)\s+([A-Z]\w*(?:Error|Exception|Exit|Interrupt))\b", text)
  return m.group(1) if m else None


class LessonStore:

  def __init__(self, cache_dir: str = ".agent_memory"):
    self.filepath = os.path.join(cache_dir, "lessons.json")
    os.makedirs(cache_dir, exist_ok=True)
    self.lessons = self._load()

  def _load(self) -> list[dict]:
    if not os.path.exists(self.filepath):
      return []
    try:
      with open(self.filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
      return []

  def save(self) -> None:
    with open(self.filepath, "w", encoding="utf-8") as f:
      json.dump(self.lessons, f, ensure_ascii=False, indent=2)

  @staticmethod
  def is_error_observation(obs: str) -> bool:
    error_patterns = [
        r"Traceback \(most recent call last\):",
        r"\b(OSError|FileNotFoundError|KeyError|AttributeError|TypeError|ValueError|IndexError|SyntaxError|IndentationError|ImportError|ModuleNotFoundError|AssertionError)\b",
        r"\bFAILED\s*\(",
        r"執行終端機指令逾時",
        r"執行終端機指令失敗",
    ]
    return any(re.search(p, obs) for p in error_patterns)

  @staticmethod
  def extract_error_type(obs: str) -> str:
    m = re.search(
        r"\b(OSError|FileNotFoundError|KeyError|AttributeError|TypeError|ValueError|IndexError|SyntaxError|IndentationError|ImportError|ModuleNotFoundError|AssertionError)\b",
        obs,
    )
    if m:
      return m.group(1)
    if "FAILED" in obs:
      return "TestFailed"
    if "逾時" in obs:
      return "TimeoutError"
    return "RuntimeError"

  @staticmethod
  def extract_targets(text: str) -> list[str]:
    targets = set()
    for fn in re.findall(r"\b[\w\-]+\.(?:py|md|txt|json)\b", text):
      targets.add(fn)

    noise_tokens = {
        "Traceback",
        "AssertionError",
        "FileNotFoundError",
        "ModuleNotFoundError",
        "TestCase",
        "Errors",
        "Warnings",
        "ERROR",
        "Errno",
        "Invalid",
        "FAIL",
        "FAILED",
        "File",
        "Ran",
        "Users",
        "Desktop",
        "ASUS",
    }
    for cls in re.findall(r"\b[A-Z][A-Za-z0-9_]{2,}\b", text):
      if cls not in noise_tokens:
        targets.add(cls)
    return sorted(targets)

  @staticmethod
  def _build_pitfall_summary(error_type: str, error_excerpt: str) -> str:
    lines = [ln.strip() for ln in error_excerpt.splitlines() if ln.strip()]
    picked = ""
    for ln in reversed(lines):
      if f"{error_type}:" in ln or "Error:" in ln:
        picked = ln
        break
    if not picked:
      for ln in reversed(lines):
        if error_type in ln or "Error" in ln or "FAILED" in ln:
          picked = ln
          break
    if not picked:
      picked = lines[-1] if lines else f"發生 {error_type}"

    compact = re.sub(r"\s+", " ", picked).strip()
    return compact[:180]

  def record_error(
      self,
      error_type: str,
      error_excerpt: str,
      targets: list[str] | None = None,
  ) -> dict:
    target_list = sorted(set(targets or []))
    pitfall = self._build_pitfall_summary(error_type, error_excerpt)
    excerpt_trimmed = error_excerpt.strip()[:600]

    for item in self.lessons:
      if not item.get("verified") and item.get("error_type") == error_type:
        existing_targets = set(item.get("targets", []))
        if not target_list or existing_targets.intersection(target_list):
          item["targets"] = sorted(existing_targets | set(target_list))
          item["pitfall"] = pitfall
          item["error_excerpt"] = excerpt_trimmed
          self.save()
          return item

    entry = {
        "targets": target_list,
        "error_type": error_type,
        "pitfall": pitfall,
        "solution": "",
        "error_excerpt": excerpt_trimmed,
        "verified": False,
    }
    self.lessons.append(entry)
    self.save()
    return entry

  def resolve_lesson(self, lesson: dict) -> None:
    pitfall = lesson.get("pitfall", "").strip()
    solution = lesson.get("solution", "").strip()
    error_type = lesson.get("error_type", "RuntimeError")
    targets = sorted(set(lesson.get("targets", [])))

    if not pitfall or not solution:
      return

    for item in self.lessons:
      if not item.get("verified") and item.get("error_type") == error_type:
        existing_targets = set(item.get("targets", []))
        if not targets or existing_targets.intersection(targets):
          item["targets"] = sorted(existing_targets | set(targets))
          item["pitfall"] = pitfall
          item["solution"] = solution
          item["verified"] = True
          item.pop("error_excerpt", None)
          self.save()
          return

    self.add_lesson({
        "targets": targets,
        "error_type": error_type,
        "pitfall": pitfall,
        "solution": solution,
    })

  def add_lesson(self, lesson: dict) -> None:
    pitfall = lesson.get("pitfall", "").strip()
    solution = lesson.get("solution", "").strip()
    if not pitfall or not solution:
      return

    for item in self.lessons:
      if (
          item.get("pitfall") == pitfall
          and item.get("solution") == solution
      ):
        item["verified"] = True
        item.pop("error_excerpt", None)
        self.save()
        return

    self.lessons.append({
        "targets": lesson.get("targets", []),
        "error_type": lesson.get("error_type", "RuntimeError"),
        "pitfall": pitfall,
        "solution": solution,
        "verified": True,
        "uses": 0,
        "wins": 0,
    })
    self.save()

  def mark_used(self, lesson: dict) -> None:
    """這條經驗被放進提示詞一次"""
    lesson["uses"] = lesson.get("uses", 0) + 1
    if lesson["uses"] >= RETIRE_AFTER and not lesson.get("wins"):
      lesson["retired"] = True
    self.save()

  def mark_win(self, lesson: dict) -> None:
    """用了這條經驗之後，真的修好了"""
    lesson["wins"] = lesson.get("wins", 0) + 1
    lesson.pop("retired", None)
    self.save()

  def find_for_error(
      self, error_type: str, context_text: str = "", limit: int = 1
  ) -> list[dict]:
    """只在發生錯誤時呼叫：精準尋找同類錯誤且已驗證有解法的條目；找不到則回傳空清單"""
    if not error_type:
      return []

    err_lower = error_type.strip().lower()
    ctx_lower = context_text.lower()
    ctx_tokens = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}", ctx_lower))
    generic_tokens = {
        "the", "and", "for", "with", "from", "import", "test", "file",
        "error", "code", "def", "class", "return", "none", "true", "false",
    }

    scored = []
    for item in self.lessons:
      if not item.get("verified") or item.get("retired"):
        continue
      solution = str(item.get("solution", "")).strip()
      if not solution:
        continue

      item_err = str(item.get("error_type", "")).strip().lower()
      if item_err == "runsummary" or item_err != err_lower:
        continue

      targets = item.get("targets", [])
      target_hits = sum(1 for t in targets if t and t.lower() in ctx_lower)

      lesson_text = f"{item.get('pitfall', '')} {solution}".lower()
      lesson_tokens = set(re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}", lesson_text))
      meaningful_overlap = len((ctx_tokens & lesson_tokens) - generic_tokens)

      score = target_hits * 3 + meaningful_overlap
      if target_hits >= 1 or meaningful_overlap >= 2:
        scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:limit]]

  def find_relevant(self, context_text: str, limit: int = 3) -> list[dict]:
    context_lower = context_text.lower()
    scored = []
    for item in self.lessons:
      if not str(item.get("solution", "")).strip():
        continue
      targets = item.get("targets", [])
      score = sum(1 for t in targets if t.lower() in context_lower)
      if item.get("error_type", "").lower() in context_lower:
        score += 1
      if item.get("verified"):
        score += 1
      if score > 0:
        scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:limit]]

# ───────────────────────── 你寫的經驗 ─────────────────────────
USER_LESSONS_FILE = "my_lessons.txt"


def load_user_lessons(path: str = USER_LESSONS_FILE) -> list[tuple[list[str], str]]:
  """讀你寫的經驗。每行一條：「關鍵字1, 關鍵字2 | 經驗內容」；關鍵字寫 * 代表每個題目都套用；# 開頭是註解。
  每次呼叫都重新讀檔，所以 agent 跑到一半你改了檔案，下一個步驟就會用到新內容"""
  if not os.path.exists(path):
    return []
  out = []
  try:
    with open(path, encoding="utf-8") as f:
      for line in f:
        line = line.strip()
        if not line or line.startswith("#") or "|" not in line:
          continue
        keys, text = line.split("|", 1)
        keys = [k.strip().lower() for k in re.split(r"[,，、]", keys) if k.strip()]
        if keys and text.strip():
          out.append((keys, text.strip()))
  except OSError:
    return []
  return out


def user_lessons_for(text: str, path: str = USER_LESSONS_FILE, limit: int = 8) -> list[str]:
  """和這段文字（題目、元件名稱、規則）有關的經驗"""
  low = text.lower()
  hits = [t for keys, t in load_user_lessons(path) if "*" in keys or any(k in low for k in keys)]
  return list(dict.fromkeys(hits))[:limit]