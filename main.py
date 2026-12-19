from __future__ import annotations

import ast
import dataclasses
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
from dataclasses import dataclass, field
from typing import Callable

from code_edit import EditError, apply_edit, find_definitions
from lessons import LessonStore, real_error_type, user_lessons_for
from retriever import CodeRetriever
from solutions import SolutionLibrary, refs_block
import requests
from workspace_paths import (
    GENERATED_CODE_DIR,
    GENERATED_TEST_DIR,
    build_subprocess_env,
    normalize_new_file_path,
)

# 本地 Ollama 服務位址與使用的模型名稱
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:7b-instruct"
# 單次請求的 context 長度（token）。qwen2.5-coder 支援到 32k，8192 在一般顯卡上負擔不大
NUM_CTX = 8192
# 角色說明：寫程式一律走下方的多腦管線（新建模組、修改既有檔案都是）

# 單次回應最多產生幾個 token。沒有上限時，模型一旦陷入重複會一路生成到塞滿上下文，
# 造成逾時、風扇狂轉。整檔 WRITE 約 1000～1500 token，2048 足夠
NUM_PREDICT = 2048
# 串流時「連續多久沒收到任何字」就視為卡住；整體最長等待時間
LLM_IDLE_TIMEOUT = 60
LLM_TOTAL_TIMEOUT = 300
# 預設保護的核心檔案清單：在純測試驗證任務時，避免模型直接覆寫這些既有檔案
PROTECTED_CORE_FILES = {
    "code_parser.py",
    "retriever.py",
    "main.py",
    "lessons.py",
    "solutions.py",
    "agent_parser.py",
    "workspace_paths.py",
}



# ======================================================================
# 多腦管線（寫程式的主架構）
# 流程總覽：
#
# 流程（每一步都由程式串接，模型一次只做一件事）：
#   1. 規格腦  ：題目 → 元件清單（函式/類別）＋範例（資料格式，程式會檢查語法）
#   2. 實作腦  ：每個元件各寫 k 份（不同溫度）
#   3. 程式驗證：在子行程用範例執行每一份，留下通過的；
#                若所有實作對某範例的答案一致卻與期望不同 → 判定「範例可疑」並排除
#   4. 除錯腦  ：只有沒有任何一份全過時才啟動（最多 MAX_DEBUG 輪）
#   5. 測試腦  ：額外給測試資料；只有「和已驗證實作答案一致」的才保留
#   6. 程式組檔：模組檔與 unittest 檔都由程式產生，再實際執行一次
#
# 模型輸出格式（行式，比 JSON 好守）：
#   MODULE: text_utils
#   DEF: def is_palindrome(s: str) -> bool
#   DOC: 忽略大小寫與空白判斷是否回文
#   EX: is_palindrome("A man a plan") => False
#   EX: s = Stack(); s.push(1); s.pop() => 1
#   EX: Stack().pop() => raises IndexError
# ======================================================================

K_SAMPLES = 5
BASE_DIR = "code_library"   # 底稿庫：放你準備好的程式，寫新元件時找最像的一份當基礎改寫
BASE_MIN_SCORE = 0.70       # 相似度門檻（第一批：真的相似 0.74～0.80，不相干的最高 0.69；log 會印出每次的分數）
BASE_EMBED_CHARS = 1200     # 一份底稿送去轉向量的字元上限
SAMPLE_TEMPS = [0.1, 0.6, 0.7, 0.8, 0.8]
ENOUGH_PASSING = 2
MAX_DEBUG = 3
REWRITE_FROM_SCRATCH = True   # 修正時不帶舊程式碼（7B 會照抄 bug），改成附注意事項重寫
USE_DIAGNOSIS = True          # 除錯前先讓模型用文字診斷原因（不准寫程式）
DIAG_TEMPS = [0.3, 0.7]
DIAG_MODEL_NAME = None         # 例如 "qwen2.5-coder:14b-instruct"；None 表示沿用實作用的模型
EVAL_TIMEOUT = 10
MAX_EXTRA_TESTS = 4
USE_LESSONS = False    # 自動記下的「錯誤 → 修法」經驗：從沒幫上忙，還會把只對單一題目有效的錯修法存起來再套用（bank 的 <= 改成 <），先關閉
ENABLE_REVIEW = True   # 全過之後再讓審查腦對照規則和程式碼找漏洞（False 則略過，省模型呼叫）


# ───────────────────────── 資料結構 ─────────────────────────
@dataclass
class Example:
    snippet: str          # 例如 "s = Stack(); s.push(1); s.pop()"
    expected: str         # 例如 "1"；或 "raises IndexError"
    source: str = "spec"  # spec / testbrain
    rule: int = -1        # 這個範例對應第幾條規則（0 = 邊界範例，-1 = 未標示）


@dataclass
class Unit:
    name: str
    signature: str
    doc: str = ""
    examples: list[Example] = field(default_factory=list)
    code: str = ""
    suspect: list[Example] = field(default_factory=list)
    passed_all: bool = False
    note: str = ""
    pool: list[str] = field(default_factory=list)  # 通過全部範例的候選
    failing: list[tuple[str, str, str]] = field(default_factory=list)  # (範例, 期望, 實際)
    deferred: list[Example] = field(default_factory=list)  # 看起來可疑、但可能是依賴元件的問題：連帶修正也修不好才排除
    deferred_note: dict[str, str] = field(default_factory=dict)
    task: str = ""   # 題目原文，避免規格腦的一句話說明漏掉規則
    context_iface: str = ""                               # 依賴元件的介面摘要（程式碼太長或模型被帶偏時的簡化版）
    others: frozenset = frozenset()                  # 同模組其他元件的名稱：這個元件的程式碼裡不准出現它們的定義
    lessons_used: list = field(default_factory=list)   # 這次除錯時放進提示詞的 lessons 條目
    refs: list = field(default_factory=list)   # 從解法庫找到的類似元件（只放進實作腦的提示詞）
    base: dict | None = None   # 底稿庫找到的相近程式（多寫一份「以底稿改寫」的版本，和一般版本一起比）
    deps: list[str] = field(default_factory=list)    # 這個元件用到的同模組其他元件（含間接）
    context: str = ""                                 # 那些元件目前的程式碼（驗證時一起放進檔案）
    rules: list[str] = field(default_factory=list)   # 規則步驟列出的規則（一條一行）
    uncovered: list[int] = field(default_factory=list)   # 規格階段補問後仍沒有範例的規則編號
    known: frozenset = frozenset()   # 修改模式：既有檔案裡已有的名稱，範例可以使用
    existing: str = ""   # 修改既有檔案時：這個元件目前的原始碼（新增的元件為空字串）
    assemble: Callable[[str], str] | None = None   # 修改模式：把候選碼換進整份原檔後才驗證


# ───────────────────────── 解析 ─────────────────────────
def _strip_fence(text: str) -> str:
  return text.replace("\r\n", "\n")


def _unit_name(signature: str) -> str | None:
  m = re.match(r"\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)", signature)
  if not m:   # 範例步驟的 DEF 行只寫名稱
    m = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*", signature)
  return m.group(1) if m else None


def example_is_valid(snippet: str, expected: str) -> bool:
  """範例必須：snippet 是合法 Python 且最後一句是運算式；期望是常值或 raises X"""
  try:
    tree = ast.parse(snippet.strip())
  except SyntaxError:
    return False
  if not tree.body or not isinstance(tree.body[-1], ast.Expr):
    return False
  expected = expected.strip()
  if re.fullmatch(r"raises\s+[A-Za-z_]\w*", expected):
    return True
  try:
    ast.literal_eval(expected)
    return True
  except (ValueError, SyntaxError):
    return False


def parse_example_line(rest: str) -> Example | None:
  if "=>" not in rest:
    return None
  snippet, expected = rest.rsplit("=>", 1)
  snippet, expected = snippet.strip(), expected.strip()
  if not example_is_valid(snippet, expected):
    return None
  return Example(snippet, expected)


def parse_spec(text: str) -> tuple[str | None, list[Unit]]:
  """把規格腦的行式輸出轉成 Unit；格式錯的行直接略過。
  支援 RULE（規則步驟）與 EX3（標示對應第 3 條規則；EX0 是邊界範例）"""
  module = None
  units: list[Unit] = []
  cur: Unit | None = None
  cls: Unit | None = None   # 最近一個類別：後面接著的方法 DEF 都算它的
  prefix = ""
  for raw in _strip_fence(text).split("\n"):
    line = raw.strip().lstrip("-*• ").strip()
    m = re.match(r"(?i)^(MODULE|DEF|DOC|RULE|EXAMPLE|EX\d*)\s*[:：]\s*(.*)$", line)
    if not m:
      continue
    key, rest = m.group(1).upper(), m.group(2).strip().strip("`")
    if key == "MODULE":
      module = re.sub(r"\.py$", "", rest.strip()) or None
    elif key == "DEF":
      is_method = bool(re.search(r"\(\s*self\b", rest))
      if is_method and cls is not None:
        # 模型常把類別的方法也寫成 DEF（掛在類別底下）：規則併回類別，並標上方法名稱
        mm = re.match(r"\s*(?:async\s+)?(?:def\s+)?([A-Za-z_]\w*)", rest)
        method = mm.group(1) if mm else rest
        cur = cls
        prefix = f"{method}: "
        continue
      prefix = ""
      if re.match(r"\s*class\s", rest):   # 建構子參數的型別標註會誘導實作去做型別檢查：拿掉
        rest = re.sub(r"(\w+)\s*:\s*[\w\[\]., |]+?(?=\s*[,)=])", r"\1", rest)
        rest = rest.rstrip(":").rstrip()
      name = _unit_name(rest)
      if name:
        cur = Unit(name=name, signature=rest)
        units.append(cur)
        cls = cur if rest.lstrip().startswith("class") else None
      else:
        cur = None
    elif key == "DOC" and cur:
      cur.doc = rest
    elif key == "RULE" and cur and rest:
      m2 = re.match(r"^(.*?)\s*[|｜]\s*出處\s*[:：]\s*(.*)$", rest)
      cur.rules.append(prefix + (m2.group(1) if m2 else rest).strip())
    elif key.startswith("EX") and cur:
      ex = parse_example_line(rest)
      if ex:
        digits = key[2:] if key != "EXAMPLE" else ""
        ex.rule = int(digits) if digits.isdigit() else -1
        cur.examples.append(ex)
  for u in units:
    if u.rules:
      u.doc = "；".join(u.rules)
    elif u.doc:
      u.rules = [u.doc]
  return module, units


TEST_UNIT_PREFIXES = ("test",)   # 測試檔由程式產生，模型不該把「測試」當成要實作的元件


def drop_test_units(units: list[Unit]) -> list[Unit]:
  return [u for u in units if not u.name.lower().startswith(TEST_UNIT_PREFIXES)]


def undefined_names(snippet: str, allowed: set[str]) -> list[str]:
  """範例裡讀取、卻沒有在範例中賦值、也不是內建或允許名稱的變數（例如沒先建立就直接用 s.push）"""
  import builtins
  try:
    tree = ast.parse(snippet)
  except SyntaxError:
    return []
  defined = set(allowed) | set(dir(builtins))
  for n in ast.walk(tree):
    if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
      defined.add(n.id)
    elif isinstance(n, ast.arg):
      defined.add(n.arg)
    elif isinstance(n, ast.ExceptHandler) and n.name:
      defined.add(n.name)
    elif isinstance(n, (ast.Import, ast.ImportFrom)):
      defined.update((a.asname or a.name).split(".")[0] for a in n.names)
  missing: list[str] = []
  for n in ast.walk(tree):
    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in defined:
      if n.id not in missing:
        missing.append(n.id)
  return missing


def drop_bad_examples(units: list[Unit], log=print, extra_allowed=()) -> list[tuple[Example, list[str]]]:
  """丟掉引用了未定義變數的範例；允許使用所有元件的名稱（修改模式再加上既有檔案的名稱）。回傳被丟掉的（範例, 未定義的名稱）"""
  allowed = {u.name for u in units} | set(extra_allowed)
  dropped: list[tuple[Example, list[str]]] = []
  for u in units:
    good = []
    for e in u.examples:
      miss = undefined_names(e.snippet, allowed)
      if miss:
        log(f"   ⚠ 範例引用了未定義的 {', '.join(miss)}，已略過：{e.snippet}")
        dropped.append((e, miss))
      else:
        good.append(e)
    u.examples = good
  return dropped


def drop_method_units(units: list[Unit]) -> list[Unit]:
  """方法被誤拆成獨立 DEF 時丟掉：有 self 參數，或在其他元件的範例裡被當 .name( 呼叫"""
  used_as_method = set()
  for u in units:
    for e in u.examples:
      used_as_method.update(re.findall(r"\.(\w+)\s*\(", e.snippet))
  kept = []
  for u in units:
    is_def = u.signature.lstrip().startswith(("def", "async def"))
    has_self = re.search(r"\(\s*self\b", u.signature) is not None
    if is_def and (has_self or u.name in used_as_method):
      continue
    kept.append(u)
  return kept


def too_heavy(snippet: str, limit: int = 2000) -> bool:
  """輸入過大的範例（如 'a ' * 1000000、range(10**7)）會讓子行程空轉到逾時、吃光 CPU：不收"""
  if len(snippet) > 600:
    return True
  try:
    tree = ast.parse(snippet)
  except SyntaxError:
    return False
  size_calls = {"range", "bytes", "bytearray"}                      # range(10**7) 這類
  size_methods = {"ljust", "rjust", "center", "zfill", "expandtabs"}  # 'a'.ljust(10**6) 這類
  for n in ast.walk(tree):
    if isinstance(n, ast.Call):
      fn = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
      if fn in size_calls or fn in size_methods:
        for a in n.args:
          if isinstance(a, ast.Constant) and isinstance(a.value, int) and not isinstance(a.value, bool) \
              and abs(a.value) > limit * 50:
            return True
    if (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow)
        and isinstance(n.left, ast.Constant) and isinstance(n.right, ast.Constant)
        and isinstance(n.left.value, int) and isinstance(n.right.value, int)
        and n.right.value > 0 and n.right.value * math.log10(max(abs(n.left.value), 2)) > 5):
      return True   # 10**9 這類
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mult, ast.Pow, ast.LShift)):
      if (isinstance(n.op, ast.Mult) and all(isinstance(x, ast.Constant) and isinstance(x.value, (int, float))
                                             for x in (n.left, n.right))):
        continue   # 兩個數字相乘只是算術，不會產生大物件
      for side in (n.left, n.right):
        if isinstance(side, ast.Constant) and isinstance(side.value, int) and abs(side.value) > limit:
          return True
  return False


class _Rename(ast.NodeTransformer):
  def __init__(self, mapping: dict[str, str]):
    self.mapping = mapping

  def visit_Name(self, node: ast.Name):
    if node.id in self.mapping:
      node.id = self.mapping[node.id]
    return node


def example_key(ex: Example) -> str:
  """範例的結構指紋：賦值的變數名稱統一改名（s、stack、my_stack 視為同一個），其餘（常數、呼叫順序）照舊"""
  try:
    tree = ast.parse(ex.snippet.strip())
  except SyntaxError:
    return ex.snippet.strip() + "=>" + ex.expected.strip()
  mapping: dict[str, str] = {}
  for n in ast.walk(tree):
    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id not in mapping:
      mapping[n.id] = f"_v{len(mapping)}"
  tree = _Rename(mapping).visit(tree)
  return ast.unparse(tree) + " => " + ex.expected.strip()


def dedupe_examples(examples: list[Example]) -> list[Example]:
  """結構完全相同的範例只留第一個（測的是同一件事，多留只是讓測試檔變長）"""
  seen: set[str] = set()
  out: list[Example] = []
  for e in examples:
    k = example_key(e)
    if k not in seen:
      seen.add(k)
      out.append(e)
  if len(out) < len(examples):
    hit("去重:結構相同", len(examples) - len(out))
  return out


