import ast
import re

VALID_ACTIONS = {"SEARCH", "READ", "WRITE", "RUN", "FINISH"}


def has_return_stmt(node: ast.AST) -> bool:
  """通用檢查：函式本體是否包含明確的 return 敘述"""
  for child in ast.walk(node):
    if isinstance(child, ast.Return) and child.value is not None:
      return True
  return False


def extract_signatures(content: str, max_items: int = 12) -> list[str]:
  """從已讀檔案擷取類別與函式簽章，並標註函式是否有回傳值"""
  lines = content.splitlines()
  return_info: dict[int, bool] = {}
  try:
    tree = ast.parse(content)
    for node in ast.walk(tree):
      if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return_info[node.lineno] = has_return_stmt(node)
  except SyntaxError:
    pass

  sigs = []
  for idx, line in enumerate(lines, start=1):
    stripped = line.lstrip()
    if stripped.startswith(("class ", "def ", "async def ")):
      indent = len(line) - len(stripped)
      prefix = "  " if indent > 0 else ""
      sig = f"{prefix}{stripped.rstrip(':')}"
      if stripped.startswith(("def ", "async def ")) and idx in return_info:
        sig += " [有回傳值]" if return_info[idx] else " [無回傳值]"
      sigs.append(sig)
      if len(sigs) >= max_items:
        break
  return sigs


def extract_imports(content: str) -> list[str]:
  """擷取頂層或模組中的 import 敘述"""
  imports = []
  for line in content.splitlines():
    stripped = line.strip()
    if stripped.startswith(("import ", "from ")):
      imports.append(stripped)
  return imports


def extract_dict_keys(content: str) -> list[str]:
  """擷取程式碼中出現的字串字典鍵名"""
  keys = re.findall(r"""["']([A-Za-z_][A-Za-z0-9_]*)["']\s*:""", content)
  seen = []
  for k in keys:
    if k not in seen:
      seen.append(k)
  return seen


def check_structural_drift(baseline_code: str, new_code: str) -> str:
  """比對改寫前後是否漏掉既有 import 或字典鍵名"""
  warnings = []

  old_imports = extract_imports(baseline_code)
  missing_imports = [imp for imp in old_imports if imp not in new_code]
  if missing_imports:
    warnings.append(
        "缺少原本的匯入敘述：" + ", ".join(f"`{x}`" for x in missing_imports[:6])
    )

  old_keys = extract_dict_keys(baseline_code)
  missing_keys = [
      k
      for k in old_keys
      if not re.search(rf"""["']{re.escape(k)}["']\s*:""", new_code)
  ]
  if missing_keys:
    warnings.append(
        "缺少原本的字典欄位：" + ", ".join(f"'{k}'" for k in missing_keys[:8])
    )

  if not warnings:
    return ""
  return (
      "\n[結構對照提醒] 偵測到寫入內容可能遺漏既有結構（"
      + "；".join(warnings)
      + "）。若非刻意移除，請在下一步補回。"
  )


def clean_code_content(content: str) -> str:
  """清理 Markdown 圍欄、尾端說明文字與字面換行，避免寫出無效語法"""
  text = content.strip()

  fenced_matches = re.findall(
      r"```(?:python|py)?\s*\n(.*?)\n```", text, flags=re.DOTALL | re.IGNORECASE
  )
  if fenced_matches:
    text = max(fenced_matches, key=lambda s: len(s.strip())).strip()
  else:
    if text.startswith("```python"):
      text = text[9:]
    elif text.startswith("```py"):
      text = text[5:]
    elif text.startswith("```"):
      text = text[3:]

    if text.endswith("```"):
      text = text[:-3]

    lines = [
        line for line in text.splitlines() if line.strip() != "```"
    ]
    text = "\n".join(lines).strip()

  if "\n" not in text and "\\n" in text:
    text = text.replace("\\n", "\n")

  return text


def clean_run_command(cmd: str) -> str:
  """清理 RUN 指令可能夾帶的 Markdown 圍欄或反引號"""
  text = cmd.strip()
  text = re.sub(
      r"^```(?:bash|sh|powershell|cmd|python|py)?\s*\n?",
      "",
      text,
      flags=re.IGNORECASE,
  )
  text = re.sub(r"\n?```\s*$", "", text)
  lines = [
      ln.strip()
      for ln in text.splitlines()
      if ln.strip() and ln.strip() != "```"
  ]
  cleaned = lines[-1] if lines else ""
  if cleaned.startswith("`") and cleaned.endswith("`") and len(cleaned) >= 2:
    cleaned = cleaned[1:-1].strip()
  return cleaned


def is_valid_filepath(candidate: str) -> bool:
  """通用檢查：合法相對/檔名路徑不應含空白、換行或 Python 關鍵字"""
  p = candidate.strip().strip("`")
  if not p or any(ch.isspace() for ch in p):
    return False
  if p in {"class", "def", "async", "import", "from", "return", "if", "for"}:
    return False
  return bool(re.fullmatch(r"[\w./\\-]+", p))


def parse_write_arg(arg: str) -> tuple[str, str] | None:
  """解析 WRITE 參數：優先支援首行為檔名、後續為多行程式碼，亦相容同一行含圍欄或 `檔名 | 程式碼`"""
  text = arg.strip()
  if not text:
    return None

  lines = text.splitlines()
  first_line_raw = lines[0].strip()

  inline_fence = re.match(
      r"^`?([\w./\\-]+)`?\s+(```(?:python|py)?\b.*)$",
      first_line_raw,
      flags=re.DOTALL | re.IGNORECASE,
  )
  if inline_fence:
    fpath = inline_fence.group(1).strip().strip("`")
    rest_lines = [inline_fence.group(2)] + lines[1:]
    code = "\n".join(rest_lines).strip()
    if is_valid_filepath(fpath) and code:
      return fpath, code

  if len(lines) >= 2:
    first_line = first_line_raw.strip("`")
    rest_code = "\n".join(lines[1:]).strip()
    if is_valid_filepath(first_line) and rest_code:
      return first_line, rest_code

  if "|" in text:
    left, right = text.split("|", 1)
    filepath = left.strip().strip("`")
    code = right.strip()
    if is_valid_filepath(filepath) and code:
      return filepath, code

  return None


def parse_agent_response(response: str) -> tuple[str | None, str]:
  """從 LLM 原始回應擷取第一個 ACTION 與對應 ARG（遇到第二個 ACTION: 即停止）"""
  action = None
  inline_arg = ""
  arg_lines = []
  collecting_arg = False
  in_code_fence = False

  for line in response.splitlines():
    stripped = line.lstrip()

    if stripped.startswith("```"):
      in_code_fence = not in_code_fence
      if collecting_arg:
        arg_lines.append(line)
      continue

    if not in_code_fence and (
        stripped.startswith(("ACTION:", "THOUGHT:", "OBSERVATION:"))
        or stripped.upper() in VALID_ACTIONS
    ):
      if stripped.startswith("ACTION:"):
        if action is not None:
          break
        raw_action = stripped.replace("ACTION:", "", 1).strip()
        parts = raw_action.split(None, 1)
        action = parts[0].upper() if parts else ""
        if len(parts) == 2 and action in VALID_ACTIONS:
          inline_arg = parts[1].strip()
      collecting_arg = False
      continue

    if stripped.startswith("ARG:") and action is not None:
      collecting_arg = True
      arg_lines.append(stripped.replace("ARG:", "", 1).strip())
    elif collecting_arg:
      arg_lines.append(line)

  arg = "\n".join(arg_lines).strip() or inline_arg
  return action, arg