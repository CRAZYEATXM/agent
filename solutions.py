"""解法庫：存下 agent 自己寫過、已通過測試的元件，寫新元件時找相似的拿來參考寫法。

- 只在整份模組測試通過時存入（存的是 agent 自己的結果，沒有任何題目寫死在這裡）
- 用「元件名稱、簽名、說明、規則」的字詞重疊度找相似的，常見字的權重較低
- 只放進實作腦的提示詞；行為一律以這一題的規則和範例為準
- 每條記功過：被參考的元件最後通過算一次功勞，沒通過算一次失敗；失敗明顯較多就停用
- 交叉驗證：同一個元件每通過一次就多存一個版本（最多 MAX_VERSIONS 個），新舊版本互相跑對方的範例。
  每次執行的規格是各自抽樣的，比同一次裡幾個腦互相印證更接近獨立的證據；
  只有某一次誤會題目的版本，會在別次的範例上失敗而被停用
"""
from __future__ import annotations

import json
import math
import os
import re
import time

SOLUTIONS_FILE = "solutions.json"
MIN_SCORE = 0.2       # 相似度門檻（0～1）：寧可少拿，也不要拿不相干的來誤導；不相干的元件之間多半在 0.1 以下
MIN_SHARED = 3        # 至少要有幾個共同字詞
MAX_REFS = 2          # 一個元件最多參考幾條
MAX_CODE_CHARS = 1500  # 每條放進提示詞的程式碼長度上限
RETIRE_MARGIN = 2     # 失敗比功勞多這麼多次就停用
MAX_VERSIONS = 3      # 同一個模組的同一個元件最多留幾個版本

# 寫任何程式都會出現、不代表「在做什麼」的字
_STOP = {
    "self", "def", "class", "return", "returns", "none", "true", "false", "int", "str",
    "float", "bool", "list", "dict", "the", "and", "or", "if", "is", "of", "to", "in",
    "a", "an", "be", "x", "s", "n", "value", "error", "raise", "raises", "init",
}


def _words(text: str) -> set[str]:
  out: set[str] = set()
  for w in re.findall(r"[A-Za-z][A-Za-z0-9]*", text or ""):
    for part in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", w):   # CamelCase、snake_case 都拆開
      p = part.lower()
      if len(p) >= 2 and p not in _STOP:
        out.add(p)
  for run in re.findall(r"[一-鿿]+", text or ""):   # 中文取相鄰兩字
    out |= {run[i:i + 2] for i in range(len(run) - 1)}
  return out


def unit_text(name: str, signature: str, doc: str, rules: list[str]) -> str:
  return "\n".join([name or "", signature or "", doc or ""] + list(rules or []))