def _is_test_or_demo(node: ast.stmt) -> bool:
  """模型常在程式碼區塊裡夾帶：unittest 測試類別、if __name__ 區塊、直接執行的 print/呼叫"""
  if isinstance(node, ast.If):
    t = node.test
    return (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name)
            and t.left.id == "__name__")
  if isinstance(node, ast.ClassDef):
    for b in node.bases:
      base = b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "")
      if base == "TestCase":
        return True
    return node.name.startswith("Test")
  if isinstance(node, ast.Expr):   # 頂層直接執行的敘述（docstring 除外）
    return not (isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
  return False


def strip_test_code(code: str) -> str:
  """去掉區塊裡的測試與示範程式碼，只留匯入與定義；模組檔和測試檔都由程式另外產生"""
  try:
    tree = ast.parse(code)
  except SyntaxError:
    return code
  lines = code.splitlines()
  drop: set[int] = set()
  for n in tree.body:
    if _is_test_or_demo(n):
      drop.update(range(n.lineno, n.end_lineno + 1))
  kept_nodes = [n for n in tree.body if not _is_test_or_demo(n)]
  rest = ast.Module(body=[n for n in kept_nodes if not isinstance(n, (ast.Import, ast.ImportFrom))],
                    type_ignores=[])
  used = {x.id for x in ast.walk(rest) if isinstance(x, ast.Name)}
  for n in kept_nodes:
    if isinstance(n, ast.Import) and len(n.names) == 1:
      nm = (n.names[0].asname or n.names[0].name).split(".")[0]
      if nm == "unittest" and nm not in used:   # 只為了測試而匯入
        drop.update(range(n.lineno, n.end_lineno + 1))
  if not drop:
    return code
  out = [l for i, l in enumerate(lines, 1) if i not in drop]
  return "\n".join(out).strip("\n") + "\n"


def why_no_code(text: str, name: str) -> str:
  """extract_code 找不到時，說明是哪一種情況（寫進 log，方便判斷是模型沒照格式、還是程式碼有問題）"""
  if not text.strip():
    return "模型沒有回應（空字串）"
  blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
  if not blocks:
    return "回應裡沒有程式碼區塊：" + repr(text.strip()[:70])
  for b in blocks:
    try:
      ast.parse(b.strip("\n"))
    except SyntaxError as e:
      return f"程式碼區塊有語法錯誤（第 {e.lineno} 行：{e.msg}）"
  found = []
  for b in blocks:
    try:
      found += [n.name for n in ast.parse(b.strip("\n")).body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    except SyntaxError:
      pass
  return f"區塊裡沒有名為 {name} 的定義（只有：{', '.join(found) or '沒有任何定義'}）"


def _code_for(unit: "Unit", text: str) -> str | None:
  """取出這個元件的程式碼，並去掉夾帶的其他元件定義（否則驗證時會蓋掉已驗證的版本，組檔時也一樣）"""
  code = extract_code(text, unit.name)
  if code and unit.others:
    cleaned = strip_other_defs(code, unit.name, set(unit.others))
    if cleaned != code:
      hit("實作:夾帶定義去除")
    code = cleaned
  return code


def extract_code(text: str, name: str) -> str | None:
  """取出含有 name 定義的程式碼區塊；沒有 fence 就把整段當程式碼試試。夾帶的測試/示範會被去掉"""
  blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
  candidates = blocks or [text]
  for b in candidates:
    b = b.strip("\n")
    try:
      tree = ast.parse(b)
    except SyntaxError:
      continue
    for node in tree.body:
      if (
          isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
          and node.name == name
      ):
        return strip_test_code(b + "\n")
  return None


# ───────────────────────── 子行程驗證 ─────────────────────────
_EVAL_SCRIPT = r'''
import ast, json, math, os, sys
data = json.load(sys.stdin)
res = []
base = os.getcwd()
for i, ex in enumerate(data["examples"]):
    ns = {"__name__": "candidate"}
    try:
        d = os.path.join(base, str(i))   # 每個範例在自己的空資料夾裡跑，寫出的檔案不會留給下一個範例
        os.makedirs(d, exist_ok=True)
        os.chdir(d)
        exec(compile(data["code"], "<candidate>", "exec"), ns)
        tree = ast.parse(ex["snippet"])
        *head, last = tree.body
        if head:
            exec(compile(ast.Module(head, []), "<ex>", "exec"), ns)
        expected = ex["expected"].strip()
        if expected.startswith("raises"):
            want = expected.split()[1]
            try:
                eval(compile(ast.Expression(last.value), "<ex>", "eval"), ns)
                res.append({"ok": False, "actual": "no exception"})
            except BaseException as e:
                names = [c.__name__ for c in type(e).__mro__]
                res.append({"ok": want in names, "actual": "raised " + type(e).__name__ + ": " + str(e)[:120]})
        else:
            actual = eval(compile(ast.Expression(last.value), "<ex>", "eval"), ns)
            exp = ast.literal_eval(expected)
            ok = actual == exp
            if not ok and isinstance(actual, float) and isinstance(exp, (int, float)):
                ok = math.isclose(actual, exp, rel_tol=1e-9, abs_tol=1e-9)
            if isinstance(actual, bool) != isinstance(exp, bool):
                ok = False
            res.append({"ok": bool(ok), "actual": repr(actual)[:200]})
    except BaseException as e:
        evidence = ""
        try:
            for node in ast.walk(last.value):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    v = eval(compile(ast.Expression(node.func), "<ex>", "eval"), ns)
                    if not callable(v):
                        evidence += " | %s 不是可呼叫的方法，實際是 %s（值 %s）" % (
                            ast.unparse(node.func), type(v).__name__, repr(v)[:40])
                        obj = eval(compile(ast.Expression(node.func.value), "<ex>", "eval"), ns)
                        name = node.func.attr
                        if name in getattr(obj, "__dict__", {}) and callable(getattr(type(obj), name, None)):
                            evidence += "；原因：實例屬性 %s 遮住了類別裡同名的方法 %s" % (name, name)
        except BaseException:
            pass
        res.append({"ok": False, "actual": "error " + type(e).__name__ + ": " + str(e)[:100] + evidence})
print(json.dumps(res))
'''


def evaluate(code: str, examples: list[Example]) -> list[dict]:
  """回傳每個範例的 {"ok", "actual"}；逾時或崩潰時全部算失敗"""
  if not examples:
    return []
  payload = json.dumps(
      {"code": code, "examples": [
          {"snippet": e.snippet, "expected": e.expected} for e in examples]}
  )
  fail = [{"ok": False, "actual": "error"} for _ in examples]
  with tempfile.TemporaryDirectory() as td:
    try:
      p = subprocess.run(
          [sys.executable, "-I", "-c", _EVAL_SCRIPT],
          input=payload, capture_output=True, text=True,
          timeout=EVAL_TIMEOUT, cwd=td,
      )
    except subprocess.TimeoutExpired:
      return [{"ok": False, "actual": "timeout"} for _ in examples]
  try:
    out = json.loads(p.stdout.strip().splitlines()[-1])
    if len(out) == len(examples):
      return out
  except (ValueError, IndexError):
    pass
  return fail


# ───────────────────────── 由程式推得的提示 ─────────────────────────
IMPL_ERRORS = ("AttributeError", "TypeError", "NameError", "ImportError",
               "SyntaxError", "IndentationError", "UnboundLocalError")


def called_methods(unit: Unit) -> list[str]:
  """範例裡「對該類別實例」呼叫的方法名稱（x = Cls(); x.m() 或 Cls().m()），依出現順序去重"""
  if not unit.signature.lstrip().startswith("class"):
    return []
  names: list[str] = []
  for e in unit.examples:
    try:
      tree = ast.parse(e.snippet)
    except SyntaxError:
      continue
    inst: set[str] = set()
    for st in tree.body:
      if (isinstance(st, ast.Assign) and isinstance(st.value, ast.Call)
          and isinstance(st.value.func, ast.Name) and st.value.func.id == unit.name):
        inst.update(t.id for t in st.targets if isinstance(t, ast.Name))
    for node in ast.walk(tree):
      if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        continue
      recv = node.func.value
      is_inst = (isinstance(recv, ast.Name) and recv.id in inst) or (
          isinstance(recv, ast.Call) and isinstance(recv.func, ast.Name)
          and recv.func.id == unit.name)
      if is_inst and node.func.attr not in names:
        names.append(node.func.attr)
  return names


def defined_methods(code: str, class_name: str) -> set[str]:
  try:
    tree = ast.parse(code)
  except SyntaxError:
    return set()
  for node in tree.body:
    if isinstance(node, ast.ClassDef) and node.name == class_name:
      return {n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
  return set()


def lesson_hint(lesson_store, unit: Unit, code: str, fails: list[tuple[Example, str]]) -> str:
  """從 lessons 找同類「真的例外」的已驗證解法；答案不對（沒有例外）時不查。用到的經驗會記在 unit 上，修好時算它一次功勞"""
  if lesson_store is None or not fails:
    return ""
  text = "\n".join(a for _, a in fails)
  err_type = real_error_type(text)
  if not err_type:
    return ""
  ctx = f"{unit.name}\n{unit.doc}\n{text}\n{code}"
  found = lesson_store.find_for_error(err_type, context_text=ctx, limit=1)
  if not found:
    return ""
  it = found[0]
  if not any(it is x for x in unit.lessons_used):
    unit.lessons_used.append(it)
    lesson_store.mark_used(it)
    if it.get("retired"):
      _LESSON_LOG.append(f"   🗑 這條經驗用了 {it.get('uses')} 次都沒幫上忙，已淘汰：{it.get('pitfall', '')[:60]}")
  return f"- ({it.get('error_type')}) 坑：{it.get('pitfall')} → 解法：{it.get('solution')}"


_LESSON_LOG: list[str] = []   # lesson_hint 沒有 log 參數，先暫存，由呼叫端印出


def credit_lessons(unit: Unit, lesson_store, log=print) -> None:
  """用了經驗之後真的修好了：記一次功勞（沒功勞的用久了會被淘汰）"""
  if lesson_store is None:
    return
  for it in unit.lessons_used:
    lesson_store.mark_win(it)
  if unit.lessons_used:
    log(f"   🔁 Lessons 經驗再度奏效（{len(unit.lessons_used)} 條，記一次功勞）")
  unit.lessons_used = []


def _user_lessons_block(*texts: str) -> str:
  """你寫在 my_lessons.txt 的經驗中，和這次有關的"""
  hits = user_lessons_for("\n".join(t for t in texts if t))
  if not hits:
    return ""
  return "使用者提供的經驗（一定要遵守，優先於你自己的習慣）：\n" + "\n".join(f"- {h}" for h in hits) + "\n"


# ───────────────────────── 提示詞 ─────────────────────────
def spec_prompt(task: str, existing_src: str | None = None) -> str:
  if existing_src is not None:
    return f"""你是規格設計師。下面是一個既有的 python 檔案，和一個修改要求。
只列出「需要新增或修改」的函式或類別（沒被要求動的不要列），並為每個給 4~8 個範例：
範例要包含新的行為，也要包含「不能被改壞的既有行為」。
只輸出以下格式的行，不要解釋：

DEF: def 函式名(參數: 型別) -> 型別
DOC: 修改後的完整行為（含既有、要保留的行為，以及題目要求的每一條新規則）
EX: 函式名(輸入) => 期望值
EX: 要驗證例外時寫 函式名(輸入) => raises ValueError
（類別用 DEF: class 名稱，範例可寫多句：EX: s = Stack(); s.push(1); s.pop() => 1）

規則：
- 期望值必須是 Python 常值（數字、字串、清單、字典、True/False/None）。
- 範例要你能親自算對的簡單情況；可以使用檔案裡已有的函式與類別。
- 類別的方法不要另外開 DEF！整個類別只寫一個 DEF: class 類別名。

既有檔案：
```python
{existing_src.rstrip()}
```

修改要求：
{task}
"""
  return f"""你是規格設計師。把下面題目拆成要實作的函式或類別，並為每個給 3~5 個範例。
只輸出以下格式的行，不要解釋：

MODULE: 模組名稱（小寫底線）
DEF: def 函式名(參數: 型別) -> 型別
DOC: 說明行為，題目中對這個元件的每一條規則都要寫進來；別人的規則不要套用（例如「忽略大小寫」只寫給題目指定的那個函式）
EX: 函式名(輸入) => 期望值
EX: 要驗證例外時寫 函式名(輸入) => raises ValueError
（類別用 DEF: class 名稱，範例可寫多句：EX: s = Stack(); s.push(1); s.pop() => 1）

規則：
- 期望值必須是 Python 常值（數字、字串、清單、字典、True/False/None）。
- 範例要你能親自算對的簡單情況，不要出複雜輸入。
- DEF 之間可以互相使用（例如 Inventory 用到 Item），範例可以直接呼叫其他 DEF；但不要循環依賴。
- 類別的方法不要另外開 DEF！只寫一個 DEF: class 類別名，DOC 列出所有方法與例外規則，
  並用範例涵蓋每個方法與每個例外（例如 EX: a = BankAccount(); a.deposit(5); a.balance() => 5，
  EX: BankAccount().deposit(0) => raises ValueError）。類別請給 5~8 個範例。

題目：
{task}
"""


def rules_prompt(task: str, existing_src: str | None = None) -> str:
  scope = ""
  if existing_src is not None:
    scope = ("下面是一個既有的 python 檔案。只列出「需要新增或修改」的函式或類別，沒被要求動的不要列；"
             "RULE 要寫修改後的完整行為（含要保留的既有行為）。\n"
             f"既有檔案：\n```python\n{existing_src.rstrip()}\n```\n\n")
  return f"""你是規格設計師。把題目拆成要實作的函式或類別，並列出每個元件的規則。
只輸出以下格式的行，不要解釋、不要範例：

MODULE: 模組名稱（小寫底線）
DEF: def 函式名(參數)          或  DEF: class 類別名(建構子參數)
RULE: 一條規則（方法名稱、參數、回傳什麼；什麼情況丟什麼例外）
RULE: 下一條規則

要求：
- 每條 RULE 只講一件事，只寫屬於這個元件的規則。
- 題目沒說清楚的地方（大小寫、空輸入、兩個物件何時算相等等）選最常見的做法寫成 RULE。
- 類別的每個方法各寫一條 RULE。
- 如果某個類別的物件會被其他元件比較、查找或移除（例如 remove(物件)），要寫一條 RULE 說明兩個物件何時算相等。

{scope}{_user_lessons_block(task)}題目：
{task}
"""


_EXC_NAME = re.compile(r"\b([A-Z]\w*(?:Error|Exception))\b")


def _raise_note(rule: str) -> str:
  """規則寫了要丟某個例外：把提醒直接標在那條規則旁邊（模型寫那條範例時才看得到）"""
  names = list(dict.fromkeys(_EXC_NAME.findall(rule)))
  if not names:
    return ""
  hows = "、".join(f"with raises({n}):" for n in names)
  return f"（這條規則裡要丟例外的那種情況，範例必須用 {hows} 包住，不可以寫成期望回傳某個值）"


def examples_prompt(task: str, unit: Unit, others: list[Unit] | None = None,
                    existing_src: str | None = None, only: list[int] | None = None,
                    rejected: list[tuple[Example, list[str]]] | None = None) -> str:
  """範例步驟：讓模型用它熟悉的 assert 寫測試，程式再轉成範例（比「一行運算式 => 值」好寫得多）"""
  idx = only or list(range(1, len(unit.rules) + 1))
  rules = "\n".join(f"  {i}. {unit.rules[i - 1]}{_raise_note(unit.rules[i - 1])}" for i in idx if i - 1 < len(unit.rules))
  others_txt = ""
  if others:
    others_txt = ("\n同一個模組裡的其他元件（可以直接使用，用法以這裡為準）：\n" + _interface_of(others) + "\n")
  existing = (f"\n既有檔案（可以使用裡面已有的函式與類別）：\n```python\n{existing_src.rstrip()}\n```\n"
              if existing_src is not None else "")
  feedback = ""
  if rejected:
    shown = "\n".join(f"  {e.snippet.splitlines()[-1]}（用到了沒有建立的 {', '.join(m)}）" for e, m in rejected[:4])
    feedback = "\n上一次寫的測試裡有變數沒有先建立：\n" + shown + "\n每一段都要自己先建立要用的物件。\n"
  extra = "，另外再寫 2 段邊界情況（標成 # 規則 0）" if not only else ""
  return f"""為下面這個元件寫測試程式碼：每條規則至少寫一段{extra}。
每一段前面寫一行註解「# 規則 編號」，接著寫建立物件、操作的程式碼，最後用 assert 寫出期望的結果；
期望丟出例外時，用 with raises(例外名稱): 包住會丟例外的那一行。
只輸出一個 python 程式碼區塊。不要 import、不要 unittest 類別、不要 print、不要解釋。期望值要寫成具體的常值。

格式示範（和題目無關）：
```python
# 規則 1
b = Box()
b.put(3)
assert b.count() == 1

# 規則 2
with raises(KeyError):
    Box().take("x")
```
{feedback}{others_txt}{existing}{_user_lessons_block(task, unit.name, unit.doc)}
題目：{task}

{unit.signature}
規則：
{rules}
"""


_RAISES_CALLS = {"raises", "assertRaises"}


def _is_raises(item: ast.withitem) -> str | None:
  c = item.context_expr
  if isinstance(c, ast.Call) and c.args:
    fn = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
    if fn in _RAISES_CALLS and isinstance(c.args[0], (ast.Name, ast.Attribute)):
      return ast.unparse(c.args[0]).split(".")[-1]
  return None


def _literal(node: ast.expr) -> str | None:
  try:
    ast.literal_eval(node)
    return ast.unparse(node)
  except Exception:
    return None


def _has_method_call(node: ast.AST) -> bool:
  return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) for n in ast.walk(node))


def _raises_target(inner: list[ast.stmt]) -> ast.expr | None:
  """with raises 區塊裡的敘述 → 一個運算式：照順序執行、任何一行丟例外都算（多行時用 tuple，指派用 :=）"""
  parts = []
  for s in inner:
    if isinstance(s, ast.Expr):
      parts.append(s.value)
    elif isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
      parts.append(ast.NamedExpr(target=ast.Name(s.targets[0].id, ast.Store()), value=s.value))
    else:
      return None
  if not parts:
    return None
  if len(parts) == 1:
    p = parts[0]
    return p.value if isinstance(p, ast.NamedExpr) else p
  return ast.Tuple(elts=parts, ctx=ast.Load())


def _walk_test(body: list[ast.stmt], rule: int) -> tuple[list[Example], list[str]]:
  """一段測試程式碼 → (範例, 跑完這段之後的準備步驟)。
  每個 assert 都變成「前面的準備步驟 + 被檢查的運算式 => 期望值」；
  被檢查的運算式如果呼叫了方法（例如 assert s.pop() == 3），它也真的執行過、可能改變了狀態，所以也算進後面的準備步驟"""
  out: list[Example] = []
  setup: list[str] = []

  def add(expr: ast.expr, expected: str | None):
    if expected is not None:
      out.append(Example("\n".join(setup + [ast.unparse(expr)]), expected, rule=rule))
    if _has_method_call(expr):
      setup.append(ast.unparse(expr))

  for st in body:
    if isinstance(st, (ast.Import, ast.ImportFrom, ast.Pass)):
      continue
    if isinstance(st, ast.Assert):
      t = st.test
      if isinstance(t, ast.Compare) and len(t.ops) == 1:
        op, right = t.ops[0], t.comparators[0]
        if isinstance(op, ast.Eq):
          add(t.left, _literal(right))
        elif isinstance(op, ast.Is) and isinstance(right, ast.Constant):
          add(t.left, repr(right.value))
        elif isinstance(op, ast.NotEq) or isinstance(op, ast.IsNot):
          add(t.left, None)   # 「不等於」無法寫成單一期望值，略過（但呼叫過的方法照樣算進準備步驟）
        else:
          add(t, "True")
      elif isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
        add(t.operand, "False")
      else:
        add(t, "True")
      continue
    if isinstance(st, ast.With) and len(st.items) == 1 and _is_raises(st.items[0]):
      err = _is_raises(st.items[0])
      inner = [s for s in st.body if not isinstance(s, ast.Pass)]
      target = _raises_target(inner)
      if target is not None:
        out.append(Example("\n".join(setup + [ast.unparse(target)]), f"raises {err}", rule=rule))
      elif inner and isinstance(inner[-1], (ast.Expr, ast.Assign)):
        pre = setup + [ast.unparse(s) for s in inner[:-1]]
        out.append(Example("\n".join(pre + [ast.unparse(inner[-1].value)]), f"raises {err}", rule=rule))
      continue   # 丟了例外的操作不算進後面的準備步驟
    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call) and isinstance(st.value.func, ast.Attribute):
      fn, args = st.value.func.attr, st.value.args
      if fn in {"assertEqual", "assertAlmostEqual"} and len(args) >= 2:
        add(args[0], _literal(args[1]))
        continue
      if fn in {"assertTrue", "assertFalse", "assertIsNone"} and args:
        add(args[0], {"assertTrue": "True", "assertFalse": "False", "assertIsNone": "None"}[fn])
        continue
      if fn == "assertRaises" and len(args) >= 2:
        call = ast.Call(func=args[1], args=args[2:], keywords=[])
        out.append(Example("\n".join(setup + [ast.unparse(call)]), f"raises {ast.unparse(args[0]).split('.')[-1]}", rule=rule))
        continue
    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call) and getattr(st.value.func, "id", "") == "print":
      continue
    if isinstance(st, (ast.FunctionDef, ast.ClassDef)):   # 模型還是寫了 unittest 類別或 test_ 函式：逐一拆開
      for sub in ([st] if isinstance(st, ast.FunctionDef) else st.body):
        if isinstance(sub, ast.FunctionDef) and sub.name.startswith("test"):
          out.extend(_walk_test(sub.body, rule)[0])
      continue
    setup.append(ast.unparse(st))
  return out, setup


