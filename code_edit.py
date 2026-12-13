"""函式級修改：讓模型只重寫一個函式/方法，由程式用 ast 定位並換回原檔，其餘內容原封不動。"""

import ast
import re
import textwrap
from dataclasses import dataclass


_DEF_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_HEADER_RE = re.compile(
    r"^\s*(?:FUNC\s*[:：]|FUNCTION\s*[:：]|函式\s*[:：]|名稱\s*[:：])?\s*`?"
    r"([A-Za-z_][\w.]*)`?\s*$",
    re.IGNORECASE,
)
_FIRST_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)", re.MULTILINE)
_FENCE_RE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)\n?```", re.DOTALL | re.IGNORECASE)


def is_valid_filepath(candidate: str) -> bool:
  """合法相對/檔名路徑不應含空白、換行或 Python 關鍵字"""
  p = candidate.strip().strip("`")
  if not p or any(ch.isspace() for ch in p):
    return False
  if p in {"class", "def", "async", "import", "from", "return", "if", "for"}:
    return False
  return bool(re.fullmatch(r"[\w./\\-]+", p))


class EditError(Exception):
  """EDIT 套用失敗（訊息會原樣回報給模型）"""


@dataclass
class Definition:
  qualname: str
  name: str
  start: int  # 1-based，含裝飾器
  def_line: int  # 1-based，def/class 那一行
  end: int  # 1-based，含
  indent: int
  node: ast.AST


def find_definitions(tree: ast.Module) -> dict[str, Definition]:
  """找出模組層與類別內（不含函式內部）的函式、方法、類別，key 為 `Class.method` 形式"""
  defs: dict[str, Definition] = {}

  def visit(body, prefix):
    for node in body:
      if isinstance(node, _DEF_TYPES):
        q = prefix + node.name
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])
        defs[q] = Definition(
            q, node.name, start, node.lineno, node.end_lineno, node.col_offset, node
        )
        if isinstance(node, ast.ClassDef):
          visit(node.body, q + ".")

  visit(tree.body, "")
  return defs


def parse_edit_arg(arg: str):
  """解析 EDIT 參數 → (檔名, 目標名稱或 None, 程式碼)；格式不符回傳 None

  格式：第 1 行檔名；可選第 2 行函式名（方法寫成 類別.方法）；其後為 ```python ... ``` 程式碼。
  """
  text = (arg or "").strip()
  if not text:
    return None
  lines = text.splitlines()
  # 模型常把「檔名; 函式名; ```python」擠在同一行，這裡拆開
  if re.search(r"[;|]", lines[0]):
    parts = [x.strip() for x in re.split(r"\s*[;|]\s*", lines[0], maxsplit=2)]
    lines = [parts[0]] + [x for x in parts[1:] if x] + lines[1:]
  path = lines[0].strip().strip("`")
  if not is_valid_filepath(path) or len(lines) < 2:
    return None
  rest = lines[1:]
  qualname = None
  if rest and not rest[0].lstrip().startswith("```"):
    m = _HEADER_RE.match(rest[0])
    if m:
      qualname = m.group(1)
      rest = rest[1:]
  body = "\n".join(rest)
  blocks = _FENCE_RE.findall(body)
  if blocks:
    # 模型有時一次貼好幾段程式碼：優先取名稱和目標相符的那一段，否則取第一段
    code = blocks[0]
    if qualname and len(blocks) > 1:
      want = qualname.split(".")[-1]
      for b in blocks:
        m = _FIRST_DEF_RE.search(b)
        if m and m.group(1) == want:
          code = b
          break
  else:
    code = "\n".join(ln for ln in rest if ln.strip() != "```")
  code = code.strip("\n")
  if not code.strip():
    return None
  return path, qualname, code


def _resolve(defs: dict[str, Definition], qualname: str):
  """依名稱找到既有定義；bare name 若只對應一個方法也可命中。回傳 Definition 或 None"""
  if qualname in defs:
    return defs[qualname]
  if "." not in qualname:
    hits = [d for q, d in defs.items() if d.name == qualname]
    if len(hits) == 1:
      return hits[0]
    if len(hits) > 1:
      names = "、".join(sorted(d.qualname for d in hits))
      raise EditError(f"名稱 `{qualname}` 對應多個定義（{names}），請寫成 類別.方法 的完整名稱")
  return None