class SolutionLibrary:
  def __init__(self, cache_dir: str = ".agent_memory", path: str | None = None):
    self.path = path or os.path.join(cache_dir, SOLUTIONS_FILE)
    self.use = True              # False：只存不用（量測基準時用）
    self.exclude_same_module = False   # True：不參考同一個模組自己存的解法（批次量測時用）
    self.items: list[dict] = []
    self._load()

  # ─── 存取 ───
  def _load(self) -> None:
    try:
      with open(self.path, encoding="utf-8") as f:
        data = json.load(f)
      self.items = data if isinstance(data, list) else []
    except (OSError, ValueError):
      self.items = []

  def _save(self) -> None:
    os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
    tmp = self.path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
      json.dump(self.items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, self.path)

  def active(self) -> list[dict]:
    return [it for it in self.items if not it.get("retired")]

  # ─── 存入 ───
  def _versions(self, module: str, name: str) -> list[dict]:
    return [it for it in self.active() if it.get("module") == module and it.get("name") == name]

  def add(self, module: str, task: str, name: str, signature: str, doc: str,
          rules: list[str], code: str, examples: list[tuple[str, str]] | None = None,
          context: str = "", evaluate=None) -> tuple[bool, list[str]]:
    """存入一個通過的版本，並和同一個元件的其他版本交叉驗證。
    evaluate(code, examples) -> [bool]：examples 是 (snippet, expected)。
    回傳 (是否存入, 要印出的訊息)"""
    msgs: list[str] = []
    norm = lambda c: re.sub(r"\s+", " ", c or "").strip()
    olds = self._versions(module, name)
    if any(norm(o["code"]) == norm(code) for o in olds):
      return False, msgs
    new = {
        "id": f"{module}.{name}.{int(time.time() * 1000)}",
        "module": module, "task": task, "name": name, "signature": signature,
        "doc": doc, "rules": list(rules or []), "code": code,
        "examples": [list(e) for e in (examples or [])], "context": context or "",
        "wins": 0, "losses": 0, "retired": False,
        "created": time.strftime("%Y-%m-%d %H:%M"),
    }
    self.items.append(new)
    if evaluate is not None:
      for old in olds:
        for a, b in ((old, new), (new, old)):   # a 的程式跑 b 的範例
          if not b.get("examples"):
            continue
          ok = _all_ok(evaluate, a, b)
          a["wins" if ok else "losses"] += 1
          if not ok:
            who = "舊版本" if a is old else "這次的版本"
            msgs.append(f"{who}沒通過{'這次' if b is new else '之前一次'}的範例")
          if a["losses"] >= a["wins"] + RETIRE_MARGIN:
            a["retired"] = True
            msgs.append(f"解法庫停用：{module}.{name} 的一個版本（交叉驗證失敗 {a['losses']} 次）")
    vs = self._versions(module, name)
    if len(vs) > MAX_VERSIONS:   # 太多版本：去掉分數最低、最舊的
      worst = min(vs, key=lambda it: (it["wins"] - it["losses"], it["created"]))
      self.items.remove(worst)
    self._save()
    return new in self.items and not new["retired"], msgs

  # ─── 查詢 ───
  def find(self, name: str, signature: str, doc: str, rules: list[str],
           module: str = "", limit: int = MAX_REFS) -> list[tuple[float, dict]]:
    if not self.use:
      return []
    pool = [it for it in self.active()
            if not (self.exclude_same_module and module and it.get("module") == module)]
    if not pool:
      return []
    q = _words(unit_text(name, signature, doc, rules))
    if not q:
      return []
    docs = [_words(unit_text(it["name"], it["signature"], it.get("doc", ""), it.get("rules", [])))
            for it in self.active()]
    n = len(docs)
    df: dict[str, int] = {}
    for d in docs:
      for w in d:
        df[w] = df.get(w, 0) + 1
    idf = lambda w: math.log(1 + (n + 1) / (df.get(w, 0) + 1))
    scored = []
    for it in pool:
      d = _words(unit_text(it["name"], it["signature"], it.get("doc", ""), it.get("rules", [])))
      shared = q & d
      if len(shared) < MIN_SHARED:
        continue
      # 兩邊各自的重疊比例取較小的：一邊很長、一邊很短時不會被灌水
      score = min(sum(map(idf, shared)) / sum(map(idf, q)),
                  sum(map(idf, shared)) / sum(map(idf, d)))
      if score >= MIN_SCORE:
        scored.append((score, it))
    best: dict[tuple, tuple[float, dict]] = {}   # 同一個元件的多個版本只拿交叉驗證最好的那個
    for sc, it in scored:
      k = (it["module"], it["name"])
      cur = best.get(k)
      if cur is None or (it["wins"] - it["losses"]) > (cur[1]["wins"] - cur[1]["losses"]):
        best[k] = (sc, it)
    out = sorted(best.values(), key=lambda p: -p[0])
    return out[:limit]

  # ─── 功過 ───
  def credit(self, ids: list[str], ok: bool) -> list[str]:
    """回傳因此被停用的條目名稱"""
    retired = []
    for it in self.items:
      if it["id"] in ids:
        it["wins" if ok else "losses"] += 1
        if it["losses"] >= it["wins"] + RETIRE_MARGIN:
          it["retired"] = True
          retired.append(f"{it['module']}.{it['name']}")
    if ids:
      self._save()
    return retired


def _all_ok(evaluate, a: dict, b: dict) -> bool:
  code = (a.get("context", "").rstrip() + "\n\n" + a["code"]) if a.get("context") else a["code"]
  try:
    return all(evaluate(code, [tuple(e) for e in b["examples"]]))
  except Exception:
    return False


def refs_block(refs: list[dict]) -> str:
  if not refs:
    return ""
  parts = []
  for it in refs:
    code = it["code"].rstrip()
    if len(code) > MAX_CODE_CHARS:
      code = code[:MAX_CODE_CHARS] + "\n# …（後面省略）"
    parts.append(f"```python\n{code}\n```")
  return ("\n以前寫過、已通過測試的類似元件（只參考寫法和結構；這次的名稱、行為、"
          "要丟的例外一律以這一題的題目、規則和範例為準，它們有但這次沒要求的檢查不要照抄）：\n"
          + "\n".join(parts) + "\n")