def _stmts_to_examples(body: list[ast.stmt], rule: int) -> list[Example]:
  return _walk_test(body, rule)[0]


def parse_assert_examples(text: str) -> list[Example]:
  """把模型寫的 assert 測試轉成範例；用「# 規則 N」註解分段標出對應的規則（沒標的算 -1）"""
  blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S) or [text]
  out: list[Example] = []
  for b in blocks:
    history: list[str] = []   # 這個區塊到目前為止的準備步驟（給沿用前面物件的段落用）
    segments: list[tuple[int, list[str]]] = [(-1, [])]
    for line in b.splitlines():
      m = re.match(r"\s*#\s*(?:規則|rule|EX)\s*(\d+)", line, re.I)
      if m:
        segments.append((int(m.group(1)), []))
      else:
        segments[-1][1].append(line)
    for rule, lines in segments:
      # 空行分開的是不同的測試（各自重新建立物件）；還沒寫到 assert 的段落先併進下一段，免得準備步驟被切掉
      chunks, cur = [], []
      for line in lines + [""]:
        if line.strip():
          cur.append(line)
        elif cur:
          chunks.append(cur)
          cur = []
      pending: list[str] = []
      for ch in chunks:
        pending += ch
        body = "\n".join(pending)
        if not re.search(r"\bassert|raises|assert[A-Z]\w*\(", body):
          continue
        try:
          tree = ast.parse(textwrap.dedent(body))
        except SyntaxError:
          if ch[0][:1] in " \t":   # 縮排開頭：多半是上一段 with/for 的延續，留著等下一段
            continue
          pending = []
          continue
        got = _stmts_to_examples(tree.body, rule)
        out.extend(_carry_setup(e, history) for e in got)
        history.extend(_setup_lines(tree.body))
        pending = []
  return out


def _setup_lines(body: list[ast.stmt]) -> list[str]:
  """一段測試跑完之後的狀態要靠哪些敘述重現（含 assert 裡呼叫過的方法）"""
  return _walk_test(body, -1)[1]


def _carry_setup(ex: Example, history: list[str]) -> Example:
  """這段用到的變數只在前面的段落建立過：模型是把整塊當成一支連續的腳本在寫，把前面的準備步驟接上去"""
  if not history:
    return ex
  try:
    tree = ast.parse(ex.snippet)
    hist = ast.parse("\n".join(history))
  except SyntaxError:
    return ex
  stored = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
  loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
  from_history = {n.id for n in ast.walk(hist) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
  if not ((loaded - stored) & from_history):
    return ex
  return Example("\n".join(history + [ex.snippet]), ex.expected, ex.source, ex.rule)


def _interface_of(units: list[Unit]) -> str:
  return "\n".join(f"  {u.signature}：{u.doc}" for u in units)


def _ask_examples(unit: Unit, prompt: str, llm, temperature: float, log=print) -> int:
  """問一次範例：模型用 assert 寫測試，程式轉成範例"""
  text = llm(prompt, temperature=temperature)
  got = parse_assert_examples(text)
  if not got:
    record_failure(f"{unit.name}：範例步驟的輸出讀不出任何 assert 測試", text)
  unit.examples.extend(got)
  return len(got)


MAX_RULES = 15   # 一個元件的規則上限；正常的元件都在 12 條以下


def dedupe_rules(unit: Unit) -> None:
  """內容相同（忽略空白、大小寫）的規則只留一條；範例的規則編號跟著重新對應"""
  seen: dict[str, int] = {}
  keep: list[str] = []
  remap: dict[int, int] = {}
  for i, r in enumerate(unit.rules, 1):
    k = re.sub(r"\s+", "", r).lower()
    if k not in seen:
      keep.append(r)
      seen[k] = len(keep)
    remap[i] = seen[k]
  if len(keep) < len(unit.rules):
    unit.rules = keep
    for e in unit.examples:
      if e.rule > 0:
        e.rule = remap.get(e.rule, -1)


def task_names(task: str) -> list[str]:
  """題目裡寫成「名稱(...)」的名稱（Python 內建、關鍵字、雙底線方法除外）：這些是題目點名要有的函式、類別或方法"""
  import builtins, keyword
  out: list[str] = []
  for m in re.finditer(r"(?<![\w.'\"])([A-Za-z_]\w*)\s*\(", task):
    n = m.group(1)
    if n in dir(builtins) or keyword.iskeyword(n) or n.startswith("__") or n in out:
      continue
    out.append(n)
  return out


def missing_task_names(task: str, units: list[Unit], existing_src: str | None = None) -> list[str]:
  """題目點名、規格裡卻沒有的名稱。大寫開頭的必須是元件本身。
  小寫的：題目有提到類別（規格裡的、或修改模式原檔裡的）時，必須寫在那個類別的規則裡（是它的方法），
  寫成獨立函式不算；題目沒提到任何類別時，必須是獨立的元件（不能被包進自己發明的類別）"""
  def said(n: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", task))
  have = {u.name for u in units}
  old_classes: set[str] = set()
  if existing_src:
    try:
      old_classes = {n.name for n in ast.parse(existing_src).body if isinstance(n, ast.ClassDef)}
    except SyntaxError:
      pass
  classes = [u for u in units if u.signature.lstrip().startswith("class") and said(u.name)]
  task_has_class = bool(classes) or any(said(c) for c in old_classes)
  missing = []
  for n in task_names(task):
    word = r"(?<!\w)" + re.escape(n) + r"(?!\w)"
    if n[0].isupper() or not task_has_class:
      ok = n in have
    else:
      ok = any(re.search(word, " ".join([c.signature, *c.rules])) for c in classes)
    if not ok:
      missing.append(n)
  return missing


def make_spec(task: str, existing_src, llm, log=print, known=()) -> tuple[str | None, list[Unit]]:
  """兩步驟規格：先列規則，再一個元件一個元件請模型用 assert 寫測試、轉成範例，並檢查每條規則都有範例。
  規則步驟若已經連範例一起給了（舊格式），就直接採用，不再問第二次"""
  def ask(prompt, temp):
    text = llm(prompt, temperature=temp)
    mod, us = parse_spec(text)
    us = drop_test_units([u for u in us if u.rules and not re.search(r"\(\s*self\b", u.signature)])
    for u in us:
      dedupe_rules(u)
    return text, mod, us

  rules_text, module, units = ask(rules_prompt(task, existing_src), 0.1)
  long = [u for u in units if len(u.rules) > MAX_RULES]
  if long:   # 7B 偶爾會陷入重複，一條一條越寫越長：重問一次，還是太多就截斷
    log(f"   · 規則太多（{', '.join(f'{u.name} {len(u.rules)} 條' for u in long)}），再問一次")
    retry = rules_prompt(task, existing_src) + (
        f"\n注意：上一次你寫了太多規則。每個元件最多 {MAX_RULES} 條，每個方法一兩條就好，"
        "不要把同一件事換個輸入重複寫，也不要逐一列舉例子。\n")
    text2, mod2, units2 = ask(retry, 0.3)
    if units2:
      rules_text, module, units = text2, mod2 or module, units2
    for u in units:
      if len(u.rules) > MAX_RULES:
        log(f"   ⚠ {u.name}：規則還是有 {len(u.rules)} 條，只保留前 {MAX_RULES} 條")
        u.rules = u.rules[:MAX_RULES]
        for e in u.examples:
          if e.rule > MAX_RULES:
            e.rule = -1
  miss = missing_task_names(task, units, existing_src) if units else []
  if miss:   # 例如題目寫 parse_config(text)，規格卻做成 ConfigParser 類別
    log(f"   · 題目點名的 {', '.join(miss)} 和規格的名稱對不上，再問一次")
    retry = rules_prompt(task, existing_src) + (
        f"\n注意：題目寫明的 {', '.join(miss)} 沒有出現在你的規格裡（或被放進題目沒有要求的類別裡）。"
        "請完全照題目的名稱寫：題目寫成「名稱(參數)」的函式就用 DEF: def 名稱(參數)，不要自己包成類別；"
        "題目說是類別的才用 DEF: class。\n")
    text2, mod2, units2 = ask(retry, 0.3)
    if units2 and len(missing_task_names(task, units2, existing_src)) < len(miss):
      rules_text, module, units = text2, mod2 or module, units2
      for u in units:
        if len(u.rules) > MAX_RULES:
          u.rules = u.rules[:MAX_RULES]
    else:
      log(f"   ⚠ 重問後名稱還是對不上（{', '.join(miss)}），照原本的規格繼續")
  if not units:
    record_failure("規則步驟的輸出讀不出任何元件（DEF + RULE）", rules_text)
    return module, []
  for u in units:
    for i, r in enumerate(u.rules, 1):
      log(f"     {u.name} 規則 {i}：{r[:70]}")
  allowed = set(known) | {u.name for u in units}   # 範例可以用到同模組的其他元件
  need = [u for u in units if not u.examples]
  if not need:
    drop_bad_examples(units, log, allowed)
    return module, units
  for u in need:
    others = [x for x in units if x is not u]
    _ask_examples(u, examples_prompt(task, u, others, existing_src), llm, 0.2, log)
    rejected = drop_bad_examples([u], log, allowed)
    for attempt in range(2):
      covered = {e.rule for e in u.examples}
      missing = [i for i in range(1, len(u.rules) + 1) if i not in covered]
      if not missing and u.examples:
        break
      if u.examples:
        log(f"   · {u.name}：規則 {', '.join(map(str, missing))} 還沒有範例，再問一次")
      else:
        log(f"   · {u.name}：還沒有任何可用的範例，再問一次")
      _ask_examples(u, examples_prompt(task, u, others, existing_src, missing if u.examples else None, rejected),
                    llm, 0.4 + 0.2 * attempt, log)
      rejected = drop_bad_examples([u], log, allowed)
    covered = {e.rule for e in u.examples}
    missing = [i for i in range(1, len(u.rules) + 1) if i not in covered]
    if missing and u.examples:
      log(f"   ⚠ {u.name}：規則 {', '.join(map(str, missing))} 仍沒有範例，交給測試腦優先補")
      u.uncovered = list(missing)
  return module, units


# ───────────────────────── 邊界腦 ─────────────────────────
# 「低於 X」剛好等於 X 算不算？這是中文的固定用法，交給程式判斷，不讓模型猜（模型常把「低於」寫成 <=）
BOUND_STRICT = ["大於", "小於", "低於", "高於", "超過", "少於", "多於", "未滿", "不足"]          # 不含等於
BOUND_INCLUSIVE = ["大於等於", "小於等於", "大於或等於", "小於或等於", "不超過", "不少於", "不低於",
                   "不高於", "不小於", "不大於", "至少", "至多", "最多", "最少", "以上", "以下"]   # 含等於
BOUND_WINDOW = 60   # 數字要出現在比較詞後面、同一句（到 ; 或 。為止）而且這麼多個字以內，才算是這個比較詞的數字


def _bound_words(task: str) -> list[str]:
  words = sorted(BOUND_STRICT + BOUND_INCLUSIVE, key=len, reverse=True)
  return [w for w in words if w in task]


def boundary_prompt(task: str, units: list[Unit]) -> str:
  return f"""找出題目裡「比較詞 + 數字」的條件（例如：低於 -5 要丟例外、金額必須大於 0、至少 3 個）。
每個條件輸出一行，格式：
COND: 比較詞 | 數字 | 錯誤或合法 | 例外名稱 | 呼叫
- 比較詞：照抄題目原文的詞（例如 低於、大於、至少、不超過）。
- 數字：照抄題目原文的數字。
- 錯誤或合法：「低於 X 要丟例外」這種，條件描述的是錯誤情況，寫「錯誤」；「必須大於 X，否則丟例外」這種，條件描述的是合法情況，寫「合法」。
- 例外名稱：題目寫的例外名稱（例如 ValueError），題目沒寫就寫 無。
- 呼叫：用「剛好等於這個數字」的值去呼叫的一行 Python 運算式；類別要先建立，例如 Account('a').deposit(0)。
同一個條件用在幾個函式或方法上，就每個各寫一行。沒有這種條件就只輸出一行：NONE

可以用的元件：
{_interface_of(units)}

題目：
{task}
"""


def _norm_num(x: str) -> str:
  try:
    v = float(x)
  except ValueError:
    return ""
  return repr(int(v)) if v == int(v) else repr(v)


def _call_root(node: ast.AST) -> str | None:
  while True:
    if isinstance(node, ast.Call):
      node = node.func
    elif isinstance(node, ast.Attribute):
      node = node.value
    elif isinstance(node, ast.Name):
      return node.id
    else:
      return None


def parse_boundary(text: str, task: str, units: list[Unit]) -> list[tuple[Unit, Example, str]]:
  """邊界腦的輸出 → (要放的元件, 範例, 說明)。只收：比較詞真的在題目裡、數字就在那個詞後面、
  呼叫裡真的用了這個數字、例外名稱真的在題目裡；任何一項對不上就整條不要"""
  names = {u.name: u for u in units}
  out = []
  for line in text.splitlines():
    m = re.match(r"\s*COND\s*[:：]\s*(.*)$", line.strip().lstrip("-*• "))
    if not m:
      continue
    parts = [p.strip().strip("`") for p in m.group(1).split("|")]
    if len(parts) != 5:
      continue
    word, num, side, exc, call = parts
    if word not in BOUND_STRICT + BOUND_INCLUSIVE or side not in ("錯誤", "合法"):
      continue
    target = _norm_num(num)
    if not target:
      continue
    near = False
    for wm in re.finditer(re.escape(word), task):
      window = re.split(r"[;；。]", task[wm.end(): wm.end() + BOUND_WINDOW])[0]
      if any(_norm_num(n) == target for n in re.findall(r"-?\d+(?:\.\d+)?", window)):
        near = True
    if not near:
      continue
    try:
      tree = ast.parse(call, mode="eval")
    except SyntaxError:
      continue
    nums = [ast.unparse(n) for n in ast.walk(tree.body)
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)]
    nums += [ast.unparse(n) for n in ast.walk(tree.body)
             if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub) and isinstance(n.operand, ast.Constant)]
    if target not in {_norm_num(x) for x in nums}:
      continue
    root = _call_root(tree.body)
    if root not in names or undefined_names(call, set(names)):
      continue
    satisfied = word in BOUND_INCLUSIVE          # 剛好等於邊界時，條件成不成立
    should_raise = satisfied if side == "錯誤" else not satisfied
    call_src = ast.unparse(tree.body)
    if should_raise:
      if not re.fullmatch(r"[A-Z]\w*(Error|Exception)", exc) or exc not in task:
        continue
      ex = Example(call_src, f"raises {exc}", source="boundary")
    else:
      ex = Example(f"({call_src}, True)[1]", "True", source="boundary")
    why = f"「{word} {num}」{'包含' if satisfied else '不包含'}剛好等於 {num}"
    out.append((names[root], ex, why))
  return out