def _normalize_new_code(code: str):
  text = textwrap.dedent(code).strip("\n") + "\n"
  try:
    tree = ast.parse(text)
  except SyntaxError as e:
    raise EditError(f"你提供的新定義本身有語法錯誤（第 {e.lineno} 行：{e.msg}），請修正後重送") from None
  if len(tree.body) != 1 or not isinstance(tree.body[0], _DEF_TYPES):
    raise EditError("EDIT 一次只能放「一個」完整的函式或類別定義（含 def 行），不要夾帶其他語句；多處修改請分次 EDIT")
  return text, tree.body[0]


_BLOCK_TYPES = (
    ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.If,
    ast.For, ast.While, ast.With, ast.Try,
)


def _indent_unit(tree: ast.AST):
  """推算程式碼用幾個空白一層縮排（找第一個有子區塊的節點）；找不到回傳 None"""
  for node in ast.walk(tree):
    if isinstance(node, _BLOCK_TYPES) and getattr(node, "body", None):
      step = node.body[0].col_offset - node.col_offset
      if step > 0:
        return step
  return None


def _match_indent_unit(new_text: str, new_tree: ast.AST, file_unit):
  """新定義的縮排單位和原檔不同（例如 4 格 vs 2 格）時，換算成原檔的單位，避免同檔風格混雜。

  多行字串內部的行不動，Tab 縮排不處理。換算後仍會再用 ast 驗證。"""
  new_unit = _indent_unit(new_tree)
  if not file_unit or not new_unit or file_unit == new_unit:
    return new_text
  if "\t" in new_text:
    return new_text
  protected = set()
  for node in ast.walk(new_tree):
    if isinstance(node, (ast.Constant, ast.JoinedStr)) and node.end_lineno > node.lineno:
      if isinstance(node, ast.JoinedStr) or isinstance(node.value, str):
        protected.update(range(node.lineno + 1, node.end_lineno + 1))
  out = []
  for no, ln in enumerate(new_text.splitlines(keepends=True), start=1):
    stripped = ln.lstrip(" ")
    n = len(ln) - len(stripped)
    if n and stripped.strip() and no not in protected:
      ln = " " * ((n // new_unit) * file_unit + n % new_unit) + stripped
    out.append(ln)
  converted = "".join(out)
  try:
    ast.parse(converted)
  except SyntaxError:
    return new_text
  return converted


def _indent(text: str, spaces: int) -> str:
  pad = " " * spaces
  return "".join((pad + ln if ln.strip() else ln) for ln in text.splitlines(keepends=True))


def _ensure_nl(s: str) -> str:
  return s if s.endswith("\n") else s + "\n"


def apply_edit(source: str, qualname: str | None, new_code: str) -> tuple[str, str]:
  """把 new_code 這一個定義換進 source。回傳 (新原始碼, 說明)；失敗拋 EditError，不會寫出壞檔"""
  try:
    tree = ast.parse(source)
  except SyntaxError as e:
    raise EditError(f"原檔目前就有語法錯誤（第 {e.lineno} 行：{e.msg}），請先用 WRITE 整檔修正") from None

  new_text, new_node = _normalize_new_code(new_code)
  if not any(ln.startswith("\t") for ln in source.splitlines()):
    new_text = _match_indent_unit(new_text, ast.parse(new_text), _indent_unit(tree))
    new_node = ast.parse(new_text).body[0]
  qualname = (qualname or new_node.name).strip(".")
  if qualname.split(".")[-1] != new_node.name:
    raise EditError(
        f"目標名稱 `{qualname}` 與新定義名稱 `{new_node.name}` 不一致；EDIT 不支援改名，請讓兩者相同"
    )

  defs = find_definitions(tree)
  target = _resolve(defs, qualname)
  lines = source.splitlines(keepends=True)
  note_extra = ""

  if target is not None:
    new_block = new_text
    if getattr(target.node, "decorator_list", None) and not new_node.decorator_list:
      # 模型常漏掉 @staticmethod / @property 等，沿用原本的裝飾器
      deco = "".join(lines[target.start - 1 : target.def_line - 1])
      new_block = textwrap.dedent(deco) + new_text
      note_extra = "（已沿用原有裝飾器）"
    block = _indent(new_block, target.indent)
    out = lines[: target.start - 1] + [_ensure_nl(block)] + lines[target.end :]
    result = "".join(out)
    note = f"已替換 `{target.qualname}`（原第 {target.start}–{target.end} 行）{note_extra}，其餘內容未動"
  elif "." in qualname:
    cls_name = qualname.rsplit(".", 1)[0]
    cls = defs.get(cls_name)
    if cls is None or not isinstance(cls.node, ast.ClassDef):
      raise EditError(f"找不到類別 `{cls_name}`，無法新增 `{qualname}`")
    body_indent = cls.node.body[0].col_offset if cls.node.body else cls.indent + 4
    block = "\n" + _indent(new_text, body_indent)
    out = lines[: cls.end] + [_ensure_nl(block)] + lines[cls.end :]
    result = "".join(out)
    note = f"已在類別 `{cls_name}` 新增方法 `{new_node.name}`"
  else:
    main_if = None
    for node in tree.body:
      if (
          isinstance(node, ast.If)
          and isinstance(node.test, ast.Compare)
          and isinstance(node.test.left, ast.Name)
          and node.test.left.id == "__name__"
      ):
        main_if = node
        break
    if main_if is not None:
      at = main_if.lineno - 1
      block = "\n\n" + new_text + "\n\n"
      out = lines[:at] + [block] + lines[at:]
    else:
      out = lines + ["\n\n" if lines and lines[-1].endswith("\n") else "\n\n\n", new_text]
    result = "".join(out)
    note = f"原檔沒有 `{qualname}`，已新增為新的頂層定義"

  try:
    ast.parse(result)
  except SyntaxError as e:
    raise EditError(
        f"套用後檔案會有語法錯誤（第 {e.lineno} 行：{e.msg}），已取消這次修改；請檢查縮排與括號後重送"
    ) from None
  return result, note


_HAS_DEF_RE = re.compile(r"^\s*(?:async\s+def|def|class)\s", re.MULTILINE)


def parse_edit_multi(arg: str):
  """解析 EDIT 參數，允許一次放多段「函式名 + 程式碼區塊」→ (檔名, [(名稱或 None, 程式碼), ...])

  相容單段格式、`檔名; 函式名; ```python` 單行寫法；區塊外的說明文字會被忽略。"""
  text = (arg or "").strip()
  if not text:
    return None
  lines = text.splitlines()
  if re.search(r"[;|]", lines[0]):
    parts = [x.strip() for x in re.split(r"\s*[;|]\s*", lines[0], maxsplit=2)]
    lines = [parts[0]] + [x for x in parts[1:] if x] + lines[1:]
  path = lines[0].strip().strip("`")
  if not is_valid_filepath(path) or len(lines) < 2:
    return None

  segments, pending, in_fence, buf = [], None, False, []
  for ln in lines[1:]:
    stripped = ln.strip()
    if stripped.startswith("```"):
      if not in_fence:
        in_fence, buf = True, []
      else:
        in_fence = False
        code = "\n".join(buf).strip("\n")
        if code.strip():
          segments.append((pending, code))
        pending = None
      continue
    if in_fence:
      buf.append(ln)
      continue
    m = _HEADER_RE.match(ln) if stripped else None
    if m:
      pending = m.group(1)
  if in_fence and "\n".join(buf).strip():
    segments.append((pending, "\n".join(buf).strip("\n")))

  if not segments:
    single = parse_edit_arg(arg)
    if not single:
      return None
    return single[0], [(single[1], single[2])]
  return path, segments


def apply_edits(source: str, segments) -> tuple[str, str]:
  """依序套用多段修改（全部成功才回傳；任何一段失敗就整批取消）。沒有 def/class 的區塊視為範例而略過"""
  usable = [(q, c) for q, c in segments if _HAS_DEF_RE.search(c)]
  if not usable:
    raise EditError("沒有找到完整的函式或類別定義（需要含 def 或 class 那一行）")
  notes = []
  for qual, code in usable:
    try:
      source, note = apply_edit(source, qual, code)
    except EditError as e:
      label = qual or "（未標名稱）"
      raise EditError(f"第 {len(notes) + 1} 段 `{label}`：{e}") from None
    notes.append(note)
  return source, "；".join(notes)