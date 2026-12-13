from datetime import datetime
import re

LOGIC_FRAMEWORKS: dict[str, dict[str, str]] = {
    "NEWS_TREND": {
        "axes": (
            "報導日期與今日日期比對（若非當日需明確說明）、"
            "核心事件與具體對象、實際影響或變化、"
            "已確認事實與評論區分、資料來源與未提及細節"
        ),
        "guardrail": (
            "只依據提供的資料與日期整理，未出現在資料中的數字、日期或事件一律不補；"
            "若資料日期早於今天，先說明尚無今日最新報導並標明資料日期，再整理該日報導重點，不可誤稱為今日發生。"
        ),
        "default_web": "YES",
    },
    "CONCEPT_HOWTO": {
        "axes": (
            "一句話核心定義與用途、運作步驟或關鍵機制、"
            "適用前提與常見限制/踩坑點"
        ),
        "guardrail": "步驟與限制必須對應同一主題，不混入無關方法或自行假設的數據。",
        "default_web": "NO",
    },
    "COMPARE_ADVICE": {
        "axes": (
            "共同比較基準（如準確度、運算成本、參數依賴、資料分布）、"
            "各選項各自的優勢與代價（各自獨立說明）、"
            "各自適合的資料/情境條件、依條件給出的選擇建議"
        ),
        "guardrail": (
            "每個選項的適用條件與缺點必須各自獨立，嚴禁把 A 的缺點或限制直接複製成 B 的條件。"
        ),
        "default_web": "NO",
    },
    "GENERAL_CHAT": {
        "axes": "對話意圖、直接回應重點、必要補充或限制",
        "guardrail": "自然回應為主，不硬套分析模板，也不裝懂未知事實。",
        "default_web": "NO",
    },
}


def _parse_field(raw: str, key: str, default: str) -> str:
  pattern = rf"^{key}\s*:\s*(.+)$"
  match = re.search(pattern, raw, flags=re.IGNORECASE | re.MULTILINE)
  if not match:
    return default
  val = match.group(1).strip()
  return val or default


def _normalize_question_type(raw_type: str, user_text: str) -> str:
  t = (raw_type or "").strip().upper()
  if t in LOGIC_FRAMEWORKS:
    return t

  msg = (user_text or "").strip()
  if any(
      k in msg
      for k in (
          "新聞",
          "最新",
          "今日",
          "今天",
          "動態",
          "行情",
          "財報",
          "股價",
          "發布",
          "公布",
      )
  ):
    return "NEWS_TREND"
  if any(
      k in msg for k in ("比較", "差異", "哪個好", "怎麼選", "建議", "優缺點")
  ):
    return "COMPARE_ADVICE"
  if any(
      k in msg
      for k in ("是什麼", "什麼是", "原理", "怎麼用", "如何", "為什麼", "差別")
  ):
    return "CONCEPT_HOWTO"
  return "GENERAL_CHAT"


def _has_named_or_model_term(text: str) -> bool:
  """判斷是否包含英文專有名詞、型號或非一般日常閒聊的詞彙"""
  msg = (text or "").strip()
  if not msg:
    return False
  # 英文詞 + 數字/版本號/型號（如 Inkling 2 Mini、GPT-5、Qwen 3）
  if re.search(r"\b[A-Za-z]{2,}[\s\-]*\d+(?:\.\d+)?(?:\s+[A-Za-z0-9]+)?\b", msg):
    return True
  # 連續兩個以上的英文字母詞彙（通常指向特定產品、模型、框架或專有名詞）
  if re.search(r"\b[A-Za-z]{2,}(?:\s+[A-Za-z0-9]{1,}){1,4}\b", msg):
    return True
  return False


def _has_realtime_or_news_intent(text: str) -> bool:
  """判斷是否帶有明確當下時間或新聞動態查詢意圖"""
  msg = (text or "").strip()
  if not msg:
    return False
  keywords = (
      "今天",
      "今日",
      "最新",
      "近期",
      "最近",
      "新聞",
      "科技大事",
      "快訊",
      "動態",
      "行情",
      "股價",
      "財報",
  )
  return any(k in msg for k in keywords)