def _same_call(e: Example, call_src: str) -> bool:
  try:
    last = ast.parse(e.snippet).body[-1]
  except (SyntaxError, IndexError):
    return False
  if not isinstance(last, ast.Expr):
    return False
  s = ast.unparse(last.value)
  return s == call_src or s == f"({call_src}, True)[1]"


def add_boundary_examples(task: str, units: list[Unit], llm, log=print) -> None:
  """題目有「比較詞 + 數字」時，問邊界腦剛好等於邊界值的呼叫，由程式依比較詞決定期望，加成受保護的範例；
  和它矛盾的既有範例（同一個呼叫、期望相反）拿掉"""
  if not _bound_words(task) or not re.search(r"\d", task):
    return
  found = parse_boundary(llm(boundary_prompt(task, units), temperature=0.0), task, units)
  for unit, ex, why in found:
    call_src = ex.snippet if not ex.snippet.startswith("(") else ast.unparse(
        ast.parse(ex.snippet, mode="eval").body.value.elts[0])
    if any(example_key(e) == example_key(ex) for e in unit.examples):
      continue
    bad = [e for e in unit.examples if e.source != "boundary" and _same_call(e, call_src)
           and (e.expected.startswith("raises")) != ex.expected.startswith("raises")]
    for e in bad:
      log(f"   ✂ 邊界腦：拿掉和邊界矛盾的範例 {e.snippet.splitlines()[-1]} => {e.expected}")
    unit.examples = [e for e in unit.examples if e not in bad]
    unit.examples.append(ex)
    log(f"   📏 邊界腦：{why} → {unit.name} 加入範例 {ex.snippet} => {ex.expected}")
    fix_boundary_rules(unit, call_src, ex, why, log)


_RAISE_WORDS = re.compile(r"raise|丟|拋|throw|Error\b|Exception\b", re.I)


def fix_boundary_rules(unit: Unit, call_src: str, ex: Example, why: str, log=print) -> None:
  """規則文字裡寫了同一個呼叫、說法卻和邊界相反（例如「f_to_c(-459.67) 會丟 ValueError」）：實作腦會照規則寫錯，改寫成正確的說法"""
  target = re.sub(r"\s+", "", call_src)
  raises = ex.expected.startswith("raises")
  for i, r in enumerate(unit.rules):
    if target not in re.sub(r"\s+", "", r):
      continue
    says_raise = bool(_RAISE_WORDS.search(r))
    if says_raise == raises:
      continue
    new = (f"{call_src} 要丟 {ex.expected.split()[1]}（{why}）" if raises
           else f"{call_src} 不會丟例外，照一般情況回傳結果（{why}）")
    log(f"   ✏ 邊界腦：改寫規則 {i + 1}「{r}」→「{new}」")
    unit.rules[i] = new


# ───────────────────────── 矛盾範例 ─────────────────────────
def _call_key(ex: Example) -> str | None:
  """範例的「呼叫」：前面只有 名稱 = 常數 的指定時，代回最後一行（nums = []; maximum(nums) → maximum([])）；
  邊界範例的 (呼叫, True)[1] 拆回呼叫。前面有其他操作（建物件、改狀態）就整段原樣比對"""
  try:
    body = ast.parse(ex.snippet.strip()).body
  except SyntaxError:
    return None
  if not body or not isinstance(body[-1], ast.Expr):
    return None
  consts: dict[str, ast.AST] = {}
  simple = True
  for st in body[:-1]:
    if (isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)):
      try:
        ast.literal_eval(st.value)
        consts[st.targets[0].id] = st.value
        continue
      except (ValueError, TypeError, SyntaxError, RecursionError):
        pass
    simple = False
    break
  last = body[-1].value
  if (ex.source == "boundary" and isinstance(last, ast.Subscript) and isinstance(last.value, ast.Tuple)
      and len(last.value.elts) == 2):
    last = last.value.elts[0]
  if not simple:
    return "\n".join(ast.unparse(st) for st in body[:-1]) + "\n" + ast.unparse(last)

  class _Inline(ast.NodeTransformer):
    def visit_Name(self, n):
      return consts.get(n.id, n) if isinstance(n.ctx, ast.Load) else n
  return ast.unparse(_Inline().visit(last))


def _raise_name(expected: str) -> str | None:
  m = re.fullmatch(r"\s*raises\s+(\w+)\s*", expected)
  return m.group(1) if m else None


def _same_value(a: str, b: str) -> bool:
  if a.strip() == b.strip():
    return True
  try:
    return ast.literal_eval(a) == ast.literal_eval(b)
  except (ValueError, TypeError, SyntaxError, RecursionError):
    return False


def remove_conflicting_examples(task: str, units: list[Unit], log=print) -> None:
  """同一個元件裡，同一個呼叫被寫成兩種答案時，兩條裡一定有一條是錯的：
  邊界腦的優先；丟例外 vs 回傳值時，規則有提到那個例外就留丟例外的，題目完全沒提到就留回傳值；判斷不了就兩條都拿掉"""
  for unit in units:
    groups: dict[str, list[Example]] = {}
    for e in unit.examples:
      k = _call_key(e)
      if k is not None:
        groups.setdefault(k, []).append(e)
    drop: list[Example] = []
    rules_text = "\n".join(unit.rules)
    for k, exs in groups.items():
      if len(exs) < 2:
        continue
      # 同一組裡兩兩有沒有衝突：都不丟例外 → 值要一樣（邊界範例只要求不丟例外）；丟例外 → 例外名要一樣
      def conflict(a, b):
        ra, rb = _raise_name(a.expected), _raise_name(b.expected)
        if ra or rb:
          return ra != rb
        if "boundary" in (a.source, b.source):
          return False
        return not _same_value(a.expected, b.expected)
      if not any(conflict(a, b) for i, a in enumerate(exs) for b in exs[i + 1:]):
        continue
      bound = [e for e in exs if e.source == "boundary"]
      if bound:   # 邊界腦的優先；和它不衝突的（例如剛好等於邊界時的回傳值）也留著
        keep = [e for e in exs if not any(conflict(e, b) for b in bound)]
      else:
        raises = {_raise_name(e.expected) for e in exs} - {None}
        values = [e for e in exs if not _raise_name(e.expected)]
        in_rules = [x for x in raises if re.search(rf"\b{x}\b", rules_text)]
        if len(raises) == 1 and len(in_rules) == 1:
          keep = [e for e in exs if _raise_name(e.expected) == in_rules[0]]
        elif len(raises) == 1 and values and not re.search(rf"\b{next(iter(raises))}\b", task) \
            and all(_same_value(v.expected, values[0].expected) for v in values):
          keep = values
        else:
          keep = []
      for e in exs:
        if e not in keep:
          drop.append(e)
          log(f"   ✂ 矛盾範例：{unit.name} 的 {k.splitlines()[-1]} 有不同的期望，拿掉 => {e.expected}")
    if drop:
      unit.examples = [e for e in unit.examples if e not in drop]


def impl_prompt(unit: Unit) -> str:
  exs = "\n".join(f"  {e.snippet} => {e.expected}" for e in unit.examples)
  hint = ""
  if unit.signature.lstrip().startswith("class"):
    ms = called_methods(unit)
    hint = "所有方法都寫在這個類別裡。\n"
    if "(" in unit.signature:
      hint += "類別名稱後面括號裡的是建構子 __init__ 的參數（不是父類別）。\n"
    if ms:
      hint += f"範例會把這些名稱當方法呼叫：{', '.join(ms)}。\n"
    params = re.findall(r"(\w+)\s*(?:=[^,)]*)?(?=[,)])", unit.signature.split("(", 1)[1]) if "(" in unit.signature else []
    clash = [m for m in ms if m in params]
    if clash:   # self.name = name 會把同名的方法 name() 蓋掉
      hint += ("注意：" + "、".join(clash) + " 同時是建構子參數又是方法名稱，"
               "屬性要存成別的名字（例如 self._" + clash[0] + "），否則實例屬性會蓋掉同名方法。\n")
  origin = f"題目原文（整個模組的需求：只遵守和這個元件有關的規則，別把其他元件的規則套過來；若和下面的範例衝突，以範例為準）：{unit.task}\n\n" if unit.task else ""
  if unit.existing:
    hint += ("這是修改既有的元件：以下是它目前的程式碼，只改題目要求改的部分，"
             "其他既有行為與方法都要保留，輸出完整的替換版本。\n"
             f"目前的程式碼：\n```python\n{unit.existing.rstrip()}\n```\n")
  tail = ""
  if unit.context:
    tail = ("\n同一個模組裡已經有下面這些元件，可以直接使用，不要重寫它們、不要 import：\n"
            f"```python\n{unit.context.rstrip()}\n```\n")
  if tail:
    tail += f"現在請只輸出 {unit.name} 的程式碼區塊（不要輸出上面已有的元件）。\n"
  hint += _user_lessons_block(unit.task, unit.name, unit.doc)
  hint += refs_block(unit.refs)
  return f"""只寫下面這一個，輸出一個 python 程式碼區塊，不要解釋、不要測試程式碼。
{origin}{hint}
{unit.signature}
說明：{unit.doc}
範例（程式碼必須通過）：
{exs}
{tail}"""


def _fail_lines(fails: list[tuple[Example, str]]) -> str:
  return "\n".join(
      f"  {e.snippet}\n    期望 {e.expected}，實際 {actual}" for e, actual in fails[:3]
  )


def diagnose_prompt(unit: Unit, code: str, fails: list[tuple[Example, str]]) -> str:
  return f"""下面的程式沒有通過範例。請找出原因，並說明怎麼改。不要寫任何程式碼。
照這個格式回答兩行，不要重複失敗訊息：
原因：引用程式中造成問題的那一行，說明它為什麼導致失敗
修改：具體說明那一行要改成什麼（範例是固定的，方法與類別名稱不能改）

說明：{unit.doc}
```python
{code}```
失敗的範例：
{_fail_lines(fails)}
"""


def debug_prompt(
    unit: Unit,
    code: str,
    fails: list[tuple[Example, str]],
    lesson: str = "",
    diagnosis: str = "",
) -> str:
  ref = f"\n【類似錯誤參考解法】\n{lesson}\n" if lesson else ""
  diag = f"\n【錯誤原因分析】\n{diagnosis}\n" if diagnosis else ""
  how = "請依原因分析，重新完整寫一次" if diagnosis else "請修正"
  return f"""下面的程式沒有通過範例，{how}。輸出完整的 python 程式碼區塊，不要解釋。
範例是固定的，方法與類別的名稱不能改。
{ref}{diag}
說明：{unit.doc}
```python
{code}```
失敗的範例：
{_fail_lines(fails)}
"""


def rewrite_prompt(unit: Unit, notes: list[str]) -> str:
  """不帶舊程式碼，只帶規格＋累積的注意事項（lessons 解法與本次各輪診斷）"""
  body = "\n".join("- " + n.strip().lstrip("-").strip() for n in notes if n.strip())
  return impl_prompt(unit) + f"""
注意（先前嘗試失敗後得到的教訓，請務必遵守）：
{body}
範例是固定的，方法與類別的名稱不能改。請重新完整寫一次。
"""


def as_assert_code(examples: list[Example]) -> str:
  """把範例畫成 assert 測試的樣子，給測試腦和審查腦看（和它們要寫的格式一致）"""
  parts = []
  for e in examples:
    try:
      *head, last = ast.parse(e.snippet).body
    except (SyntaxError, ValueError):
      continue
    lines = [ast.unparse(h) for h in head]
    call = ast.unparse(last.value) if isinstance(last, ast.Expr) else ast.unparse(last)
    if e.expected.strip().startswith("raises"):
      lines += [f"with raises({e.expected.split()[1]}):", f"    {call}"]
    else:
      lines.append(f"assert {call} == {e.expected.strip()}")
    parts.append("\n".join(lines))
  return "\n\n".join(parts)


_ASSERT_FORMAT = """寫成一個 python 程式碼區塊，每個測試一段：先寫建立物件、操作的程式碼，最後用 assert 寫期望結果；
期望丟例外時，用 with raises(例外名稱): 包住會丟例外的那一行。每一段都要自己建立要用的物件。
不要 import、不要 unittest 類別、不要 print、不要解釋。期望值要寫成具體的常值。"""


def test_prompt(unit: Unit) -> str:
  origin = f"題目原文：{unit.task}\n" if unit.task else ""
  if unit.uncovered:
    todo = "\n".join(f"  - {unit.rules[i - 1]}" for i in unit.uncovered if i - 1 < len(unit.rules))
    origin += f"下面這些規則目前完全沒有測試，每一條一定要各出至少一個：\n{todo}\n"
  deps = f"可以使用的其他元件：\n{unit.context_iface}\n" if unit.context_iface else ""
  return f"""為下面的元件再寫 {MAX_EXTRA_TESTS} 個不同的測試。
優先針對題目原文裡每一條規則（例外、邊界、數量限制）各寫一個還沒被現有測試涵蓋的。
只能依據題目和規則出題：它們沒有要求的行為（例如沒說要檢查輸入型別、沒說某值不合法）不要要求丟例外。
{_ASSERT_FORMAT}
{origin}{deps}{_user_lessons_block(unit.task, unit.name, unit.doc)}
{unit.signature}
說明：{unit.doc}
現有的測試（不要重複）：
```python
{as_assert_code(unit.examples)}
```
"""


# ───────────────────────── 核心流程 ─────────────────────────
def _ev(unit: Unit, code: str, examples: list[Example]) -> list[dict]:
  """驗證候選程式碼。修改模式會先把它換進整份原檔（範例才用得到檔案裡其他既有元件）"""
  if unit.assemble is None:
    return evaluate(code, examples)
  try:
    full = unit.assemble(code)
  except Exception as e:   # 換不進去（名稱不一致、語法錯等）算全部失敗
    return [{"ok": False, "actual": f"error {type(e).__name__}: {str(e)[:100]}"} for _ in examples]
  return evaluate(full, examples)


def review_prompt(unit: Unit) -> str:
  rules = "\n".join(f"  {i}. {r}" for i, r in enumerate(unit.rules, 1)) or f"  {unit.doc}"
  deps = f"可以使用的其他元件：\n{unit.context_iface}\n" if unit.context_iface else ""
  return f"""你是程式審查員。下面這份實作已經通過了現有的測試，請你找出它還可能處理不對的地方。
逐條對照規則，想想：規則裡有沒有哪種情況現有測試沒碰到？特殊字元、空白、重複、不尋常的輸入呢？
每個功能都要同時考慮「成立」和「不成立」兩面（例如回傳 True 和 False 各一個），
以及「先改變狀態、再查詢結果」的情況（例如操作之後再檢查數量或順序）。不要只換個數字就當成新測試。
只能依據規則出題：規則沒有要求的行為（例如沒說要驗證輸入、沒說某個值不合法）不要要求丟例外。
輸入要短，不要用 * 1000 這類重複來做很大的輸入。最多寫 {MAX_EXTRA_TESTS} 個。
{_ASSERT_FORMAT}
{_user_lessons_block(unit.task, unit.name, unit.doc)}
{unit.signature}
規則：
{rules}
{deps}現有的測試（不要重複）：
```python
{as_assert_code(unit.examples)}
```
實作：
```python
{unit.code.rstrip()}
```
"""


def lint_issues(code: str) -> list[str]:
  """Python 語言層面的常見陷阱（和題目無關）：目前檢查「可變物件當預設參數」——所有呼叫會共用同一個物件"""
  try:
    tree = ast.parse(code)
  except SyntaxError:
    return []
  issues = []
  for n in ast.walk(tree):
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
      for d in n.args.defaults + [x for x in n.args.kw_defaults if x is not None]:
        if isinstance(d, (ast.List, ast.Dict, ast.Set)) or (
            isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id in {"list", "dict", "set"}):
          issues.append(f"{n.name} 的預設參數 {ast.unparse(d)} 是可變物件：每次呼叫會共用同一個，"
                        f"應改成預設 None，在函式裡再建立新的")
  return issues


