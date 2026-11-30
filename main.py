import json
import os
import re
import shlex
import subprocess
import sys
from agent_parser import (
    check_structural_drift,
    clean_code_content,
    clean_run_command,
    extract_dict_keys,
    extract_signatures,
    parse_agent_response,
    parse_write_arg,
)
from lessons import LessonStore
from retriever import CodeRetriever
import requests
from workspace_paths import (
    build_subprocess_env,
    normalize_new_file_path,
    resolve_run_args,
)

# 本地 Ollama 服務位址與使用的模型名稱
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5-coder:7b-instruct"

# 預設保護的核心檔案清單：在純測試驗證任務時，避免模型直接覆寫這些既有檔案
PROTECTED_CORE_FILES = {
    "code_parser.py",
    "retriever.py",
    "main.py",
    "lessons.py",
}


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
    # 記錄最近一次 run() 的任務摘要，供後續跨輪任務接續參考
    self.last_run_summary: dict | None = None

  def call_llm(self, prompt: str) -> str:
    """呼叫本地 Ollama 模型取得單步決策或拆解結果"""
    payload = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {
            # 低 temperature 讓模型輸出格式與程式碼較穩定，減少亂發揮
            "temperature": 0.1,
            # 遇到 OBSERVATION 立即停止，避免模型自己編造工具執行結果
            "stop": ["\nOBSERVATION:", "OBSERVATION:"],
        },
    }
    try:
      response = requests.post(OLLAMA_URL, json=payload, timeout=90)
      response.raise_for_status()
      res_json = response.json()
      return res_json.get("response", "")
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

  def _decompose_subtasks(
      self,
      goal: str,
      target_file: str,
      test_file: str,
      target_exists: bool,
      history_block: str = "",
  ) -> list[str]:
    """開跑前前置拆解：依目標檔是否存在，將任務拆成可驗收的有序子任務"""
    existing_preview = ""
    if target_exists:
      # 若目標檔已存在，先偷看前段內容讓拆解器知道現況
      raw_target = self.tool_read_file(target_file)
      if not raw_target.startswith("讀取檔案失敗:"):
        trimmed = raw_target.strip()
        if len(trimmed) > 600:
          trimmed = trimmed[:600] + "\n# ... (已截斷)"
        existing_preview = (
            f"\n既有目標檔 `{target_file}` 目前內容參考：\n```python\n{trimmed}\n```\n"
        )

    if target_exists:
      mode_hint = (
          f"目標檔 `{target_file}` 已存在，請拆成 3 到 4 條具體子任務：\n"
          f"1. 讀取並確認 `{target_file}` 的現有結構與介面。\n"
          f"2. 修改 `{target_file}` 完成任務要求的功能（保留既有可用實作）。\n"
          f"3. 撰寫 `{test_file}`，用 `unittest` 驗證新增或修改的行為（結尾含 `unittest.main()`）。\n"
          f"4. 執行 `python {test_file}` 確認全部測試通過後再 FINISH。"
      )
    else:
      mode_hint = (
          f"目標檔 `{target_file}` 尚未建立（從零實作），請拆成 3 條具體子任務：\n"
          f"1. 建立並撰寫 `{target_file}`，完成任務要求的核心功能與清晰介面。\n"
          f"2. 建立並撰寫 `{test_file}`，用 `unittest` 測試正常與邊界案例（結尾含 `unittest.main()`）。\n"
          f"3. 執行 `python {test_file}` 確認全部測試通過後再 FINISH。"
      )

    history_section = (
        f"\n【對話與任務歷史脈絡】\n{history_block}\n" if history_block else ""
    )

    decompose_prompt = f"""你是任務拆解器。請根據使用者的任務目標，輸出按順序執行的具體子任務清單。
規則：
1. 只輸出編號清單（1. ...、2. ...），不要寫程式碼、不要寫 ACTION:、不要加多餘開場或結尾。
2. 每條子任務必須明確指出「要操作的檔名、要實作或驗證的具體行為」，並保留原本任務指定的條件，不可隨意刪除需求。
3. 若任務只是一句簡短功能描述，請將實作與驗證條件具體化，使後續工程 Agent 能直接執行。
4. 若歷史脈絡顯示使用者正在接續前一次對話或修正先前產出，請自然銜接對應的檔案與需求。

{mode_hint}
{history_section}
{existing_preview}
使用者任務目標：{goal}
"""
    raw = self.call_llm(decompose_prompt)
    if not raw or raw.startswith("LLM 呼叫失敗:"):
      return self._fallback_subtasks(goal, target_file, test_file, target_exists)

    subtasks = []
    for line in raw.splitlines():
      s = line.strip()
      if not s or s.startswith("```"):
        continue
      # 擷取「1. ...」、「2) ...」或「- ...」開頭的子任務項目
      m = re.match(r"^(?:\d+[\.\)、:]|[-*])\s*(.+)$", s)
      if m:
        item = m.group(1).strip().strip("`")
        if len(item) >= 4 and not item.upper().startswith(
            ("THOUGHT:", "ACTION:", "ARG:")
        ):
          subtasks.append(item)

    if 2 <= len(subtasks) <= 6:
      return subtasks
    return self._fallback_subtasks(goal, target_file, test_file, target_exists)

  @staticmethod
  def _fallback_subtasks(
      goal: str, target_file: str, test_file: str, target_exists: bool
  ) -> list[str]:
    """當模型拆解輸出不符合格式時的保底子任務清單"""
    if target_exists:
      return [
          f"讀取 {target_file} 確認現有類別與函式結構。",
          f"修改 {target_file} 以達成需求：{goal}",
          f"撰寫 {test_file} 使用 unittest 驗證 {target_file} 的功能（含 unittest.main() 進入點）。",
          f"執行 python {test_file} 確認全部測試通過後再 FINISH。",
      ]
    return [
        f"建立並撰寫 {target_file} 以達成需求：{goal}",
        f"建立並撰寫 {test_file} 使用 unittest 驗證 {target_file} 的功能（含 unittest.main() 進入點）。",
        f"執行 python {test_file} 確認全部測試通過後再 FINISH。",
    ]

  def tool_search_code(self, query: str) -> str:
    """工具 1（SEARCH）：透過 RAG 搜尋專案中的相關知識與程式碼"""
    results = self.retriever.search(query, top_k=2)
    output = ""
    for r in results:
      output += (
          f"檔案: {r['chunk']['file_path']} | 名稱: {r['chunk']['name']}\n"
      )
      output += f"```python\n{r['chunk']['code_snippet']}\n```\n\n"
    return output if output else "未找到相關程式碼。"

  def tool_read_file(self, filepath: str) -> str:
    """工具 2（READ）：讀取指定檔案內容"""
    try:
      with open(filepath, "r", encoding="utf-8") as f:
        return f.read()
    except Exception as e:
      return f"讀取檔案失敗: {str(e)}"

  def tool_write_file(self, filepath: str, content: str) -> str:
    """工具 3（WRITE）：清理圍欄後寫入或覆寫指定檔案（必要時自動建立目錄）"""
    try:
      parent_dir = os.path.dirname(os.path.normpath(filepath))
      if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
      cleaned = clean_code_content(content)
      with open(filepath, "w", encoding="utf-8") as f:
        f.write(cleaned)
      return f"成功寫入檔案: {filepath}"
    except Exception as e:
      return f"寫入檔案失敗: {str(e)}"

  def _exec_subprocess(self, args: list[str]) -> str:
    """實際執行子行程，合併 stdout / stderr 並設定逾時保護"""
    result = subprocess.run(
        args,
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        env=build_subprocess_env(),
    )
    output = result.stdout
    if result.stderr:
      output += f"\n[Errors/Warnings]:\n{result.stderr}"
    return output if output.strip() else "指令執行成功，無輸出訊息。"

  def tool_run_terminal(self, command: str) -> str:
    """工具 4（RUN）：安全執行終端機指令（不使用 shell=True）"""
    command = clean_run_command(command)
    if not command:
      return "指令為空，未執行。"

    try:
      args = shlex.split(command, posix=False)
      # 確保 python / python3 指向目前正在執行的 Python 直譯器環境
      if args and args[0].lower() in ("python", "python3"):
        args[0] = sys.executable
      args = resolve_run_args(args)

      return self._exec_subprocess(args)
    except subprocess.TimeoutExpired:
      return "執行終端機指令逾時（超過 15 秒已中止）。"
    except OSError as e:
      # Windows 某些環境直接執行 .py 可能觸發 WinError 193，改用 sys.executable 帶檔名重試
      args = resolve_run_args(shlex.split(command, posix=False))
      if (
          getattr(e, "winerror", None) == 193
          and len(args) == 1
          and args[0].lower().endswith(".py")
      ):
        try:
          return self._exec_subprocess([sys.executable, args[0]])
        except Exception as retry_err:
          return f"執行終端機指令失敗: {str(retry_err)}"
      return f"執行終端機指令失敗: {str(e)}"
    except Exception as e:
      return f"執行終端機指令失敗: {str(e)}"

  @staticmethod
  def _looks_like_test_runner_cmd(cmd: str) -> bool:
    """判斷指令是否屬於執行測試的命令"""
    low = cmd.lower()
    return (
        "unittest" in low
        or "pytest" in low
        or bool(re.search(r"\btest_[\w\-]+\.py\b", low))
    )

  @staticmethod
  def _has_test_execution_evidence(observation: str) -> bool:
    """判斷終端機輸出是否真的有跑出測試案例結果（避免假通過或空跑）"""
    return bool(
        re.search(
            r"\bRan \d+ tests?\b|\bOK\b|\bpassed\b|\bcollected \d+ items?\b",
            observation,
        )
    )

  @staticmethod
  def _parse_json_obj(raw: str) -> dict | None:
    """解析模型輸出的 JSON 物件，容錯處理 ```json 圍欄"""
    text = raw.strip()
    if text.startswith("```json"):
      text = text[7:]
    elif text.startswith("```"):
      text = text[3:]
    if text.endswith("```"):
      text = text[:-3]
    text = text.strip()
    try:
      parsed = json.loads(text)
      return parsed if isinstance(parsed, dict) else None
    except Exception:
      return None

  def _extract_and_save_lesson(
      self, pending_fix: dict, pass_output: str
  ) -> None:
    """將「報錯 -> 改檔 -> 執行通過」的完整除錯歷程沉澱進 lesson_store"""
    extract_prompt = f"""
請根據以下「除錯修正歷程」，萃取出一條可泛化的踩坑經驗，只輸出純 JSON（不要多餘解釋）：
{{"pitfall": "一句話說明容易踩的坑或誤用方式", "solution": "一句話說明正確做法"}}

錯誤類型: {pending_fix["error_type"]}
錯誤訊息片段:
{pending_fix["error_excerpt"][:500]}

修正寫入片段:
{pending_fix["last_written"][:500]}

後續執行通過輸出:
{pass_output[:400]}
"""
    raw = self.call_llm(extract_prompt)
    parsed = self._parse_json_obj(raw)
    if parsed:
      pitfall = str(parsed.get("pitfall", "")).strip()
      solution = str(parsed.get("solution", "")).strip()
      if pitfall and solution:
        self.lesson_store.resolve_lesson({
            "targets": pending_fix.get("targets", []),
            "error_type": pending_fix.get("error_type", "RuntimeError"),
            "pitfall": pitfall,
            "solution": solution,
        })
        print(
            f"💾 【經驗沉澱】已更新 {self.lesson_store.filepath}："
            f" [{pitfall}]"
        )

  def _summarize_and_save_run_pass(
      self, command: str, pass_output: str, targets: list[str]
  ) -> None:
    """當 RUN 正常通過時，總結這類驗證經驗存入 lesson_store"""
    summary_prompt = f"""
請根據以下「指令執行通過結果」，總結出一條可複用的經驗，只輸出純 JSON（不要多餘解釋）：
{{"pitfall": "一句話說明這類執行或測試容易忽略的重點", "solution": "一句話說明本次通過的驗證方式"}}

執行指令: {command}
通過輸出片段:
{pass_output[:400]}
"""
    raw = self.call_llm(summary_prompt)
    parsed = self._parse_json_obj(raw)
    if parsed:
      pitfall = str(parsed.get("pitfall", "")).strip()
      solution = str(parsed.get("solution", "")).strip()
      if pitfall and solution:
        self.lesson_store.add_lesson({
            "targets": targets,
            "error_type": "RunSummary",
            "pitfall": pitfall,
            "solution": solution,
        })
        print(
            f"💾 【RUN 總結入庫】已更新 {self.lesson_store.filepath}："
            f" [{solution}]"
        )

  @staticmethod
  def _is_test_focused_goal(goal: str) -> bool:
    """判斷任務目標是否主要聚焦在補測試或驗證既有程式"""
    goal_lower = goal.lower()
    keywords = ("測試", "驗證", "單元測試", "unittest", "pytest", "test")
    return any(k in goal_lower for k in keywords)

  @staticmethod
  def _wants_code_edit(goal: str) -> bool:
    """判斷任務目標是否包含建立或修改程式碼的意圖"""
    return any(
        k in goal
        for k in ("修改", "新增", "更新", "實作", "擴充", "撰寫", "建立", "寫一個", "寫出")
    )

  def _infer_target_file(self, goal: str, history_block: str = "") -> str:
    """推斷主程式檔名：若目標檔已存在則用原路徑；若為新建則導向 generated_py/"""
    matches = re.findall(r"\b(?!test_)[\w\-]+\.py\b", goal)
    chosen = ""
    for m in matches:
      if m not in {"code_parser.py", "retriever.py", "main.py", "lessons.py"}:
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

  @staticmethod
  def _summarize_issue(observation: str) -> str:
    """把冗長的錯誤或測試失敗輸出濃縮成簡短卡點"""
    lines = [ln.strip() for ln in observation.splitlines() if ln.strip()]
    key_lines = [
        ln
        for ln in lines
        if any(
            k in ln
            for k in (
                "FAIL:",
                "AssertionError",
                "Error:",
                "not found in",
                "ModuleNotFoundError",
                "SyntaxError",
            )
        )
    ]
    picked = key_lines[-2:] if key_lines else lines[-2:]
    summary = " | ".join(picked)
    return re.sub(r"\s+", " ", summary)[:220]

  @staticmethod
  def _build_code_snapshot(
      target_file: str | None,
      test_file: str,
      last_written_by_file: dict,
      read_content_by_file: dict,
  ) -> str:
    """組出主程式與測試檔的精簡對照，提醒模型改檔時保留正確結構"""
    lines = ["【目前檔案對照】"]
    for fname in [target_file, test_file]:
      if not fname:
        continue
      code = last_written_by_file.get(fname) or read_content_by_file.get(fname)
      if code:
        trimmed = code.strip()
        if len(trimmed) > 450:
          trimmed = trimmed[:450] + "\n# ... (已截斷)"
        lines.append(f"[{fname}]\n```python\n{trimmed}\n```")
    return "\n".join(lines) if len(lines) > 1 else ""

  @staticmethod
  def _advance_subtask_if_matched(wm: dict, event_kind: str) -> None:
    """根據實際發生的工具事件推進子任務進度，避免模型跳步"""
    subtasks = wm.get("subtasks") or []
    idx = wm.get("subtask_idx", 0)
    if not subtasks or idx >= len(subtasks):
      return

    current = subtasks[idx].lower()
    matched = False
    if event_kind == "READ" and any(k in current for k in ("讀取", "read", "查看", "確認")):
      matched = True
    elif event_kind == "WRITE_TARGET" and any(
        k in current
        for k in ("修改", "新增", "更新", "實作", "擴充", "建立", "撰寫", "write", "edit")
    ):
      matched = True
    elif event_kind == "WRITE_TEST" and any(
        k in current for k in ("測試", "test", "tempfile", "撰寫", "建立")
    ):
      matched = True
    elif event_kind == "TEST_PASSED" and any(
        k in current for k in ("執行", "run", "驗證", "通過", "finish", "測試")
    ):
      matched = True

    if matched:
      wm["subtask_idx"] = min(idx + 1, len(subtasks))

  def _build_stage_prompt(
      self,
      goal: str,
      wm: dict,
      sig_block: str,
      snapshot_block: str,
      lesson_block: str,
      last_obs_short: str,
      history_block: str = "",
  ) -> str:
    """依目前狀態機階段（READ_TARGET / EDIT_CODE / WRITE_TEST / RUN_AND_FIX）組出單步 Prompt"""
    stage = wm["stage"]
    target_file = wm["target_file"]
    test_file = wm["test_file"]
    target_exists = wm.get("target_exists", False)
    subtasks = wm.get("subtasks") or [goal]
    idx = min(wm.get("subtask_idx", 0), len(subtasks) - 1)
    active_subtask = subtasks[idx]

    write_format_hint = (
        "呼叫 WRITE 時，ARG 必須在同一則回應內完整寫出：\n"
        "  第 1 行：檔名\n"
        "  第 2 行起：```python ... ``` 完整多行程式碼（嚴禁只寫檔名、嚴禁省略）"
    )

    edit_intro = (
        f"呼叫 `WRITE` 更新 `{target_file}`，保留既有匯入、屬性與實作，勿用 `# 既有結構` 或 `pass` 敷衍。"
        if target_exists
        else f"目標檔 `{target_file}` 尚未存在，請呼叫 `WRITE` 從零建立並完整實作 `{target_file}`，勿用 `pass` 敷衍。"
    )

    # 每個階段只給當下最需要的行動指令，降低小模型分心或跳步機率
    stage_directives = {
        "READ_TARGET": (
            f"【當前階段：讀取目標檔】\n"
            f"- 只做一件事：呼叫 `READ` 讀取 `{target_file}`（勿重複讀取已讀檔案）。"
        ),
        "EDIT_CODE": (
            f"【當前階段：撰寫／修改主程式】\n"
            f"- 只做一件事：{edit_intro}\n"
            f"- {write_format_hint}"
        ),
        "WRITE_TEST": (
            f"【當前階段：撰寫測試檔】\n"
            f"- 只做一件事：呼叫 `WRITE` 寫入 `{test_file}`，提供完整多行程式碼（勿用 `...` 省略），`unittest` 結尾務必包含 `if __name__ == '__main__': unittest.main()`。\n"
            f"- {write_format_hint}\n"
            f"- 提醒：請先確認被測類別或函式的實際屬性、回傳值與呼叫方式，避免存取不存在的屬性或硬比不匹配的結構。"
        ),
        "RUN_AND_FIX": (
            f"【當前階段：執行驗證與除錯】\n"
            f"- 若尚未通過測試：呼叫 `RUN` 執行純文字指令（例如 `python {test_file}`，不要加 ``` 圍欄），並確認輸出有實際執行測試案例。\n"
            f"- 若上次執行出現錯誤、無測試執行輸出或 `AssertionError`/`AttributeError`：請先對照「任務目標」與「目前檔案對照」，判斷是主程式實作缺漏或測試斷言不符；保留既有正確實作，直接用 `WRITE`（第 1 行檔名、第 2 行起 ```python ... ``` 完整程式碼）修正 `{test_file}` 或 `{target_file}`，勿重複 `READ` 已讀檔案；修正後再呼叫 `RUN`。\n"
            f"- 若測試已通過：呼叫 `FINISH` 結束任務。"
        ),
    }

    subtask_preview = " | ".join(
        f"{'[x]' if i < wm.get('subtask_idx', 0) else '[ ]'} {i+1}.{s}"
        for i, s in enumerate(subtasks)
    )

    wm_lines = [
        "【精簡工作記憶】",
        f"- 子任務進度：{wm.get('subtask_idx', 0)}/{len(subtasks)}（{subtask_preview}）",
        f"- 目前焦點子任務：{active_subtask}",
        f"- 階段：{stage}",
        f"- 主程式檔：{target_file}（{'已存在' if target_exists else '新建檔案'}）",
        f"- 測試檔：{test_file}",
        f"- 已完成：{', '.join(wm['completed']) if wm['completed'] else '無'}",
        f"- 已知字典鍵名：{', '.join(wm['known_dict_keys']) if wm['known_dict_keys'] else '未知'}",
        f"- 測試通過：{'是' if wm['test_passed'] else '否'}",
        f"- 目前卡點：{wm['current_issue'] or '無'}",
    ]
    wm_block = "\n".join(wm_lines) + "\n"

    parts = [
        "你是專注執行單一步驟的 Python 工程 Agent，嚴格遵守輸出格式，不要自己寫 OBSERVATION。",
        "可用動作：SEARCH | READ | WRITE | RUN | FINISH",
        "輸出格式：\nTHOUGHT: <簡短思考>\nACTION: <動作>\nARG:\n<檔名或純文字指令>\n```python\n<WRITE 時的完整程式碼>\n```",
        f"任務目標：{goal}",
        stage_directives.get(stage, stage_directives["RUN_AND_FIX"]),
        wm_block,
    ]
    if history_block:
      parts.append(f"【對話與任務歷史脈絡】\n{history_block}")
    if "WRITE 格式錯誤" in last_obs_short:
      parts.append(
          "【格式重試提醒】上一輪因 ARG 缺少程式碼區塊而失敗；本輪若用 WRITE，"
          "請務必在 ARG: 下一行寫檔名，再緊接著貼出完整 ```python ... ``` 程式碼。"
      )
    if sig_block:
      parts.append(sig_block.strip())
    if snapshot_block:
      parts.append(snapshot_block.strip())
    if lesson_block:
      parts.append(lesson_block.strip())
    if last_obs_short:
      parts.append(f"【最近一步觀察】\n{last_obs_short}")
    return "\n\n".join(parts) + "\n"

  def run(self, goal: str, max_steps: int = 10, history_context: str = ""):
    """執行單一程式任務主迴圈（最多 max_steps 步）"""
    print(f"\n🚀 【Agent 啟動】任務目標: {goal}\n")

    # 1. 整理歷史上下文並推斷目標主程式與測試檔
    history_block = self._format_history_context(history_context)
    inferred_target = self._infer_target_file(goal, history_block=history_block)
    inferred_test = self._infer_test_file(goal, inferred_target)
    target_exists = os.path.exists(inferred_target)
    wants_edit = self._wants_code_edit(goal) or not target_exists
    test_focused = self._is_test_focused_goal(goal) and target_exists

    # 2. 拆解子任務並在終端機印出計畫
    subtasks = self._decompose_subtasks(
        goal=goal,
        target_file=inferred_target,
        test_file=inferred_test,
        target_exists=target_exists,
        history_block=history_block,
    )
    print(
        f"📋 【任務拆解結果】（主程式: {inferred_target} | "
        f"{'既有檔案' if target_exists else '從零新建'}）"
    )
    for i, st in enumerate(subtasks, start=1):
      print(f"  {i}. {st}")
    print()

    # 若目標檔已存在就先讀檔；若不存在（新建），直接進入 EDIT_CODE
    initial_stage = "READ_TARGET" if target_exists else "EDIT_CODE"

    # 工作記憶（Working Memory）：追蹤這趟任務的階段、檔案與測試狀態
    wm = {
        "stage": initial_stage,
        "target_file": inferred_target,
        "target_exists": target_exists,
        "test_file": inferred_test,
        "subtasks": subtasks,
        "subtask_idx": 0,
        "completed": [],
        "known_dict_keys": [],
        "current_issue": "",
        "test_passed": False,
    }

    # 除錯與防呆追蹤狀態
    pending_fix = None
    created_test_files = []
    active_error_type = None
    last_error_type = None
    repeated_error_count = 0
    last_written_by_file = {}
    read_content_by_file = {}
    read_count_by_file = {}
    file_signatures = {}
    last_passed_run_cmd = None
    last_obs_short = ""

    for step in range(1, max_steps + 1):
      print(f"--- 迴圈迭代 [{step}/{max_steps}] | 階段: [{wm['stage']}] ---")

      # 整理已讀檔案的函式/類別簽章摘要
      sig_block = ""
      if file_signatures:
        sig_lines = ["【已讀介面】"]
        for fname, sigs in file_signatures.items():
          if sigs:
            sig_lines.append(f"[{fname}] " + " ; ".join(sigs[:6]))
        sig_block = "\n".join(sig_lines)

      # 整理目前檔案內容快照，減少模型修檔時洗掉既有實作
      snapshot_block = self._build_code_snapshot(
          target_file=wm["target_file"],
          test_file=wm["test_file"],
          last_written_by_file=last_written_by_file,
          read_content_by_file=read_content_by_file,
      )

      # 若上一輪有錯誤，比對 lessons.json 是否有對應參考解法與排查提示
      lesson_block = ""
      if active_error_type:
        ctx_text = f"{goal}\n{wm['target_file'] or ''}\n{wm['test_file']}\n{wm['current_issue']}\n{last_obs_short}"
        matched_lessons = self.lesson_store.find_for_error(
            active_error_type,
            context_text=ctx_text,
            limit=1,
        )
        if matched_lessons:
          item = matched_lessons[0]
          print(
              f"🔎 【錯誤觸發 Lessons 比對】({active_error_type}) 命中 1 條："
              f" pitfall={item.get('pitfall')} | solution={item.get('solution')}"
          )
          lesson_block = (
              "【類似錯誤參考解法】\n"
              f"- ({item.get('error_type')}) 坑：{item.get('pitfall')} → 解法：{item.get('solution')}"
          )
        else:
          print(
              f"🔎 【錯誤觸發 Lessons 比對】({active_error_type}) 無符合已驗證解法，不額外塞入"
          )

        if active_error_type == "FormatError":
          example_file = (
              wm["target_file"]
              if wm["stage"] == "EDIT_CODE"
              else wm["test_file"]
          )
          fmt_tip = (
              "【WRITE 正確格式範例】\n"
              "ACTION: WRITE\n"
              "ARG:\n"
              f"{example_file}\n"
              "```python\n# 完整多行程式碼\n```"
          )
          lesson_block = f"{lesson_block}\n{fmt_tip}".strip() if lesson_block else fmt_tip
        elif active_error_type == "AttributeError":
          attr_tip = (
              "【AttributeError 排查提示】\n"
              "- 請比對目標類別的實際屬性/方法與測試檔的呼叫是否一致；"
              "若需新增屬性或調整測試斷言，請保留原本可用的結構與實作。"
          )
          lesson_block = (
              f"{lesson_block}\n{attr_tip}".strip() if lesson_block else attr_tip
          )

      # 組出本步 Prompt 並呼叫模型
      prompt = self._build_stage_prompt(
          goal=goal,
          wm=wm,
          sig_block=sig_block,
          snapshot_block=snapshot_block,
          lesson_block=lesson_block,
          last_obs_short=last_obs_short,
          history_block=history_block,
      )

      response = self.call_llm(prompt)
      print(f"【LLM 原始回應】\n{response}\n")

      if response.startswith("LLM 呼叫失敗:"):
        print(f"❌ {response}")
        break

      # 解析模型輸出的單一 ACTION 與 ARG
      action, arg = parse_agent_response(response)

      if not action:
        wm["current_issue"] = "輸出缺少 ACTION: 格式"
        last_obs_short = "格式錯誤，請嚴格使用 ACTION: 與 ARG: 輸出單一動作。"
        continue

      print(f"👉 決定執行動作: [{action}] 參數: [{arg}]")

      write_succeeded = False
      display_obs = ""

      # 依動作類型執行對應工具，並更新工作記憶與下一階段
      if action == "SEARCH":
        observation = self.tool_search_code(arg)
        display_obs = observation
      elif action == "READ":
        if not os.path.exists(arg):
          observation = (
              f"檔案 `{arg}` 尚不存在（屬於新建檔案），無需讀取；"
              "請直接呼叫 `WRITE` 建立該檔案。"
          )
          display_obs = observation
          if wm["stage"] == "READ_TARGET":
            wm["stage"] = "EDIT_CODE"
        else:
          full_content = self.tool_read_file(arg)
          if full_content.startswith("讀取檔案失敗:"):
            observation = full_content
            display_obs = full_content
          else:
            read_count_by_file[arg] = read_count_by_file.get(arg, 0) + 1
            read_content_by_file.setdefault(arg, full_content)
            if arg not in file_signatures:
              file_signatures[arg] = extract_signatures(full_content)
            keys = extract_dict_keys(full_content)
            if keys:
              wm["known_dict_keys"] = sorted(
                  set(wm["known_dict_keys"]) | set(keys)
              )
            if not wm["target_file"] and not os.path.basename(arg).startswith("test_"):
              wm["target_file"] = arg
            if f"已讀 {arg}" not in wm["completed"]:
              wm["completed"].append(f"已讀 {arg}")
            self._advance_subtask_if_matched(wm, "READ")

            extra_tip = ""
            if read_count_by_file[arg] >= 2:
              extra_tip = (
                  f"\n[系統提醒] `{arg}` 已讀取過，請直接用 WRITE 修正或 RUN 驗證，勿重複 READ。"
              )
            observation = full_content + extra_tip
            line_count = len(full_content.splitlines())
            display_obs = (
                f"已讀取 `{arg}`（共 {line_count} 行，{len(full_content)} 字元），"
                f"內容已載入上下文。{extra_tip}"
            ).strip()

            if wm["stage"] == "READ_TARGET":
              wm["stage"] = "EDIT_CODE" if wants_edit else "WRITE_TEST"
      elif action == "WRITE":
        parsed_write = parse_write_arg(arg)
        if parsed_write:
          raw_target_path, raw_code = parsed_write
          target_path = normalize_new_file_path(raw_target_path)
          base_name = os.path.basename(target_path)

          # 若是純測試任務且目標是受保護核心檔，攔截直接覆寫
          if (
              test_focused
              and base_name in PROTECTED_CORE_FILES
              and os.path.exists(target_path)
          ):
            observation = (
                f"已攔截寫入：目前任務為測試驗證，請勿直接覆寫既有核心檔案"
                f" `{target_path}`。請改修改測試檔 `{wm['test_file']}`。"
            )
          else:
            cleaned_code = clean_code_content(raw_code)
            prev_code = last_written_by_file.get(target_path)

            observation = self.tool_write_file(target_path, cleaned_code)
            write_succeeded = observation.startswith("成功寫入檔案:")

            if write_succeeded:
              # 寫入新程式碼後，前一次測試通過狀態需重新驗證
              last_passed_run_cmd = None
              wm["test_passed"] = False
              read_count_by_file[target_path] = 0
              file_signatures[target_path] = extract_signatures(cleaned_code)
              same_as_prev = prev_code is not None and prev_code == cleaned_code
              if same_as_prev:
                observation += (
                    f"\n[系統提醒] 寫入 `{target_path}` 的內容與前一次相同，"
                    "若仍有錯誤請修改對應行數後再 RUN。"
                )

              is_test_file = base_name.startswith("test_") and base_name.endswith(".py")
              drift_msg = ""
              baseline = read_content_by_file.get(target_path)
              if not is_test_file and baseline:
                drift_msg = check_structural_drift(baseline, cleaned_code)
                observation += drift_msg

              keys = extract_dict_keys(cleaned_code)
              if keys and not is_test_file:
                wm["known_dict_keys"] = sorted(
                    set(wm["known_dict_keys"]) | set(keys)
                )

              last_written_by_file[target_path] = cleaned_code

              if is_test_file:
                wm["test_file"] = target_path
                if target_path not in created_test_files:
                  if created_test_files:
                    observation += (
                        f"\n[系統提醒] 已有測試檔 {created_test_files[0]}，"
                        "請集中在既有測試檔修改。"
                    )
                  created_test_files.append(target_path)
                if f"已寫測試 {target_path}" not in wm["completed"]:
                  wm["completed"].append(f"已寫測試 {target_path}")
                self._advance_subtask_if_matched(wm, "WRITE_TEST")
                wm["stage"] = "RUN_AND_FIX"
              else:
                wm["target_file"] = target_path
                wm["target_exists"] = True
                if f"已寫 {target_path}" not in wm["completed"]:
                  wm["completed"].append(f"已寫 {target_path}")
                self._advance_subtask_if_matched(wm, "WRITE_TARGET")
                wm["stage"] = "EDIT_CODE" if drift_msg else "WRITE_TEST"
        else:
          observation = (
              "WRITE 格式錯誤：請在 ARG 第一行寫出合法檔名，下一行起用 ```python ... ``` 放完整多行程式碼，勿省略內容。"
          )
          if (
              wm["stage"] != "EDIT_CODE"
              and "已寫測試" not in " ".join(wm["completed"])
              and not created_test_files
          ):
            wm["stage"] = "WRITE_TEST"
        display_obs = observation
      elif action == "RUN":
        cleaned_cmd = clean_run_command(arg)
        observation = self.tool_run_terminal(cleaned_cmd)
        # 若看起來在跑測試但輸出沒有實際測試執行紀錄，加上驗證提醒
        if (
            not LessonStore.is_error_observation(observation)
            and self._looks_like_test_runner_cmd(cleaned_cmd)
            and not self._has_test_execution_evidence(observation)
        ):
          observation += (
              "\n[驗證提醒] 執行輸出未顯示實際執行的測試案例紀錄（例如無測試執行結果）；"
              "請確認測試檔包含可執行的測試進入點後再重新執行。"
          )
        display_obs = observation
        wm["stage"] = "RUN_AND_FIX"
      elif action == "FINISH":
        # 必須先確認測試通過，才允許真正結束任務
        if not wm["test_passed"] and last_passed_run_cmd is None:
          observation = (
              "尚未確認測試通過，請先呼叫 `RUN` 執行測試確認通過後再 `FINISH`。"
          )
          display_obs = observation
        else:
          wm["subtask_idx"] = len(wm.get("subtasks") or [])
          print(f"\n🎉 【任務成功】{arg}")
          break
      else:
        observation = f"未知的動作: {action}"
        display_obs = observation

      print(f"👀 【執行觀察 (Observation)】:\n{display_obs}\n" + "=" * 40)

      # 3. 依這一步的觀察結果判斷：報錯 / 未驗證測試 / 正常通過
      has_unverified_test_run = "[驗證提醒]" in observation
      is_err = LessonStore.is_error_observation(observation) or (
          "格式錯誤" in observation
      )

      if is_err:
        err_type = (
            "FormatError"
            if "格式錯誤" in observation
            else LessonStore.extract_error_type(observation)
        )
        active_error_type = err_type
        wm["test_passed"] = False
        wm["current_issue"] = f"{err_type}: {self._summarize_issue(observation)}"
        if err_type != "FormatError":
          wm["stage"] = "RUN_AND_FIX"

        if err_type == last_error_type:
          repeated_error_count += 1
        else:
          last_error_type = err_type
          repeated_error_count = 1

        if repeated_error_count >= 2:
          observation += (
              f"\n[系統提醒] 已連續 {repeated_error_count} 次遇到 {err_type}，"
              "請直接用 WRITE 修正測試檔或主程式檔後再 RUN，禁止重複 READ 或直接重複相同操作。"
          )

        combined_targets = LessonStore.extract_targets(
            f"{goal}\n{arg}\n{observation}"
        )
        self.lesson_store.record_error(
            error_type=err_type,
            error_excerpt=observation,
            targets=combined_targets,
        )

        if pending_fix and pending_fix.get("modified"):
          pending_fix["error_excerpt"] = observation[:600]
          pending_fix["targets"] = sorted(
              set(pending_fix.get("targets", [])) | set(combined_targets)
          )
        else:
          pending_fix = {
              "error_type": err_type,
              "error_excerpt": observation[:600],
              "targets": combined_targets,
              "modified": False,
              "last_written": "",
          }
      elif has_unverified_test_run:
        wm["test_passed"] = False
        wm["current_issue"] = "測試執行無實際測試案例輸出，請用 WRITE 確認測試進入點後再 RUN"
        wm["stage"] = "RUN_AND_FIX"
        if last_error_type == "UnverifiedTestRun":
          repeated_error_count += 1
        else:
          last_error_type = "UnverifiedTestRun"
          repeated_error_count = 1
        if repeated_error_count >= 2:
          observation += (
              f"\n[系統提醒] 已連續 {repeated_error_count} 次未看到實際測試輸出，"
              "請直接用 WRITE 修正測試檔（確保包含測試進入點）後再 RUN，禁止重複相同 RUN。"
          )
      else:
        # 這一步沒有錯誤：清除連續錯誤計數，並視情況沉澱經驗或標記測試通過
        active_error_type = None
        last_error_type = None
        repeated_error_count = 0
        if "尚未確認測試通過" not in observation and "格式錯誤" not in observation:
          wm["current_issue"] = ""

        if pending_fix and write_succeeded:
          pending_fix["modified"] = True
          pending_fix["last_written"] = arg
          pending_fix["targets"] = sorted(
              set(pending_fix.get("targets", []))
              | set(LessonStore.extract_targets(arg))
          )
        elif (
            pending_fix
            and pending_fix.get("modified")
            and action == "RUN"
            and not is_err
        ):
          # 先改檔、再 RUN 通過：把這次除錯修正存成經驗
          self._extract_and_save_lesson(pending_fix, observation)
          pending_fix = None
          last_passed_run_cmd = arg
          wm["test_passed"] = True
          if "測試通過" not in wm["completed"]:
            wm["completed"].append("測試通過")
          self._advance_subtask_if_matched(wm, "TEST_PASSED")
        elif action == "RUN" and arg != last_passed_run_cmd:
          run_targets = LessonStore.extract_targets(f"{goal}\n{arg}")
          self._summarize_and_save_run_pass(arg, observation, run_targets)
          last_passed_run_cmd = arg
          wm["test_passed"] = True
          if "測試通過" not in wm["completed"]:
            wm["completed"].append("測試通過")
          self._advance_subtask_if_matched(wm, "TEST_PASSED")

      # 壓縮本步觀察輸出，供下一步 Prompt 參考
      last_obs_short = (
          observation[:600] + "\n...(已截斷)..."
          if len(observation) > 600
          else observation
      )

    # 任務結束後保存本輪摘要，供下一次呼叫 run() 接續參考
    self.last_run_summary = {
        "goal": goal,
        "target_file": wm.get("target_file", ""),
        "test_file": wm.get("test_file", ""),
        "test_passed": bool(wm.get("test_passed", False)),
    }


if __name__ == "__main__":
  agent = CodeAgent(knowledge_dir="knowledge", cache_dir=".agent_memory")
  print("CodeAgent 初始化完成。")