def pre_think_route(
    agent,
    user_text: str,
    history_text: str = "",
    last_run_summary: dict | None = None,
    fallback_fn=None,
) -> dict:
  """分流前的前置思考：先想用戶意圖，再穩定決定走 TASK 或 CHAT"""
  last_task_info = ""
  if last_run_summary:
    last_task_info = (
        "上一輪程式任務："
        f"{last_run_summary.get('goal', '')} "
        f"（主程式：{last_run_summary.get('target_file', '')}，"
        f"測試檔：{last_run_summary.get('test_file', '')}）\n"
    )

  why_prompt = (
      "請用一句繁體中文（25字內）簡短推測用戶為什麼說這句話：\n"
      f"{last_task_info}"
      f"近期對話：\n{history_text}\n"
      f"最新輸入：{user_text}\n"
      "WHY: "
  )
  try:
    why_raw = (agent.call_llm(why_prompt) or "").strip()
  except Exception as e:
    print(f"[PRE_THINK][WHY_ERR] {e!r}", flush=True)
    why_raw = ""
  why_line = why_raw.splitlines()[0] if why_raw else ""
  why = re.sub(r"^WHY\s*:\s*", "", why_line, flags=re.IGNORECASE).strip()[:50]
  if not why:
    why = "想進行對話或查詢資訊"

  route_prompt = (
      "你是意圖路由器。請根據近期對話與上一輪任務紀錄，判斷使用者最新一句話屬於哪一種：\n"
      "- TASK：需要建立、修改、重寫、除錯程式碼/檔案，或執行測試/腳本任務（包含接續前一次程式任務做修改或重寫）。\n"
      "- CHAT：純聊天、問新聞/觀念/原理/用法/建議、或不需要動手改檔/跑測試的對話。\n"
      "請只輸出一個字：TASK 或 CHAT，不要加任何解釋或標點。\n\n"
      f"{last_task_info}"
      f"近期對話：\n{history_text}\n\n"
      f"最新輸入：{user_text}\n"
      "判斷："
  )
  try:
    raw = (agent.call_llm(route_prompt) or "").strip().upper()
  except Exception as e:
    print(f"[PRE_THINK][ROUTE_ERR] {e!r}", flush=True)
    raw = ""

  has_task = bool(re.search(r"\bTASK\b", raw))
  has_chat = bool(re.search(r"\bCHAT\b", raw))

  if has_task and not has_chat:
    route = "TASK"
  elif has_chat and not has_task:
    route = "CHAT"
  elif callable(fallback_fn):
    route = "TASK" if fallback_fn(user_text) else "CHAT"
  else:
    route = "CHAT"

  print(f"[PRE_THINK][ROUTE] 動機={why} -> {route}", flush=True)
  return {
      "why": why,
      "think": f"用戶動機：{why}；路由決策：{route}",
      "route": route,
      "need_coding_agent": route == "TASK",
  }


def pre_think_chat_sources(
    agent,
    user_text: str,
    history_text: str = "",
) -> dict:
  """聊天前置思考：套用固定邏輯框架拆解問題，並決定是否查本地知識或外部網路"""
  today_str = datetime.now().strftime("%Y-%m-%d")
  prompt = (
      "你是聊天前置思考器。請套用固定邏輯框架分析使用者問題：\n"
      "1. TYPE 只能從以下四選一：NEWS_TREND（新聞/最新動態/行情）、CONCEPT_HOWTO（觀念/原理/用法/步驟）、COMPARE_ADVICE（比較/選型/建議）、GENERAL_CHAT（一般對話/其他）。\n"
      "2. WHY：用戶為什麼問這個問題（25字內）。\n"
      "3. WANTS：用戶背後真正想知道的重點（30字內）。\n"
      "4. LOCAL_KB / WEB_SEARCH：是否需要查本地知識庫或外部網路（YES 或 NO）。\n"
      "嚴格只輸出以下五行，不要多寫其他段落：\n"
      "TYPE: <NEWS_TREND | CONCEPT_HOWTO | COMPARE_ADVICE | GENERAL_CHAT>\n"
      "WHY: <25字內>\n"
      "WANTS: <30字內>\n"
      "LOCAL_KB: <YES 或 NO>\n"
      "WEB_SEARCH: <YES 或 NO>\n\n"
      f"今天日期：{today_str}\n"
      f"近期對話：\n{history_text}\n\n"
      f"使用者問題：{user_text}\n"
  )

  try:
    raw = (agent.call_llm(prompt) or "").strip()
  except Exception as e:
    print(f"[PRE_THINK][CHAT_ERR] {e!r}", flush=True)
    raw = ""

  q_type = _normalize_question_type(_parse_field(raw, "TYPE", ""), user_text)
  framework = LOGIC_FRAMEWORKS[q_type]
  axes = framework["axes"]
  guardrail = framework["guardrail"]

  why = _parse_field(raw, "WHY", "想了解相關資訊或交流")[:50]
  wants = _parse_field(raw, "WANTS", "清楚且有重點的回應")[:60]

  default_local = "YES"
  default_web = framework["default_web"]
  local_raw = _parse_field(raw, "LOCAL_KB", default_local).upper()
  web_raw = _parse_field(raw, "WEB_SEARCH", default_web).upper()

  use_local_kb = bool(re.search(r"\bYES\b", local_raw)) and not bool(
      re.search(r"\bNO\b", local_raw)
  )
  use_web_search = bool(re.search(r"\bYES\b", web_raw)) and not bool(
      re.search(r"\bNO\b", web_raw)
  )

  if not use_web_search and (
      _has_named_or_model_term(user_text)
      or _has_realtime_or_news_intent(user_text)
  ):
    use_web_search = True

  think_summary = (
      f"問題類型={q_type}；用戶動機={why}；核心需求={wants}；"
      f"拆解維度={axes}；防錯提醒={guardrail}"
  )

  print(
      "[SHOULD_SEARCH_RAW]",
      repr("SEARCH" if use_web_search else "NO_SEARCH"),
      "user_text=",
      repr(user_text),
      flush=True,
  )
  print(
      f"[PRE_THINK][CHAT] 類型={q_type} | 動機={why} | 想知={wants} | "
      f"維度={axes} | LOCAL_KB={use_local_kb} | WEB_SEARCH={use_web_search}",
      flush=True,
  )
  return {
      "question_type": q_type,
      "axes": axes,
      "guardrail": guardrail,
      "why": why,
      "wants": wants,
      "think": think_summary,
      "use_local_kb": use_local_kb,
      "use_web_search": use_web_search,
  }