def lint_fix(unit: Unit, llm, log=print) -> None:
  """通過範例後再檢查語言陷阱；請模型修正，修正版仍通過全部範例而且沒有陷阱才採用"""
  if not unit.code:
    return
  issues = lint_issues(unit.code)
  if not issues:
    return
  for msg in issues:
    log(f"   ⚠ {unit.name}：{msg}")
  for attempt in range(2):
    prompt = (f"下面的程式碼有這個問題，請修正它，其他行為完全不變。輸出完整的 python 程式碼區塊，不要解釋。\n"
              + "\n".join(f"- {m}" for m in issues)
              + f"\n```python\n{unit.code.rstrip()}\n```\n")
    fixed = _code_for(unit, llm(prompt, temperature=0.2 + 0.3 * attempt))
    if not fixed or lint_issues(fixed):
      continue
    # 不要求全過（元件本來就可能還有沒過的範例），只要求原本通過的一個都沒壞
    before = [r["ok"] for r in _ev(unit, unit.code, unit.examples)] if unit.examples else []
    after = [r["ok"] for r in _ev(unit, fixed, unit.examples)] if unit.examples else []
    if all(a or not b for a, b in zip(after, before)):
      unit.code = fixed
      log(f"   · 已修正 {unit.name} 的語言陷阱，範例仍全部通過")
      return
  log(f"   ⚠ {unit.name} 的語言陷阱沒能修正，保留原樣")
  unit.note = (unit.note + "；" if unit.note else "") + "有語言陷阱未修正：" + issues[0]


def strip_other_defs(code: str, own: str, others: set[str]) -> str:
  """模型有時把已有的元件又重寫一遍：去掉區塊裡屬於其他元件的頂層定義，只留自己的"""
  try:
    tree = ast.parse(code)
  except SyntaxError:
    return code
  lines = code.splitlines()
  drop: set[int] = set()
  for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name in others and n.name != own:
      start = min([d.lineno for d in n.decorator_list] + [n.lineno])
      drop.update(range(start, n.end_lineno + 1))
  if not drop:
    return code
  return "\n".join(l for i, l in enumerate(lines, 1) if i not in drop).strip("\n") + "\n"


def relocate_late_examples(units: list[Unit], log=print) -> int:
  """範例用到了排在後面才實作的元件：在原元件那裡驗證時那個元件還不存在，
  改放到它用到的元件裡最後實作的那一個底下（那時所有用到的元件都已經有了）"""
  pos = {u.name: i for i, u in enumerate(units)}
  moved = 0
  for i, u in enumerate(units):
    keep, out = [], []
    for e in u.examples:
      try:
        used = {n.id for n in ast.walk(ast.parse(e.snippet)) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
      except SyntaxError:
        keep.append(e)
        continue
      later = [n for n in used if pos.get(n, -1) > i]
      if not later:
        keep.append(e)
        continue
      out.append((e, later))
    if out and not keep:   # 全部搬走這個元件就沒有範例可驗證了：維持原狀
      continue
    for e, later in out:
      target = units[max(pos[n] for n in later)]
      target.examples.append(Example(e.snippet, e.expected, e.source, -1))   # 規則編號屬於原元件，換過去就不對應了
      moved += 1
      log(f"   · {u.name} 的範例用到後面才實作的 {', '.join(sorted(later))}，改放到 {target.name} 底下驗證："
          f"{e.snippet.splitlines()[-1]}")
    u.examples = keep
  return moved


def order_units(units: list[Unit]) -> list[Unit]:
  """找出元件之間的依賴（名稱出現在對方的簽名、規則或範例裡），依賴的排前面；有環就維持原順序。
  同時記下每個元件的（含間接）依賴到 unit.deps"""
  names = [u.name for u in units]
  direct: dict[str, list[str]] = {}
  for u in units:
    text = " ".join([u.signature, *(e.snippet for e in u.examples)])   # 只看實際用法，規則文字裡提到不算
    direct[u.name] = [n for n in names if n != u.name and re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", text)]
  order: list[str] = []
  remaining = list(names)
  while remaining:
    ready = [n for n in remaining if all(d in order for d in direct[n])]
    if not ready:   # 循環依賴：照原順序放，不硬排
      ready = [remaining[0]]
    order.append(ready[0])
    remaining.remove(ready[0])
  by_name = {u.name: u for u in units}

  def closure(n: str, seen: set[str]) -> None:
    for d in direct[n]:
      if d not in seen:
        seen.add(d)
        closure(d, seen)

  for u in units:
    seen: set[str] = set()
    closure(u.name, seen)
    seen.discard(u.name)
    before = order[:order.index(u.name)]   # 只依賴排在前面的：有循環時後面的那個不算，避免互相等待全部卡死
    u.deps = [n for n in before if n in seen]
  return [by_name[n] for n in order]


def _agree(actuals: list[str]) -> bool:
  return len(actuals) >= 2 and len(set(actuals)) == 1


def diagnose(unit: Unit, code: str, fails, llm, log=print, idx: int = 0) -> str:
  """回傳含「原因」與「修改」的診斷；只複述失敗訊息的不算，最多問兩次"""
  if not USE_DIAGNOSIS:
    return ""
  kw = {"model": DIAG_MODEL_NAME} if DIAG_MODEL_NAME else {}
  for attempt in range(2):
    text = llm(
        diagnose_prompt(unit, code, fails),
        temperature=DIAG_TEMPS[(idx + attempt) % len(DIAG_TEMPS)], num_predict=200, **kw,
    ).strip()[:300]
    if re.search(r"修改\s*[:：]", text):
      log(f"   🧐 診斷：{text.replace(chr(10), ' ')}")
      return text
    log("   🧐 診斷沒有給出修改方向（只複述了錯誤），重問" if attempt == 0
        else "   🧐 診斷仍沒有修改方向，這輪不採用")
  return ""


_RESULT_MARK = re.compile(r"\s*(returns?|回傳|->|=>|會丟|丟出?|raises?|應該?得到|得到)")


def concrete_rule(text: str) -> bool:
  """規則長得像「函式(具體值) 回傳/會丟 某某」：這是規格腦猜的單一例子，不是從題目整理出來的行為描述"""
  text = re.sub(r"^\s*(method:\s*)?", "", text or "")
  m = re.match(r"[A-Za-z_][\w.]*\s*\(", text)
  if not m:
    return False
  for j in range(m.end(), len(text)):
    if text[j] != ")":
      continue
    try:
      node = ast.parse(text[:j + 1], mode="eval").body
    except SyntaxError:
      continue
    if not isinstance(node, ast.Call):
      return False
    try:
      for a in list(node.args) + [k.value for k in node.keywords]:
        ast.literal_eval(a)
    except (ValueError, SyntaxError, TypeError):
      return False   # 參數不是具體值（例如變數名稱、「低於 -273.15」）：是行為描述
    m2 = _RESULT_MARK.match(text[j + 1:])
    if not m2:
      return False
    rest = text[j + 1 + m2.end():].strip()
    if m2.group(1) in ("會丟", "丟", "丟出", "raise", "raises"):
      return bool(re.match(r"[A-Z]\w*(Error|Exception)\b", rest))
    # 回傳的是具體值（數字、字串、容器、True/False/None），而不是型別描述（例如「-> float」）
    return bool(re.match(r"""(['"\-\d{\[(]|True\b|False\b|None\b|[A-Z]\w*(Error|Exception)\b)""", rest))
  return False


def protected(unit: "Unit", ex: Example) -> bool:
  """範例受不受「規則保護」（先當成實作問題、不輕易排除）：
  要對應到一條規則，而且那條規則是行為描述；具體值的規則和範例一樣是猜的，不保護"""
  if ex.source == "boundary":   # 邊界腦依題目原文推出來的，可信度高於規格腦猜的範例
    return True
  if ex.rule <= 0:
    return False
  return not (ex.rule <= len(unit.rules) and concrete_rule(unit.rules[ex.rule - 1]))


def too_many_suspects(n: int, picked: list[Example], unit: "Unit") -> bool:
  """排除上限：受保護的範例一次最多三分之一；全部加起來最多一半（大部分範例都說實作錯，就相信它們）"""
  prot = sum(1 for e in picked if protected(unit, e))
  return prot > max(1, n // 3) or len(picked) > max(1, n // 2)


def implement_unit(unit: Unit, llm, log=print, lesson_store=None) -> None:
  """產生 k 份、驗證、排除可疑範例、必要時除錯；結果寫回 unit"""
  cands: list[tuple[str, list[dict]]] = []  # (code, results)
  base_code = None
  if unit.base:   # 底稿版放在第一個：通過數一樣時優先選它
    text = llm(base_prompt(unit), temperature=SAMPLE_TEMPS[0])
    code = _code_for(unit, text)
    if code:
      res = _ev(unit, code, unit.examples)
      log(f"   · 底稿版：通過 {sum(r['ok'] for r in res)}/{len(res)}")
      cands.append((code, res))
      base_code = code
    else:
      log(f"   · 底稿版：沒有可用的程式碼（{why_no_code(text, unit.name)}）")
  for i in range(K_SAMPLES):
    text = llm(impl_prompt(unit), temperature=SAMPLE_TEMPS[i % len(SAMPLE_TEMPS)])
    code = _code_for(unit, text)
    if not code:
      log(f"   · 第 {i+1} 份：沒有可用的程式碼（{why_no_code(text, unit.name)}）")
      record_failure(f"{unit.name}：第 {i+1} 份沒有可用的程式碼（{why_no_code(text, unit.name)}）", text, 400)
      continue
    res = _ev(unit, code, unit.examples)
    n_ok = sum(r["ok"] for r in res)
    log(f"   · 第 {i+1} 份：通過 {n_ok}/{len(res)}")
    cands.append((code, res))
    if sum(1 for _, r in cands if all(x["ok"] for x in r)) >= ENOUGH_PASSING:
      break
    if len(cands) >= 3 and not any(all(x["ok"] for x in r) for _, r in cands):
      vecs = {tuple(x["ok"] for x in r) for _, r in cands}
      if len(vecs) == 1:   # 取樣沒有多樣性，繼續抽也沒用，直接進除錯
        log("   · 前幾份結果完全相同，停止取樣")
        break
  if not cands:
    unit.note = "模型沒有產出可解析的程式碼"
    return

  # 可疑範例：全部實作答案一致，卻和期望不同（錯誤類訊息不算，且一次最多排除三分之一）
  required = called_methods(unit)   # 排除範例之前先記下，之後用來確認沒有缺方法
  sus_idx = []
  for idx, ex in enumerate(unit.examples):
    actuals = [r[idx]["actual"] for _, r in cands]
    all_fail = all(not r[idx]["ok"] for _, r in cands)
    if all_fail and _agree(actuals) and not actuals[0].startswith(("error", "timeout")):
      if protected(unit, ex):   # 對應到行為描述規則的範例：先讓除錯腦試著把實作修對，不要一開始就當成範例有問題
        log(f"   · 規則 {ex.rule} 的範例沒過，先當成實作問題處理：{ex.snippet}")
      else:             # 邊界範例、沒標規則的範例、具體值規則的範例（都是規格腦猜的），才可能被排除
        sus_idx.append(idx)
  if too_many_suspects(len(unit.examples), [unit.examples[i] for i in sus_idx], unit):
    log(f"   ⚠ 疑似有問題的範例多達 {len(sus_idx)} 個，改視為實作問題，不排除")
    sus_idx = []
  keep: list[Example] = []
  for idx, ex in enumerate(unit.examples):
    if idx in sus_idx:
      unit.suspect.append(ex)
      why = "；它對應的規則是具體值的猜測，不受規則保護" if ex.rule > 0 else ""
      log(f"   ⚠ 範例可疑已排除：{ex.snippet} => {ex.expected}（所有實作皆得 {cands[0][1][idx]['actual']}{why}）")
    else:
      keep.append(ex)
  unit.examples = keep

  if unit.suspect:
    cands = [(c, _ev(unit, c, keep)) for c, _ in cands]
  best_code, best_res = max(cands, key=lambda it: sum(r["ok"] for r in it[1]))
  best_n = sum(r["ok"] for r in best_res)
  if base_code is not None and best_code == base_code:
    log("   · 選用底稿版本")

  rounds = 0
  notes: list[str] = []          # 本次執行累積的教訓：lessons 解法、各輪診斷
  learned: list[tuple[str, str]] = []   # (失敗輪的錯誤摘要, 診斷)
  rewrites: list[list[dict]] = []       # 各輪重寫版本的驗證結果
  best_diag: tuple[str, str] | None = None   # (改進前的錯誤摘要, 帶來改進的診斷)
  lesson_hit = False
  while best_n < len(keep) and rounds < MAX_DEBUG:
    rounds += 1
    fails = [(keep[i], best_res[i]["actual"]) for i in range(len(keep)) if not best_res[i]["ok"]]
    lesson = lesson_hint(lesson_store, unit, best_code, fails)
    if lesson and lesson not in notes:
      log(f"   🔎 Lessons 命中：{lesson}")
      notes.insert(0, lesson)
      lesson_hit = True
    diagnosis = diagnose(unit, best_code, fails, llm, log, rounds - 1)
    if diagnosis:
      notes.append(diagnosis)
    if REWRITE_FROM_SCRATCH and notes:
      prompt = rewrite_prompt(unit, notes)
    else:
      prompt = debug_prompt(unit, best_code, fails, lesson, diagnosis)
    code = _code_for(unit, llm(prompt, temperature=0.3 + 0.2 * (rounds - 1)))
    if not code:
      continue
    res = _ev(unit, code, keep)
    rewrites.append(res)
    n = sum(r["ok"] for r in res)
    log(f"   · 除錯第 {rounds} 輪：通過 {n}/{len(keep)}")
    if n > best_n:
      best_code, best_res, best_n = code, res, n
      if diagnosis and fails:
        best_diag = (fails[0][1], diagnosis)
        if n == len(keep):
          learned.append(best_diag)

  # 修好之後的各個重寫版本若對同一範例給出一致、卻和期望不同的答案 → 範例本身可疑
  if best_n < len(keep) and len(rewrites) >= 2:
    sus, deferred = set(), set()
    for i in range(len(keep)):
      if best_res[i]["ok"]:
        continue
      acts = [r[i]["actual"] for r in rewrites]
      m = re.match(r"error (\w+)", acts[0])
      impl_err = bool(m and m.group(1) in IMPL_ERRORS)
      if (all(not r[i]["ok"] for r in rewrites) and len(set(acts)) == 1 and not impl_err
          and keep[i].source != "boundary"
          and not any(k in acts[0] for k in ("timeout", "不是可呼叫"))):
        if unit.deps and m:   # 丟出例外、又有依賴：也可能是依賴元件的問題，先交給連帶修正，修不好才排除
          deferred.add(i)
        else:
          sus.add(i)
    if too_many_suspects(len(keep), [keep[i] for i in sus | deferred], unit):
      log(f"   ⚠ 疑似有問題的範例多達 {len(sus) + len(deferred)} 個，改視為實作問題，不排除")
      sus, deferred = set(), set()
    unit.deferred = [keep[i] for i in sorted(deferred)]
    unit.deferred_note = {keep[i].snippet: f"{len(rewrites)} 個不同重寫版本都得 {best_res[i]['actual']}"
                          for i in deferred}
    if sus:
      for i in sorted(sus):
        unit.suspect.append(keep[i])
        log(f"   ⚠ 範例可疑已排除：{keep[i].snippet} => {keep[i].expected}"
            f"（{len(rewrites)} 個不同重寫版本都得 {best_res[i]['actual']}）")
      keep = [e for i, e in enumerate(keep) if i not in sus]
      best_res = [r for i, r in enumerate(best_res) if i not in sus]
      best_n = sum(r["ok"] for r in best_res)
      unit.examples = keep
      # 排除可疑範例後才全過：帶來最大改進的那輪診斷同樣是有效經驗
      if best_n == len(keep) and best_diag and not learned:
        learned.append(best_diag)

  for line in _LESSON_LOG:
    log(line)
  _LESSON_LOG.clear()
  if learned and lesson_store is not None and lesson_hit:
    # 命中舊經驗並且成功：不是新知識，不重複新增，只記一次功勞
    credit_lessons(unit, lesson_store, log)
  elif learned and lesson_store is not None:
    bad_text, diag = learned[-1]
    err = real_error_type(bad_text)
    if err:   # 只有「真的例外」修好了才記；答案不對類的修正多半綁死在這一題的期望值上，換題就是誤導
      lesson_store.add_lesson({
          "targets": [unit.name],
          "error_type": err,
          "pitfall": re.sub(r"\s+", " ", bad_text)[:180],
          "solution": diag,
      })
      log("   💾 這次修好了，已把「錯誤 → 診斷」記進 lessons（已驗證）")
    else:
      log("   · 這次修好的是「答案不對」，不是真的例外：這類修正綁在這一題的期望值上，不記成 lessons")

  unit.pool = [c for c, r in zip((c for c, _ in cands), (_ev(unit, c, keep) for c, _ in cands))
               if all(x["ok"] for x in r)] if keep else []
  unit.code = best_code
  unit.passed_all = best_n == len(keep) and bool(keep)
  missing = [m for m in required if m not in defined_methods(best_code, unit.name)]
  if missing:
    unit.passed_all = False
    log(f"   ⚠ 範例用到的方法沒有被實作：{', '.join(missing)}")
  if not unit.passed_all:
    unit.note = f"最佳版本只通過 {best_n}/{len(keep)} 個範例"
    if missing:
      unit.note = f"缺少方法：{', '.join(missing)}；" + unit.note
    unit.failing = [(keep[i].snippet, keep[i].expected, best_res[i]["actual"])
                    for i in range(len(keep)) if not best_res[i]["ok"]]
    unit.lessons_used = []   # 沒修好：用到的經驗不記功勞（mark_used 已經記過一次使用）


def _try_fix(unit: Unit, code: str, fails, must: list[Example], llm, log, lesson_store,
             rewrite: bool = False) -> str | None:
  """診斷 → 修正（必要時再從頭重寫一次）；新版本要同時通過 unit.examples 和 must 才回傳"""
  diagnosis = diagnose(unit, code, fails, llm, log)
  before = len(unit.lessons_used)
  hint = lesson_hint(lesson_store, unit, code, fails)
  if hint:
    log(f"   🔎 Lessons 命中：{hint}")
  for line in _LESSON_LOG:
    log(line)
  _LESSON_LOG.clear()
  text = llm(debug_prompt(unit, code, fails, hint, diagnosis), temperature=0.3)
  fixed = _code_for(unit, text)
  if fixed and all(x["ok"] for x in _ev(unit, fixed, unit.examples + must)):
    if hint and len(unit.lessons_used) > before:
      credit_lessons(unit, lesson_store, log)
    return fixed
  if rewrite:   # 第二次：不帶舊程式碼，只帶規格＋這輪診斷，從頭重寫
    full = dataclasses.replace(unit, examples=unit.examples + must)
    text = llm(rewrite_prompt(full, [diagnosis] if diagnosis else []), temperature=0.5)
    fixed = _code_for(unit, text)
    if fixed and all(x["ok"] for x in _ev(unit, fixed, unit.examples + must)):
      return fixed
  unit.lessons_used = unit.lessons_used[:before]
  return None


def is_crash(code: str, ex: Example, actual: str) -> bool:
  """期望一個值，實作卻丟出程式碼裡沒有主動 raise 的例外：程式本身當掉，不是行為上的爭議"""
  if ex.expected.startswith("raises"):
    return False
  m = re.match(r"error (\w+)", actual)
  if not m or m.group(1) == "timeout":
    return False
  return not re.search(rf"\braise\s+{m.group(1)}\b", code)


def add_extra_tests(unit: Unit, llm, log=print, lesson_store=None, review: bool = False) -> None:
  """測試腦／審查腦只能「加測試」，不能改變行為：
  - 和已驗證的實作一致 → 保留，當作之後的回歸測試。
  - 不一致 → 捨棄。它們和規格腦是同一個模型，會一起誤讀題目，互相印證不算獨立證據；
    過去照它們改實作，幾乎都是加進題目沒要求的檢查（<=、isinstance、特定數值的特例）。
  - 唯一例外：期望一個值，實作卻丟出它自己沒寫 raise 的例外（AttributeError、
    pop from empty list 這類）——那是程式真的當掉，交給除錯腦修，修好且仍通過所有舊範例才採用。
  """
  if not unit.code or not unit.passed_all:
    return
  label = "審查腦" if review else "測試腦"
  raw_text = llm(review_prompt(unit) if review else test_prompt(unit),
                 temperature=0.5 if review else 0.4)
  extra = parse_assert_examples(raw_text)
  for e in extra:
    e.source, e.rule = "testbrain", -1
  extra = extra[:MAX_EXTRA_TESTS * 2]
  n_raw = len(extra)
  heavy = [e for e in extra if too_heavy(e.snippet)]
  for e in heavy:
    log(f"   ⚠ {label}給的輸入太大，已略過（避免空轉吃光 CPU）：{e.snippet[:60]}")
  extra = [e for e in extra if e not in heavy]
  seen = {example_key(e) for e in unit.examples}
  fresh: list[Example] = []
  for e in extra:   # 和既有範例、或彼此之間結構相同的，不重複收
    k = example_key(e)
    if k not in seen:
      seen.add(k)
      fresh.append(e)
  extra = fresh
  def _profile(e: Example):
    try:
      body = ast.parse(e.snippet).body
    except SyntaxError:
      return None, 0
    calls = frozenset(n.func.attr for n in ast.walk(ast.Module(body=body, type_ignores=[]))
                      if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute))
    return (calls, e.expected.strip()), len(body)
  known_profiles: dict = {}
  for e in unit.examples:
    p, n = _profile(e)
    if p is not None:
      known_profiles[p] = min(n, known_profiles.get(p, n))
  slim: list[Example] = []
  for e in extra:   # 用到同一組方法、期望也一樣，只是把操作重複得更長：沒有測到新東西
    p, n = _profile(e)
    if p is not None and p[0] and p in known_profiles and n >= 2 * known_profiles[p] and n > 4:
      continue
    slim.append(e)
    if p is not None:
      known_profiles[p] = min(n, known_profiles.get(p, n))
  if len(slim) < len(extra):
    log(f"   · {label}有 {len(extra) - len(slim)} 個只是把已有的操作重複得更長，已略過")
  extra = slim
  n_new = len(extra)
  extra = [e for e in extra if not undefined_names(e.snippet, {unit.name} | set(unit.known) | set(unit.deps))]
  if not extra:
    if not n_raw:
      why = "無法解析"
    elif not n_new:
      why = "全部和已有的測試重複"
    else:
      why = f"{n_new} 個引用了未定義的名稱"
    log(f"   · {label}：沒有可用的額外測試（{why}）")
    if n_new or not n_raw:   # 單純重複不算失敗
      record_failure(f"{unit.name}：{label}沒有可用的額外測試（{why}）", raw_text)
    return
  res = _ev(unit, unit.code, extra)
  kept = 0
  crashes: list[tuple[Example, str]] = []
  for ex, r in zip(extra, res):
    if r["ok"]:
      unit.examples.append(ex)
      kept += 1
    elif is_crash(unit.code, ex, r["actual"]):
      crashes.append((ex, r["actual"]))
    else:
      log(f"   ⚠ {label}的期望與實作不一致，已捨棄：{ex.snippet} => {ex.expected}（實作得 {r['actual']}）")
  for ex, actual in crashes:
    fixed = _try_fix(unit, unit.code, [(ex, actual)], [ex], llm, log, lesson_store)
    if fixed and all(x["ok"] for x in _ev(unit, fixed, unit.examples)):
      unit.code = fixed
      unit.examples.append(ex)
      kept += 1
      log(f"   · 實作修好了{label}找到的當掉情況：{ex.snippet}")
    else:
      log(f"   ⚠ {label}找到的當掉情況修不好，已捨棄：{ex.snippet} => {ex.expected}（實作得 {actual}）")
  log(f"   · {label}：保留 {kept}/{len(extra)} 個")


def final_check(units: list[Unit], log=print) -> None:
  """組好整份模組後，用每個元件自己的範例再驗一次：各自驗證通過、合在一起卻壞掉時要誠實回報"""
  full = build_module_source(units)
  for u in units:
    if not (u.code and u.passed_all and u.examples):
      continue
    res = evaluate(full, u.examples)
    bad = [(e, r["actual"]) for e, r in zip(u.examples, res) if not r["ok"]]
    if bad:
      u.passed_all = False
      u.note = f"單獨驗證通過，但組成整份模組後有 {len(bad)} 個範例失敗"
      u.failing = [(e.snippet, e.expected, a) for e, a in bad]
      log(f"   ⚠ {u.name}：{u.note}")


def build_module_source(units: list[Unit]) -> str:
  parts = [u.code.rstrip("\n") + "\n" for u in units if u.code]
  src = "\n\n".join(parts)
  try:
    return dedupe_top_level(src)[0]
  except SyntaxError:
    return src


def build_test_source(module: str, units: list[Unit], star: bool = False) -> str:
  names = ", ".join(u.name for u in units if u.code)
  lines = ["import os as _os", "import shutil as _shutil", "import tempfile as _tempfile", "import unittest"]
  lines += [f"from {module} import {names}"] if names else []
  if star:   # 修改模式的範例可能也用到檔案裡其他既有名稱
    lines.append(f"from {module} import *  # noqa: F401,F403")
  lines += ["", "", "class TestGenerated(unittest.TestCase):",
            "    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾",
            "    def setUp(self):",
            "        self._old_cwd = _os.getcwd()",
            "        self._tmp_dir = _tempfile.mkdtemp()",
            "        _os.chdir(self._tmp_dir)",
            "",
            "    def tearDown(self):",
            "        _os.chdir(self._old_cwd)",
            "        _shutil.rmtree(self._tmp_dir, ignore_errors=True)",
            ""]
  n = 0
  for u in units:
    if not u.code:
      continue
    for ex in u.examples:
      n += 1
      tree = ast.parse(ex.snippet)
      *head, last = tree.body
      lines.append(f"    def test_{u.name}_{n}(self):")
      for h in head:
        lines.extend("        " + l for l in ast.unparse(h).splitlines())
      call = ast.unparse(last.value)
      exp = ex.expected.strip()
      if exp.startswith("raises"):
        lines.append(f"        with self.assertRaises({exp.split()[1]}):")
        lines.append(f"            {call}")
      else:
        val = ast.literal_eval(exp)
        if isinstance(val, float):
          lines.append(f"        self.assertAlmostEqual({call}, {val!r})")
        else:
          lines.append(f"        self.assertEqual({call}, {exp})")
      lines.append("")
  if n == 0:
    lines.append("    def test_placeholder(self):")
    lines.append("        self.fail('沒有任何可驗證的範例')")
  lines += ["", "if __name__ == '__main__':", "    unittest.main()", ""]
  return "\n".join(lines)


def module_from_task(task: str) -> str | None:
  """題目裡明確指定的檔名優先：『text_utils.py』或『寫 text_utils 模組』；沒有就回 None"""
  m = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\.py\b", task)
  if m:
    return m.group(1)
  m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*模組", task)
  return m.group(1) if m else None


def existing_names(src: str) -> set[str]:
  """既有檔案頂層的名稱：函式、類別、變數、匯入"""
  names: set[str] = set()
  for n in ast.parse(src).body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
      names.add(n.name)
    elif isinstance(n, (ast.Import, ast.ImportFrom)):
      names.update((a.asname or a.name).split(".")[0] for a in n.names)
    elif isinstance(n, (ast.Assign, ast.AnnAssign)):
      targets = n.targets if isinstance(n, ast.Assign) else [n.target]
      names.update(t.id for t in targets if isinstance(t, ast.Name))
  return names


def _split_def(code: str, name: str) -> tuple[list[str], str]:
  """把候選碼拆成（匯入敘述, 名為 name 的那一個定義）；其他頂層敘述一律丟掉"""
  tree = ast.parse(code)
  lines = code.splitlines()
  imports: list[str] = []
  defn = None
  for node in tree.body:
    if isinstance(node, (ast.Import, ast.ImportFrom)):
      imports.append(ast.unparse(node))
    elif (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
          and node.name == name and defn is None):
      start = min([d.lineno for d in node.decorator_list] + [node.lineno])
      defn = "\n".join(lines[start - 1:node.end_lineno])
  if defn is None:
    raise EditError(f"找不到名為 {name} 的定義")
  return imports, defn


def _add_imports(source: str, imports: list[str]) -> str:
  tree = ast.parse(source)
  have = {ast.unparse(n) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))}
  new = [i for i in dict.fromkeys(imports) if i not in have]
  if not new:
    return source
  last = 0
  for i, n in enumerate(tree.body):
    is_doc = (i == 0 and isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
              and isinstance(n.value.value, str))
    if isinstance(n, (ast.Import, ast.ImportFrom)) or is_doc:
      last = n.end_lineno
    else:
      break
  lines = source.splitlines(keepends=True)
  if last and not lines[last - 1].endswith("\n"):
    lines[last - 1] += "\n"
  lines[last:last] = [x + "\n" for x in new]
  return "".join(lines)


def dedupe_top_level(source: str) -> tuple[str, list[str]]:
  """同一個名稱在檔案頂層定義了不只一次時，只留最後一個（Python 本來就是最後一個生效，所以行為不變）。
  回傳（清理後的原始碼, 有重複的名稱）"""
  tree = ast.parse(source)
  last: dict[str, ast.AST] = {}
  for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
      last[n.name] = n
  lines = source.splitlines(keepends=True)
  drop: set[int] = set()
  dups: list[str] = []
  for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and last[n.name] is not n:
      start = min([d.lineno for d in n.decorator_list] + [n.lineno])
      drop.update(range(start, n.end_lineno + 1))
      if n.name not in dups:
        dups.append(n.name)
  if not drop:
    return source, []
  out = "".join(l for i, l in enumerate(lines, 1) if i not in drop)
  return re.sub(r"\n{4,}", "\n\n\n", out), dups


def apply_unit(source: str, name: str, code: str) -> str:
  """把一個元件的新版本換進整份原檔（沒有就新增），其餘內容原封不動；失敗拋 EditError"""
  imports, defn = _split_def(code, name)
  out, _ = apply_edit(source, name, defn)
  return _add_imports(out, imports)


def _run_test_file(path: str, code_dir: str) -> tuple[bool, str]:
  try:
    p = subprocess.run([sys.executable, path], capture_output=True, text=True,
                       timeout=60, env=build_subprocess_env(code_dir))
  except subprocess.TimeoutExpired:
    return False, "測試執行逾時"
  return p.returncode == 0, (p.stdout + p.stderr).strip()


def joint_prompt(unit: Unit, deps: list[Unit], fails: list[tuple[str, str, str]]) -> str:
  dep_code = "\n\n".join(d.code.rstrip() for d in deps)
  lines = "\n".join(f"  {sn}\n    期望 {ex}，實際 {act}" for sn, ex, act in fails[:4])
  return f"""下面的 {unit.name} 一直沒辦法通過範例。問題可能不在 {unit.name} 本身，
而是它用到的既有元件少了什麼（例如兩個物件怎麼比較是否相等、缺少某個屬性或方法）。
你可以同時修改既有元件和 {unit.name}，但既有元件原本的行為必須保留。
輸出一個 python 程式碼區塊，裡面放所有你修改過的元件（含 {unit.name}）的完整定義，不要解釋、不要測試程式碼。

題目原文：{unit.task}

既有元件：
```python
{dep_code}
```

{unit.name} 的說明：{unit.doc}
{unit.name} 目前的程式碼：
```python
{unit.code.rstrip()}
```
失敗的範例：
{lines}
"""


def exclude_deferred(unit: Unit, log=print) -> None:
  """連同依賴元件一起改也修不好：先前暫緩的可疑範例（各版本答案一致地丟出同一個例外）現在才排除"""
  bad = [e for e in unit.deferred if e in unit.examples]
  if not bad or not unit.code:
    return
  required = called_methods(unit)
  for e in bad:
    unit.suspect.append(e)
    log(f"   ⚠ 範例可疑已排除：{e.snippet} => {e.expected}"
        f"（{unit.deferred_note.get(e.snippet, '各版本結果一致')}，連同依賴元件一起改也修不好）")
  unit.examples = [e for e in unit.examples if e not in bad]
  unit.deferred = []
  res = _ev(unit, unit.code, unit.examples)
  missing = [m for m in required if m not in defined_methods(unit.code, unit.name)]
  unit.passed_all = bool(unit.examples) and all(r["ok"] for r in res) and not missing
  unit.failing = [(e.snippet, e.expected, r["actual"]) for e, r in zip(unit.examples, res) if not r["ok"]]
  if unit.passed_all:
    unit.note = ""
  else:
    unit.note = f"最佳版本只通過 {sum(r['ok'] for r in res)}/{len(res)} 個範例"
    if missing:
      unit.note = f"缺少方法：{', '.join(missing)}；" + unit.note


def joint_repair(unit: Unit, deps: list[Unit], llm, log=print, attempts: int = 2) -> list[str]:
  """元件除錯失敗時，允許連同依賴元件一起改：所有依賴元件自己的範例和這個元件的範例都要通過才採用。
  回傳被改動的依賴元件名稱（失敗回傳空清單，且什麼都不改）"""
  if not deps or not unit.code or not unit.failing:
    return []
  log(f"   🔗 {unit.name} 修不好，試著連同 {', '.join(d.name for d in deps)} 一起改")
  for attempt in range(attempts):
    text = llm(joint_prompt(unit, deps, unit.failing), temperature=0.3 + 0.3 * attempt)
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S) or [text]
    src = max(blocks, key=len)
    new: dict[str, str] = {}
    for name in [d.name for d in deps] + [unit.name]:
      try:
        imports, defn = _split_def(strip_test_code(src), name)
        new[name] = ("\n".join(imports) + "\n\n" if imports else "") + defn + "\n"
      except Exception:
        continue
    if unit.name not in new:
      log(f"   · 第 {attempt + 1} 次：沒有 {unit.name} 的定義")
      continue
    codes = [new.get(d.name, d.code) for d in deps] + [new[unit.name]]
    full = "\n\n".join(c.rstrip() for c in codes) + "\n"
    checks = [e for d in deps for e in d.examples] + list(unit.examples)
    res = evaluate(full, checks)
    n_ok = sum(r["ok"] for r in res)
    log(f"   · 第 {attempt + 1} 次：通過 {n_ok}/{len(res)}（含既有元件自己的範例）")
    if n_ok == len(res):
      changed = []
      for d in deps:
        if d.name in new and new[d.name].strip() != d.code.strip():
          d.code = new[d.name]
          changed.append(d.name)
      unit.code = new[unit.name]
      unit.passed_all, unit.failing = True, []
      unit.note = ""
      log(f"   · 一起修好了" + (f"（同時修改了 {', '.join(changed)}）" if changed else ""))
      return changed or [unit.name]
  return []


# ───────────────────────── 機制觸發統計 ─────────────────────────
# 用來判斷哪些補救機制還在發揮作用：多次執行都是 0 的，就是可以考慮刪掉的候選
STATS: dict[str, int] = {}
_STAT_PATTERNS = [   # (名稱, log 訊息裡的特徵字)
    ("規格:未定義變數", "範例引用了未定義的"),
    ("規格:再問一次", "再問一次"),
    ("規格:範例改放後面元件", "改放到"),
    ("規格:退回一次問完", "退回一次問完"),
    ("規格:規則太多重問", "規則太多"),
    ("規格:名稱對不上重問", "名稱對不上"),
    ("規格:邊界範例", "邊界腦："),
    ("規格:矛盾範例", "矛盾範例："),
    ("底稿:找到", "📚 底稿："),
    ("底稿:採用", "選用底稿版本"),
    ("實作:可疑範例排除", "範例可疑已排除"),
    ("實作:lessons命中", "Lessons 命中"),
    ("實作:lessons奏效", "經驗再度奏效"),
    ("實作:lessons淘汰", "已淘汰"),
    ("經驗:套用你的經驗", "套用你的經驗"),
    ("解法庫:參考", "解法庫：參考"),
    ("解法庫:存入", "存進解法庫"),
    ("解法庫:停用", "解法庫停用"),
    ("解法庫:交叉驗證失敗", "解法庫交叉驗證"),
    ("實作:連帶修正嘗試", "試著連同"),
    ("實作:連帶修正成功", "一起修好了"),
    ("實作:語言陷阱", "預設參數"),
    ("實作:語言陷阱已修", "的語言陷阱，範例仍全部通過"),
    ("額外:輸入太大", "輸入太大"),
    ("額外:冗長重複", "重複得更長"),
    ("額外:修好當掉", "實作修好了"),
    ("組檔:重複定義清除", "定義了不只一次"),
    ("組檔:合起來壞掉", "組成整份模組後"),
]
_STAT_DIRECT = ["實作:夾帶定義去除", "去重:結構相同"]


def hit(name: str, n: int = 1) -> None:
  STATS[name] = STATS.get(name, 0) + n


def _count_log(msg: str) -> None:
  for name, key in _STAT_PATTERNS:
    if key in msg:
      hit(name)


def stats_line() -> str:
  names = [n for n, _ in _STAT_PATTERNS] + _STAT_DIRECT
  return "📊 機制觸發：" + "、".join(f"{n} {STATS.get(n, 0)}" for n in dict.fromkeys(names))


# ───────────────────────── 失敗記錄 ─────────────────────────
# 每次執行結束時，把這次「出問題的地方」附加到這個檔案（完全順利的執行不寫）
FAIL_LOG_FILE = "agent_failures.txt"
_FAILS: list[str] = []
_CUR_TASK = {"task": "", "start": 0.0}


def record_failure(title: str, raw: str | None = None, limit: int = 800) -> None:
  """記一筆失敗；raw 是模型的原始回應（讀不懂的時候最需要看它）"""
  item = title
  if raw is not None:
    body = raw.strip()[:limit] or "（空白）"
    item += "\n      ── 模型原文 ──\n      " + body.replace("\n", "\n      ")
  _FAILS.append(item)


def _flush_failures(result: dict) -> None:
  ok = bool(result.get("ok"))
  if ok and not _FAILS:
    return
  lines = ["", "=" * 70,
           f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {'✅ 通過' if ok else '❌ 未通過'}  "
           f"（{time.time() - _CUR_TASK['start']:.0f} 秒）",
           f"題目：{_CUR_TASK['task']}", "-" * 70]
  if result.get("error"):
    lines.append(f"❌ {result['error']}")
  lines += [f"  {x}" for x in _FAILS]
  for u in result.get("units", []):
    if not u.get("passed_all"):
      lines.append(f"  ❌ 最後未通過：{u['name']}（{u.get('note') or '範例沒有全過'}）")
      for sn, ex, act in u.get("failing", []):
        lines.append(f"      ✗ {sn.replace(chr(10), '; ')}  期望 {ex}，實際 {act}")
  if not ok and result.get("output"):
    lines += ["  ── 測試輸出 ──"] + ["      " + l for l in str(result["output"]).splitlines()[-25:]]
  try:
    with open(FAIL_LOG_FILE, "a", encoding="utf-8") as f:
      f.write("\n".join(lines) + "\n")
  except OSError:
    pass


def _with_lost(result: dict, lost: list[Unit], log=print) -> dict:
  """規格階段沒能給出任何範例的元件：不能默默消失，要列在結果裡並讓整體算失敗（也在這裡印出機制統計）"""
  result["stats"] = dict(STATS)
  log(stats_line())
  if lost:
    for u in lost:
      log(f"   ❌ {u.name}：規格沒有產出可用的範例，這個元件沒有被實作")
    result["units"] = list(result.get("units", [])) + [
        {"name": u.name, "passed_all": False, "suspect": 0, "examples": 0,
         "note": "規格沒有產出可用的範例，這個元件沒有被實作", "failing": [], "suspect_examples": []}
        for u in lost]
    result["ok"] = False
    result["lost"] = [u.name for u in lost]
  _flush_failures(result)
  return result


def _unit_summary(units: list[Unit]) -> list[dict]:
  return [
      {"name": u.name, "passed_all": u.passed_all, "suspect": len(u.suspect),
       "examples": len(u.examples), "note": u.note,
       "failing": u.failing,
       "suspect_examples": [(e.snippet, e.expected) for e in u.suspect]}
      for u in units
  ]


class BaseLibrary:
  """底稿庫：把資料夾裡每個 .py 的頂層類別／函式切成一份一份底稿（附上檔案開頭的說明和 import），
  用 embedding 找和新元件最像的一份。embed(texts) -> 向量 list"""

  def __init__(self, folder: str, embed):
    self.embed = embed
    self.items: list[dict] = []
    for fn in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
      if not fn.endswith(".py") or fn.startswith("_"):
        continue
      try:
        with open(os.path.join(folder, fn), encoding="utf-8") as f:
          src = f.read()
        tree = ast.parse(src)
      except (OSError, SyntaxError, UnicodeDecodeError):
        continue
      doc = ast.get_docstring(tree) or ""
      imports = "\n".join(ast.get_source_segment(src, n) for n in tree.body
                          if isinstance(n, (ast.Import, ast.ImportFrom)))
      for n in tree.body:
        if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and not n.name.startswith("_"):
          seg = ast.get_source_segment(src, n) or ""
          code = (imports + "\n\n\n" if imports else "") + seg
          self.items.append({"file": fn[:-3], "name": n.name, "code": code,
                             "text": (doc + "\n" + seg)[:BASE_EMBED_CHARS]})
    self.vecs = [self._norm(v) for v in embed([it["text"] for it in self.items])] if self.items else []

  @staticmethod
  def _norm(v) -> list[float]:
    v = [float(x) for x in v]
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]

  def search(self, query: str):
    """回傳 (相似度, 底稿) 或 None"""
    if not self.items:
      return None
    q = self._norm(self.embed([query])[0])
    scored = [(sum(a * b for a, b in zip(q, v)), it) for v, it in zip(self.vecs, self.items)]
    return max(scored, key=lambda x: x[0])


def find_base(unit: Unit, bases, log=print) -> None:
  """新建元件時找最像的底稿；不論有沒有採用都把分數印出來（用來校準門檻）"""
  unit.base = None
  if bases is None or unit.existing:
    return
  hit = bases.search(f"{unit.signature}\n{unit.doc}")
  if hit is None:
    return
  score, it = hit
  if score >= BASE_MIN_SCORE:
    unit.base = it
    log(f"   📚 底稿：{unit.name} ← {it['file']}.{it['name']}（相似度 {score:.2f}）")
  else:
    log(f"   · 底稿：{unit.name} 最像 {it['file']}.{it['name']}（相似度 {score:.2f}，未達 {BASE_MIN_SCORE}，不採用）")


def base_prompt(unit: Unit) -> str:
  return impl_prompt(unit) + (
      "\n底稿（一份做類似事情的現成程式，請以它為基礎改寫成上面要求的元件）：\n"
      f"```python\n{unit.base['code'].rstrip()}\n```\n"
      f"改寫時：名稱改成 {unit.name}；參數、回傳值、丟出的例外一律照上面的題目、說明和範例；"
      "題目沒要求的方法和行為刪掉；底稿裡和題目要求相同的做法可以照用。\n")


def find_refs(unit: Unit, solutions, module: str, log=print) -> None:
  """從解法庫找類似的元件，只給實作腦參考寫法"""
  unit.refs = []
  if solutions is None:
    return
  hits = solutions.find(unit.name, unit.signature, unit.doc, unit.rules, module=module)
  unit.refs = [it for _, it in hits]
  if hits:
    log("   📗 解法庫：參考 " + "、".join(f"{it['module']}.{it['name']}（相似度 {sc:.2f}）" for sc, it in hits))


def learn_solutions(solutions, units: list[Unit], module: str, task: str, ok: bool, log=print,
                    store: bool = True) -> None:
  """整份模組跑完：被參考的解法記功過；整份測試通過時，把通過的元件存進解法庫"""
  if solutions is None:
    return
  for u in units:
    if u.refs:
      for name in solutions.credit([it["id"] for it in u.refs], bool(ok and u.passed_all)):
        log(f"   🗑 解法庫停用：{name}（被參考後失敗的次數明顯比成功多）")
  if not (store and ok):
    return
  def check(code, exs):
    return [r["ok"] for r in evaluate(code, [Example(sn, exp) for sn, exp in exs])]
  added = []
  for u in units:
    if not (u.passed_all and u.code):
      continue
    stored, msgs = solutions.add(module, task, u.name, u.signature, u.doc, u.rules, u.code,
                                 examples=[(e.snippet, e.expected) for e in u.examples],
                                 context=u.context, evaluate=check)
    for m in msgs:
      log(f"   🗑 {m}" if m.startswith("解法庫停用") else f"   📗 {u.name}：解法庫交叉驗證，{m}")
    if stored:
      added.append(u.name)
  if added:
    log(f"   📗 已把 {', '.join(added)} 存進解法庫（共 {len(solutions.active())} 條可用）")


def run_pipeline(
    task: str,
    llm,
    code_dir: str = GENERATED_CODE_DIR,
    test_dir: str = GENERATED_TEST_DIR,
    default_module: str = "generated_module",
    log=print,
    lesson_store=None,
    avoid_names: set[str] | None = None,
    existing_path: str | None = None,
    test_path: str | None = None,
    solutions=None,
    bases=None,
) -> dict:
  """llm(prompt, temperature=...) -> str。回傳摘要 dict。
  existing_path 指向既有檔案時進入修改模式：只改需要改的元件，其餘原封不動。"""
  _raw_log = log
  STATS.clear()
  _FAILS.clear()
  _CUR_TASK.update(task=task, start=time.time())

  def log(msg, _l=_raw_log):
    if isinstance(msg, str):
      msg = msg.replace("\n", "; ")
      _count_log(msg)
      if msg.lstrip().startswith(("⚠", "❌", "💥")):
        _FAILS.append(msg.strip())
    _l(msg)
  existing_src = None
  if existing_path and os.path.exists(existing_path):
    with open(existing_path, encoding="utf-8") as f:
      existing_src = f.read()
    try:
      ast.parse(existing_src)
    except SyntaxError as e:
      res = {"ok": False, "units": [],
             "error": f"既有檔案 {existing_path} 本身有語法錯誤（第 {e.lineno} 行：{e.msg}），請先修好它"}
      _flush_failures(res)
      return res
  if existing_src is not None:
    cleaned, dups = dedupe_top_level(existing_src)
    if dups:
      log(f"   ⚠ 既有檔案裡 {', '.join(dups)} 定義了不只一次（只有最後一個會生效），先把前面的刪掉")
      existing_src = cleaned
  modify = existing_src is not None
  known = frozenset(existing_names(existing_src)) if modify else frozenset()

  applied = user_lessons_for(task)
  if applied:
    log(f"📘 套用你的經驗 {len(applied)} 條：" + "；".join(a[:30] for a in applied))
  log("🧠 規格腦：" + ("對照既有檔案，列出要新增或修改的元件" if modify else "拆解題目"))
  module, units, lost = None, [], []
  for attempt in range(2):
    if attempt == 0:
      module, units = make_spec(task, existing_src, llm, log, known)
    else:   # 兩步驟失敗，退回一次問完的舊格式
      log("   · 兩步驟規格沒有產出可用的元件，退回一次問完")
      one_shot = llm(spec_prompt(task, existing_src), temperature=0.4)
      module, units = parse_spec(one_shot)
      drop_bad_examples(units, log, known)
      if not [u for u in units if u.examples]:
        record_failure("一次問完的規格也讀不出任何有範例的元件", one_shot)
    candidates = drop_test_units(drop_method_units(units))
    lost = [u for u in candidates if not u.examples]
    units = [u for u in candidates if u.examples]
    if units:
      break
  if not units:
    log(stats_line())
    res = {"ok": False, "error": "規格腦沒有產出可用的元件與範例", "units": [], "stats": dict(STATS)}
    _flush_failures(res)
    return res
  add_boundary_examples(task, units, llm, log)
  remove_conflicting_examples(task, units, log)
  if modify:
    code_dir = os.path.dirname(os.path.abspath(existing_path))
    module = os.path.splitext(os.path.basename(existing_path))[0]
  else:
    module = re.sub(r"\W", "_", module_from_task(task) or module or default_module).lower()
    if avoid_names and module in {n.lower() for n in avoid_names}:
      log(f"   ⚠ 模組名稱 {module} 和專案既有檔案同名，改用 {module}_gen")
      module = module + "_gen"
  if not modify:
    units = order_units(units)   # 被依賴的元件先做
    if relocate_late_examples(units, log):
      units = order_units(units)   # 範例搬走後依賴關係可能變了（原本的循環可能解開），重排一次
  else:   # 修改模式照規格順序做；範例用到後面才要修改的元件時，在前面那個元件底下永遠是舊版，搬過去驗證
    relocate_late_examples(units, log)
  ctx = {"source": existing_src}
  defs = find_definitions(ast.parse(existing_src)) if modify else {}
  src_lines = existing_src.splitlines(keepends=True) if modify else []
  for u in units:
    u.task = task
    u.known = known
    if modify:
      d = defs.get(u.name)
      if d is not None:
        u.existing = "".join(src_lines[d.start - 1:d.end])
      u.assemble = lambda code, u=u: apply_unit(ctx["source"], u.name, code)
    log(f"   · {u.name}：{len(u.examples)} 個範例" + ("（修改既有）" if u.existing else ""))

  done: dict[str, str] = {}
  if not modify:
    names = frozenset(u.name for u in units)
    for u in units:
      u.others = names - {u.name}
  lost_names = [l.name for l in lost]
  for u in units:
    used_lost = [n for n in lost_names if re.search(
        r"(?<!\w)" + re.escape(n) + r"(?!\w)", " ".join([u.signature, *(e.snippet for e in u.examples)]))]
    if used_lost:
      u.note = f"依賴的 {', '.join(used_lost)} 沒有被實作（規格沒有產出它的範例），無法驗證"
      u.passed_all = False
      log(f"   ❌ {u.name}：{u.note}")
      continue
    if not modify and u.deps:
      missing_deps = [d for d in u.deps if d not in done]
      if missing_deps:
        u.note = f"依賴的 {', '.join(missing_deps)} 沒有產出程式碼，無法驗證"
        log(f"   ❌ {u.name}：{u.note}")
        u.passed_all = False
        continue
      u.context = "\n\n".join(done[d].rstrip() for d in u.deps if d in done)
      u.context_iface = _interface_of([x for x in units if x.name in u.deps])
      if u.context:
        log(f"   · {u.name} 會用到 {', '.join(d for d in u.deps if d in done)}，驗證時一起放進同一個檔案")
        u.assemble = lambda code, ctx_code=u.context: ctx_code + "\n\n" + code
    log(f"🛠 實作腦：{u.name}")
    find_refs(u, solutions, module, log)
    if not modify:
      find_base(u, bases, log)
    implement_unit(u, llm, log, lesson_store)
    if not modify and u.deps and u.code and not u.passed_all:
      dep_units = [x for x in units if x.name in u.deps and x.code]
      if joint_repair(u, dep_units, llm, log):
        for d in dep_units:
          done[d.name] = d.code
        u.context = "\n\n".join(done[d].rstrip() for d in u.deps if d in done)
        u.assemble = lambda code, ctx_code=u.context: ctx_code + "\n\n" + code
      else:
        exclude_deferred(u, log)
    add_extra_tests(u, llm, log, lesson_store)
    if ENABLE_REVIEW:
      log(f"🔍 審查腦：{u.name}")
      add_extra_tests(u, llm, log, lesson_store, review=True)
    lint_fix(u, llm, log)
    u.examples = dedupe_examples(u.examples)
    if u.code:
      done[u.name] = u.code
    if modify and u.code and u.passed_all:   # 後面的元件要在已改好的檔案上驗證
      try:
        ctx["source"] = apply_unit(ctx["source"], u.name, u.code)
      except Exception as e:
        u.passed_all = False
        u.note = f"換進原檔失敗：{e}"

  os.makedirs(test_dir, exist_ok=True)
  if modify:
    res = _finish_modify(units, ctx["source"], existing_src, existing_path, module,
                         code_dir, test_dir, test_path, log)
    learn_solutions(solutions, units, module, task, res.get("ok") and not lost, log, store=False)
    return _with_lost(res, lost, log)

  final_check(units, log)
  os.makedirs(code_dir, exist_ok=True)
  code_path = os.path.join(code_dir, f"{module}.py")
  test_path = os.path.join(test_dir, f"test_{module}.py")
  with open(code_path, "w", encoding="utf-8") as f:
    f.write(build_module_source(units))
  with open(test_path, "w", encoding="utf-8") as f:
    f.write(build_test_source(module, units))

  log("🧪 程式執行測試")
  ok, output = _run_test_file(test_path, code_dir)
  learn_solutions(solutions, units, module, task, ok and not lost, log)
  return _with_lost({"ok": ok, "module_path": code_path, "test_path": test_path,
                     "output": output[-1500:], "units": _unit_summary(units)}, lost, log)


def _finish_modify(units, new_src, old_src, path, module, code_dir, test_dir, test_path, log) -> dict:
  """修改模式收尾：只套用驗證通過的元件；原本的測試若先前是綠的、改完變紅就整份還原"""
  applied = [u for u in units if u.code and u.passed_all]
  summary = _unit_summary(units)
  if not applied:
    return {"ok": False, "modified": False, "module_path": path, "units": summary,
            "error": "沒有任何元件通過驗證，原檔未更動", "output": ""}
  old_test = test_path if test_path and os.path.exists(test_path) else None
  base_ok = _run_test_file(old_test, code_dir)[0] if old_test else None

  with open(path, "w", encoding="utf-8") as f:
    f.write(new_src)
  gen_path = test_path or os.path.join(test_dir, f"test_{module}.py")
  if old_test:   # 不蓋掉使用者既有的測試檔，新測試另存
    gen_path = os.path.splitext(old_test)[0] + "_changes.py"
  with open(gen_path, "w", encoding="utf-8") as f:
    f.write(build_test_source(module, applied, star=True))

  log("🧪 程式執行測試")
  ok, output = _run_test_file(gen_path, code_dir)
  regression = False
  if old_test:
    old_ok, old_out = _run_test_file(old_test, code_dir)
    if base_ok and not old_ok:
      regression = True
      with open(path, "w", encoding="utf-8") as f:
        f.write(old_src)
      log("   ⚠ 改完後原本通過的測試變成失敗，已還原原檔")
      output = "原有測試被改壞了，已還原原檔：\n" + old_out
    ok = ok and old_ok
    if not regression:
      output = (output + "\n" + old_out).strip()
  return {"ok": ok and not regression, "modified": not regression, "regression": regression,
          "module_path": path, "test_path": gen_path, "output": output[-1500:], "units": summary}


# ───────────────────────── 直接用 Ollama 跑 ─────────────────────────
def make_ollama_llm(default_model: str = "qwen2.5-coder:7b-instruct", num_ctx: int = 8192):
  import requests

  def llm(prompt: str, temperature: float = 0.1, num_predict: int = 1024,
          model: str | None = None, **_) -> str:
    try:
      r = requests.post(
          "http://localhost:11434/api/generate",
          json={"model": model or default_model, "prompt": prompt, "stream": False,
                "options": {"temperature": temperature, "num_ctx": num_ctx,
                            "num_predict": num_predict}},
          timeout=300,
      )
      return r.json().get("response", "")
    except Exception as e:  # 連不到 Ollama 時回空字串，讓流程自然失敗
      print(f"   ✗ LLM 呼叫失敗: {e}")
      return ""

  return llm


class CodeAgent:
  """負責拆解程式任務、呼叫本地模型決策、執行檔案/終端機工具並驗證測試的 Agent 核心"""

  def __init__(
      self,
      knowledge_dir: str = "knowledge",
      cache_dir: str = ".agent_memory",
  ):
    print("【Agent 初始化】正在初始化程式碼檢索雷達...")
    # 初始化程式碼檢索器（RAG），用來搜尋專案既有知識與程式碼片段
    self.retriever = CodeRetriever(
        knowledge_dir=knowledge_dir,
        cache_dir=cache_dir,
    )
    self.retriever.initialize_memory()
    # 初始化經驗庫，用來記錄錯誤與沉澱可複用的踩坑解法
    self.lesson_store = LessonStore(cache_dir=cache_dir)
    # 解法庫：存下自己寫過、通過測試的元件，寫類似的東西時參考
    self.solutions = SolutionLibrary(cache_dir=cache_dir)
    # 底稿庫：code_library/ 裡你準備的程式（用同一個 embedding 模型，不另外佔顯存）
    self.bases = None
    if os.path.isdir(BASE_DIR):
      try:
        model = self.retriever.model
        self.bases = BaseLibrary(BASE_DIR, lambda texts: model.encode(texts, normalize_embeddings=True))
        print(f"📚 底稿庫：{len(self.bases.items)} 份（{BASE_DIR}/）")
      except Exception as e:
        print(f"⚠️ 底稿庫載入失敗（{e}），這次不使用")
        self.bases = None
    # 記錄最近一次 run() 的任務摘要，供後續跨輪任務接續參考
    self.last_run_summary: dict | None = None

  def call_llm(
      self,
      prompt: str,
      temperature: float = 0.1,
      num_predict: int | None = None,
      model: str | None = None,
  ) -> str:
    """呼叫本地 Ollama 模型（串流）。

    串流的好處：只要模型還在持續產生文字就不會被判逾時，真正卡住（連續 LLM_IDLE_TIMEOUT 秒
    沒有新字）或總時間過長才中止，且中止連線後 Ollama 會停止生成，不會繼續佔用電腦資源。"""
    payload = {
        "model": model or MODEL_NAME,
        "prompt": prompt,
        "stream": True,
        "options": {
            # 低 temperature 讓模型輸出格式與程式碼較穩定，減少亂發揮
            "temperature": temperature,
            # Ollama 預設 context 偏小，提示詞過長時會被默默截斷；明確放大
            "num_ctx": NUM_CTX,
            "num_predict": num_predict or NUM_PREDICT,
            # 遇到 OBSERVATION 立即停止，避免模型自己編造工具執行結果；
            # 空行後又開新的 THOUGHT 代表模型想連續做第二步，只取第一步即可
            "stop": ["\nOBSERVATION:", "OBSERVATION:", "\n\nTHOUGHT:"],
        },
    }
    deadline = time.monotonic() + LLM_TOTAL_TIMEOUT
    parts: list[str] = []
    try:
      with requests.post(
          OLLAMA_URL, json=payload, stream=True, timeout=(10, LLM_IDLE_TIMEOUT)
      ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
          if time.monotonic() > deadline:
            got = len("".join(parts))
            return f"LLM 呼叫失敗: 超過 {LLM_TOTAL_TIMEOUT} 秒仍未完成（已產生 {got} 字），已中止"
          if not line:
            continue
          chunk = json.loads(line)
          parts.append(chunk.get("response", ""))
          if chunk.get("done"):
            break
      return "".join(parts)
    except Exception as e:
      return f"LLM 呼叫失敗: {str(e)}"

  def _format_history_context(self, history_context: str) -> str:
    """整合外部傳入的對話/任務歷史，並補上上一輪程式任務狀態"""
    blocks = []
    cleaned_ctx = (history_context or "").strip()
    if cleaned_ctx:
      # 限制長度，避免歷史過長拖慢本地模型或稀釋當前任務焦點
      blocks.append(cleaned_ctx[:1400])

    if self.last_run_summary:
      last = self.last_run_summary
      status_str = "測試通過" if last.get("test_passed") else "未確認測試通過"
      blocks.append(
          "【上一輪程式任務紀錄】\n"
          f"- 任務：{last.get('goal', '')}\n"
          f"- 主程式檔：{last.get('target_file', '')} | 測試檔：{last.get('test_file', '')}\n"
          f"- 狀態：{status_str}"
      )

    if not blocks:
      return ""
    return "\n\n".join(blocks)



  def tool_search_code(self, query: str) -> str:
    """工具 1（SEARCH）：透過 RAG 搜尋專案中的相關知識與程式碼"""
    q = (query or "").strip()
    if not q or os.path.exists(q) or re.fullmatch(r"[\w./\\-]+\.\w{1,4}", q):
      return (
          "SEARCH 是用「描述想找的內容」的關鍵字去搜尋知識庫，不是用檔名。"
          "要看某個檔案的內容請用 `READ`（已讀過的檔案內容就在上面的檔案對照裡）。"
      )
    results = self.retriever.search(q, top_k=2, zone="code")
    print("[VECTOR_SEARCH]", repr(query[:30]), [(round(r["score"], 3), r["chunk"]["name"][:20]) for r in results], flush=True)
    output = ""
    for r in results:
      output += (
          f"檔案: {r['chunk']['file_path']} | 名稱: {r['chunk']['name']}\n"
      )
      output += f"```python\n{r['chunk']['code_snippet']}\n```\n\n"
      
    return output if output else "未找到相關程式碼。"


















  def _infer_target_file(self, goal: str, history_block: str = "") -> str:
    """推斷主程式檔名：若目標檔已存在則用原路徑；若為新建則導向 generated_py/"""
    matches = re.findall(r"\b(?!test_)[\w\-]+\.py\b", goal)
    chosen = ""
    for m in matches:
      if m not in {"code_parser.py", "retriever.py", "main.py", "lessons.py", "solutions.py"}:
        chosen = m
        break
    if not chosen and matches:
      chosen = matches[0]

    # 使用者未在當句寫出檔名時，從歷史脈絡或上一輪任務紀錄嘗試接續主程式檔名
    if not chosen:
      ctx_matches = re.findall(r"\b(?!test_)[\w\-]+\.py\b", history_block)
      for m in ctx_matches:
        if m not in {
            "code_parser.py",
            "retriever.py",
            "main.py",
            "lessons.py",
            "desktop_pet.py",
            "newspapers.py",
            "workspace_paths.py",
        }:
          chosen = m
          break

    if not chosen and self.last_run_summary and self.last_run_summary.get("target_file"):
      prev_target = self.last_run_summary["target_file"]
      prev_base = os.path.basename(prev_target)
      if prev_base not in {
          "generated_module.py",
          "code_parser.py",
          "retriever.py",
          "main.py",
          "lessons.py",
      }:
        chosen = prev_target

    if not chosen:
      chosen = "generated_module.py"

    return normalize_new_file_path(chosen)

  @staticmethod
  def _infer_test_file(goal: str, target_file: str) -> str:
    """推斷對應的單元測試檔名：若已存在則用原路徑；若為新建則導向 agent_tests/"""
    matches = re.findall(r"\b(test_[\w\-]+\.py)\b", goal)
    if matches:
      return normalize_new_file_path(matches[0])
    stem = os.path.splitext(os.path.basename(target_file))[0]
    return normalize_new_file_path(f"test_{stem}.py")





  def _run_pipeline_task(
      self, goal: str, target_file: str, test_file: str, target_exists: bool
  ) -> None:
    """用多腦管線寫程式（新建模組或修改既有檔案）：由程式串接多個單一任務的模型呼叫，驗證都交給程式執行"""
    mode = "修改既有檔案" if target_exists else "新建模組＋測試"
    print(f"\n🚀 【Agent 啟動】任務目標: {goal}\n🧩 走多腦管線（{mode}）\n")
    llm_errors: list[str] = []

    def llm(prompt: str, **kw) -> str:
      text = self.call_llm(prompt, **kw)
      if isinstance(text, str) and text.startswith("LLM 呼叫失敗"):
        llm_errors.append(text)
        record_failure(f"模型呼叫失敗（Ollama 是否已啟動？）：{text[:200]}")
        return ""
      return text

    # 專案根目錄既有的檔名（含核心檔案）不能被同名模組蓋過，否則測試會 import 到錯的檔
    taken = {f[:-3] for f in os.listdir(".") if f.endswith(".py")}
    taken |= {f[:-3] for f in PROTECTED_CORE_FILES if f.endswith(".py")}
    try:
      result = run_pipeline(
          goal, llm, log=print, lesson_store=self.lesson_store if USE_LESSONS else None, avoid_names=taken,
          existing_path=target_file if target_exists else None, test_path=test_file,
          solutions=getattr(self, "solutions", None), bases=getattr(self, "bases", None),
      )
    except Exception as e:   # 程式本身出錯：也要留下記錄，再照常往外丟
      import traceback
      record_failure(f"💥 管線執行時發生例外：{type(e).__name__}: {e}", traceback.format_exc(), 3000)
      _flush_failures({"ok": False, "units": [], "error": "管線執行時發生例外"})
      raise
    if not result.get("ok") and llm_errors:
      print(f"⚠️ 模型呼叫失敗（Ollama 是否已啟動？）：{llm_errors[-1]}")
    if result.get("error"):
      print(f"❌ {result['error']}")
    for u in result.get("units", []):
      flag = "✅" if u["passed_all"] else "❌"
      note = f"（{u['note']}）" if u["note"] else ""
      print(f"  {flag} {u['name']}：{u['examples']} 個範例{note}")
      for sn, ex, act in u.get("failing", []):
        print(f"      ✗ {sn}\n        期望 {ex}，實際 {act}")
    if result.get("output"):
      print("\n測試輸出：\n" + result["output"])
    if self.lesson_store is not None and not USE_LESSONS:
      print("📚 lessons：已關閉（USE_LESSONS = False）")
    elif self.lesson_store is not None:
      ls = self.lesson_store.lessons
      retired = sum(1 for x in ls if x.get("retired"))
      usable = sum(1 for x in ls if x.get("verified") and not x.get("retired"))
      print(f"📚 lessons：共 {len(ls)} 條（可用 {usable}、已淘汰 {retired}）")
    lib = getattr(self, "solutions", None)
    if lib is not None:
      print(f"📗 解法庫：可用 {len(lib.active())} 條" + ("" if lib.use else "（這次只存不用）"))
    print("\n🏁 完成" if result.get("ok") else "\n🏁 結束（測試未全過）")
    self.last_run_summary = {
        "goal": goal,
        "target_file": result.get("module_path") or (target_file if target_exists else ""),
        "test_file": result.get("test_path", ""),
        "test_passed": bool(result.get("ok")),
    }

  def run(self, goal: str, max_steps: int = 10, history_context: str = ""):
    """執行單一程式任務：新建模組或修改既有檔案都交給多腦管線（max_steps 僅為相容舊呼叫保留）"""
    history_block = self._format_history_context(history_context)
    inferred_target = self._infer_target_file(goal, history_block=history_block)
    # 題目沒寫檔名、但說了「寫 X 模組」：這是一個新模組，不要接續上一輪的檔案（否則會把它塞進前一個程式裡）
    named_module = module_from_task(goal)
    if named_module and not re.search(r"\b(?!test_)[\w\-]+\.py\b", goal):
      inferred_target = normalize_new_file_path(f"{named_module}.py")
    inferred_test = self._infer_test_file(goal, inferred_target)
    target_exists = os.path.exists(inferred_target)

    # 受保護的核心檔案不讓模型改寫（除非任務明確點名那個檔案）
    base = os.path.basename(inferred_target)
    if base in PROTECTED_CORE_FILES and base not in goal:
      print(f"🛑 `{base}` 是受保護的核心檔案，任務沒有明確點名它，不會修改。")
      self.last_run_summary = {"goal": goal, "target_file": inferred_target,
                               "test_file": inferred_test, "test_passed": False}
      return
    self._run_pipeline_task(goal, inferred_target, inferred_test, target_exists)


if __name__ == "__main__":
  agent = CodeAgent(knowledge_dir="knowledge", cache_dir=".agent_memory")
  print("CodeAgent 初始化完成。")