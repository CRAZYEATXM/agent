from datetime import date, datetime, timedelta
import os
import re
import threading
import sys

from PyQt6.QtCore import QPoint, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QMovie
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# 匯入核心 CodeAgent、本地知識檢索、外部網頁摘要搜尋工具、前置思考模組與獨立巡檢控制器
import autonomy as auto
import briefing
import chat_log
import diary
import pet_motion
import proactive_talk as talk
from kb_ingest import filter_web_entries_for_kb, save_filtered_web_to_knowledge
from learn_kb import LEARN_INTERVAL_HOURS, learn_query, refresh_topic, run_learning, summary_text
from local_kb import search_local_knowledge, search_recent_entries
from main import CodeAgent
from news_evidence import (
    build_news_cards,
    news_answer_prefix,
    render_news_items,
    render_news_prompt,
    render_sources,
    tidy_overview,
    vector_hits_to_entries,
    source_urls_for_log,
)
from pre_think import pre_think_chat_sources, pre_think_route
from proactive_kb import ProactiveClassifyController, is_manual_classify_command
from web_search import search_web_snippets


# 同一時間只能有一個多腦管線在跑（管線裡有共用的統計與失敗紀錄）：你交辦的任務和它自己的練習輪流
PIPELINE_LOCK = threading.Lock()


def _sync_retriever(agent) -> None:
  """知識庫有新東西時重建向量庫（已經有人在重建就跳過）"""
  retriever = getattr(agent, "retriever", None)
  if retriever is None or getattr(agent, "_vector_sync_running", False):
    return
  agent._vector_sync_running = True
  try:
    retriever.initialize_memory()
  finally:
    agent._vector_sync_running = False


def _fallback_is_coding_task(text: str) -> bool:
  """當模型未能明確輸出 TASK/CHAT 時的極簡保底判斷"""
  msg = text.strip()
  low = msg.lower()

  # 明確出現 .py 檔名或測試框架，通常是要動手處理檔案或跑測試
  if re.search(r"\b[\w\-]+\.py\b", low) or "unittest" in low or "pytest" in low:
    return True

  return any(
      k in msg
      for k in (
          "寫",
          "改",
          "修",
          "實作",
          "建立",
          "新增",
          "重寫",
          "重修",
          "重構",
          "除錯",
          "測",
      )
  )


def classify_intent_with_llm(
    agent: CodeAgent,
    user_text: str,
    history_text: str = "",
    last_run_summary: dict | None = None,
) -> bool:
  """交由前置思考路由器判斷最新輸入走 TASK（CodeAgent）或 CHAT"""
  result = pre_think_route(
      agent=agent,
      user_text=user_text,
      history_text=history_text,
      last_run_summary=last_run_summary,
      fallback_fn=_fallback_is_coding_task,
  )
  return bool(result["need_coding_agent"])


def _filter_only_with_body(raw_web_text: str) -> str:
  """只保留包含『內文摘錄：』且有實際內文長度的條目；純標題條目一律剔除"""
  if not raw_web_text:
    return ""

  kept_lines: list[str] = []
  for line in raw_web_text.splitlines():
    s = line.strip()
    if not s:
      continue
    if "內文摘錄：" not in s:
      continue
    after_marker = s.split("內文摘錄：", 1)[1].strip()
    cleaned_body = re.sub(r"^[：:\-\s]+", "", after_marker).strip()
    if len(cleaned_body) >= 25:
      kept_lines.append(line)

  return "\n".join(kept_lines).strip()


# 新聞補充用的向量門檻：實測「領域相近但無關」的文章可到 0.39～0.44，真正相關的約 0.5 以上，
# 所以比一般搜尋的預設門檻（0.30）嚴格，只收明確相關的
NEWS_VECTOR_MIN_SCORE = 0.45


class AgentWorkerThread(QThread):
  """背景執行緒：統一處理一般聊天問答與 CodeAgent 寫程式任務，避免卡住 UI"""

  status_signal = pyqtSignal(str)
  reply_signal = pyqtSignal(str)
  finished_signal = pyqtSignal(str)

  def __init__(
      self, agent: CodeAgent, user_text: str, history: list[tuple[str, str]]
  ):
    super().__init__()
    self.agent = agent
    self.user_text = user_text.strip()
    self.history = list(history)
    self.kind = "chat"   # 判斷完是寫程式任務會改成 "task"（桌寵用來決定播哪個動作）

  def _format_history(self) -> str:
    """將近期對話歷史格式化成文字，供前置思考、聊天與程式任務共用"""
    if not self.history:
      return "（尚無先前對話）"
    recent = self.history[-12:]
    return "\n".join(
        f"{'使用者' if role == 'user' else '助手'}：{content}"
        for role, content in recent
    )

  def _search_local_knowledge(self) -> str:
    """依前置思考結果查詢本地知識庫（獨立於 CodeAgent 寫程式流程）"""
    try:
      found = search_local_knowledge(
          query=self.user_text,
          knowledge_dir="knowledge",
          top_k=3,
          max_chars=700,
      )
      if not found and hasattr(self.agent, "tool_search_code"):
        fallback = self.agent.tool_search_code(self.user_text)
        if fallback and fallback != "未找到相關程式碼。":
          found = fallback[:700]

      print("[LOCAL_KB_FOUND]", repr(found), flush=True)
      if found:
        return (
            "\n【相關專案/知識片段參考】\n"
            "【本地知識參考規則】若下方本地知識或筆記中有明確寫出具體做法、工具、分工或限制，"
            "必須優先依筆記內容作答，並保留其中的關鍵技術詞彙；"
            "不可用泛泛的通用描述代替筆記裡的具體細節，筆記未提及的部分也不要自行腦補。\n"
            f"{found}\n"
        )
    except Exception as e:
      print(f"[LOCAL_KB_ERR] {e!r}", flush=True)
    return ""

  def _search_local_news_entries(self) -> list[dict]:
    """新聞類問題：取本地知識庫「文章層級」的近期結果，之後與網路結果合併去重"""
    try:
      entries = search_recent_entries(
          query=self.user_text,
          knowledge_dir="knowledge",
          top_k=8,
      )
      print(
          "[LOCAL_KB_NEWS]",
          [(e["date"].isoformat(), e["title"][:24]) for e in entries],
          flush=True,
      )
      return entries
    except Exception as e:
      print(f"[LOCAL_KB_ERR] {e!r}", flush=True)
      return []

  def _search_vector_news_entries(self, keyword_entries: list[dict]) -> list[dict]:
    """
    向量搜尋補充：找出語意相關、但關鍵字搜尋沒命中的近期文章（同義詞、換個說法）。
    只收近 7 天、帶日期的文章；與關鍵字結果重複的（同網址）之後在卡片階段會自動去重。
    """
    retriever = getattr(self.agent, "retriever", None)
    if retriever is None:
      return []
    try:
      hits = retriever.search(
          self.user_text, top_k=8, zone="web", min_score=NEWS_VECTOR_MIN_SCORE
      )
      entries = vector_hits_to_entries(
          hits, retriever.chunks, today=date.today(), max_age_days=7
      )
      known = {e.get("url") for e in keyword_entries if e.get("url")}
      print(
          "[VECTOR_NEWS]",
          [
              (round(e["score"], 3), e["date"].isoformat(), e["title"][:20],
               "已有" if e.get("url") in known else "新補")
              for e in entries
          ],
          flush=True,
      )
      return entries
    except Exception as e:
      print(f"[VECTOR_NEWS_ERR] {e!r}", flush=True)
      return []

  def _sync_vector_index_async(self) -> None:
    """新存進知識庫的文章在背景同步進向量庫（只重算有變動的檔案），不拖慢回覆"""
    retriever = getattr(self.agent, "retriever", None)
    if retriever is None or getattr(self.agent, "_vector_sync_running", False):
      return

    def _job():
      self.agent._vector_sync_running = True
      try:
        retriever.initialize_memory()
      except Exception as e:
        print(f"[VECTOR_SYNC_ERR] {e!r}", flush=True)
      finally:
        self.agent._vector_sync_running = False

    threading.Thread(target=_job, daemon=True).start()

  def _search_web_knowledge(
      self, query_text: str | None = None
  ) -> tuple[str, str]:
    """
    依前置思考結果查詢外部網頁摘要（僅保留成功抓到正文的項目）。
    回傳 (filtered_body_text, prompt_block)
    """
    q = (query_text or self.user_text).strip()
    self.status_signal.emit("🌐 查詢外部資料中...")
    try:
      found_web = search_web_snippets(
          q,
          max_results=6,
          max_chars=4000,
          scrape_top_n=3,
          article_max_chars=1200,
      )
      filtered_web = _filter_only_with_body(found_web)
      print("[WEB_HINT]", repr(filtered_web), flush=True)
      if filtered_web:
        block = (
            "\n【網路參考資料（僅供參考；請根據資料中的日期與內文摘錄整理重點，無明確依據勿自行編造）】\n"
            f"{filtered_web}\n"
        )
        return filtered_web, block
      return "", ""
    except Exception as e:
      print("[WEB_SEARCH_ERR]", repr(e), flush=True)
      return "", ""

  def _chat_reply(self, history_text: str) -> str:
    """先做聊天前置思考，再視需要補上本地知識或外部搜尋摘要後回覆"""
    chat_plan = pre_think_chat_sources(
        agent=self.agent,
        user_text=self.user_text,
        history_text=history_text,
    )

    q_type = chat_plan.get("question_type", "GENERAL_CHAT")
    is_news = q_type == "NEWS_TREND"

    rag_hint = ""
    local_news_entries: list[dict] = []
    if chat_plan["use_local_kb"]:
      if is_news:
        # 新聞類改拿文章層級的結果，稍後與網路結果合併成證據卡片
        local_news_entries = self._search_local_news_entries()
        local_news_entries = local_news_entries + self._search_vector_news_entries(
            local_news_entries
        )
      else:
        rag_hint = self._search_local_knowledge()

    filtered_web = ""
    web_hint = ""
    if chat_plan["use_web_search"]:
      filtered_web, web_hint = self._search_web_knowledge()
      if filtered_web:   # 真的查到資料的問題：之後自主學習會追蹤有沒有後續新聞
        chat_log.append("event", self.user_text, kind="search")
      # 需要外部網路資料但最終沒抓到任何具備正文的網頁時，直接誠實回覆不讓模型瞎編
      # （新聞類若本地已有近期報導，仍可據以整理，所以不在這裡中斷）
      if not filtered_web and not local_news_entries:
        return (
            "我剛剛有去查外部資料，但目前沒有抓到具備正文的相關內容，"
            "沒辦法幫你確認最新細節，你可以換個關鍵字或再指定具體主題讓我查查看。"
        )

      print(
          f"[KB_SAVE_TRY] topic={self.user_text!r} web_len={len(filtered_web or '')}",
          flush=True,
      )
      try:
        saved_count = save_filtered_web_to_knowledge(
            topic=self.user_text,
            raw_web_text=filtered_web,
            knowledge_dir="knowledge/web",
            filename="web_auto.md",
            require_date=True,
        )
        print(f"[KB_SAVE_RESULT] saved_count={saved_count}", flush=True)
        if saved_count:
          self._sync_vector_index_async()
      except Exception as e:
        print(f"[KB_AUTO_SAVE_ERR] {e!r}", flush=True)

    # 新聞類：網路結果與本地近期文章合併成證據卡片（依網址去重、依日期排序、
    # 日期視窗當日 → 48 小時 → 7 天逐級放寬），日期與標記由程式計算
    news_cards = []
    news_block = ""
    if is_news:
      web_entries = (
          filter_web_entries_for_kb(filtered_web, require_date=False)
          if filtered_web
          else []
      )
      news_cards = build_news_cards(
          web_entries, local_news_entries, today=date.today(),
          query=self.user_text,
      )
      print(
          "[NEWS_CARDS]",
          [
              (c.date.isoformat() if c.date else None, c.origin, c.title[:20])
              for c in news_cards
          ],
          flush=True,
      )
      if news_cards:
        print("[NEWS_URLS]", source_urls_for_log(news_cards), flush=True)
        news_block = render_news_prompt(news_cards, today=date.today())
        # 資料已併入卡片，避免同一批內容在 prompt 裡重複出現
        web_hint = ""
        rag_hint = ""

    axes = chat_plan.get("axes", "核心意圖、直接回應重點、必要補充或限制")
    guardrail = chat_plan.get("guardrail", "")
    why = chat_plan.get("why", "想了解相關資訊或進行交流")
    wants = chat_plan.get("wants", "清楚且有重點的回應")
    think_summary = chat_plan.get("think", f"用戶動機：{why}；可能想知道：{wants}")

    # 一般閒聊不硬套生硬維度；非一般閒聊則帶入拆解維度與防錯提醒
    if q_type == "GENERAL_CHAT":
      structure_instruction = (
          "目前屬於一般自然對話，請用親切、輕鬆且自然的語氣直接回應，不要用生硬的報告或條列模板。\n"
      )
    else:
      guardrail_line = f"防錯提醒：{guardrail}\n" if guardrail else ""
      structure_instruction = (
          f"請參考拆解維度（{axes}）有條理地整理重點，但不要把「拆解維度」「防錯提醒」等標籤當成死板標題印出；"
          f"{guardrail_line}"
          "若資料或知識不足，直接說明目前掌握到什麼、哪裡未提及，不要自行編造。\n"
      )

    kb_priority_instruction = (
        "【重要優先順序】本輪已查到本地知識片段。回答時必須優先採用本地知識中的具體做法、"
        "工具名稱與關鍵詞彙，保留原文專有名詞（如 NumPy、Cosine Similarity、AST），"
        "不可用泛泛的通用描述或自行翻譯/改寫取代筆記內容；筆記沒提到的細節不要自行腦補。\n"
        if rag_hint
        else ""
    )
    news_date_rule = (
        "若【網路參考資料】的日期不是今天，請先明確說明實際資料日期（例如 2026-11-30），"
        "再依據內文摘錄整理重點，不要因為非當日就省略整段參考內容；若資料被截斷，未提及的部分不要自行腦補。\n"
        if q_type == "NEWS_TREND" and web_hint
        else ""
    )
    today_str = datetime.now().strftime("%Y-%m-%d")
    date_check_rule = (
        "【日期硬檢查】若參考資料或本地筆記中有標示日期（如 [2026-11-30]），"
        f"必須與今天日期（{today_str}）比對；若非當日，需明確說明該條目的實際日期，"
        "不可把過去日期的內容說成是今天發生的事。\n"
    )
    # 新聞類改用證據卡片時，不再提到已不存在的【網路參考資料】區塊
    web_ref_rule = (
        ""
        if news_cards
        else "若【網路參考資料】中有列出附帶內文摘錄的資料，請只依據有內文摘錄的項目整理重點並標明日期；"
    )
    self.status_signal.emit("💬 思考回覆中...")
    prompt = (
        "你是一位親切、自然且懂 Python 工程的桌面 AI 夥伴。\n"
        f"{diary.persona_block()}"
        "請全程使用繁體中文（如：資料、演算法、聚類、雜訊、適用）與使用者自然聊天或回答問題。\n"
        "請參考近期對話；若使用者已轉換新話題或新問題，請直接針對最新輸入回答，不要硬扯先前無關的話題。\n"
        "若使用者只是閒聊或問觀念/用法，直接清楚回答，不要硬扯要寫檔或跑測試。\n"
        f"今天日期：{today_str}\n"
        f"{date_check_rule}"
        f"{structure_instruction}"
        f"{kb_priority_instruction}"
        f"{news_date_rule}"
        f"{web_ref_rule}"
        "切勿自行捏造未出現在參考資料中的事件、數字或發布消息。\n\n"
        f"【問題類型】{q_type}\n"
        f"【用戶為什麼問】{why}\n"
        f"【用戶可能想知道】{wants}\n"
        f"【前置思考摘要】{think_summary}\n"
        f"【近期對話】\n{history_text}\n"
        f"{web_hint}"
        f"{news_block}"
        f"{rag_hint}\n"
        f"使用者：{self.user_text}\n"
        "助手："
    )
    raw = self.agent.call_llm(prompt)
    llm_failed = not raw or raw.startswith("LLM 呼叫失敗:")
    if news_cards:
      # 逐條新聞（日期、標題、導言、數字、來源）全部由程式列出；模型只寫整體觀察。
      # 模型失敗時仍可回逐條內容，不會讓使用者空手而回。
      overview = "" if llm_failed else tidy_overview(raw)
      parts = [
          news_answer_prefix(news_cards, date.today()) + "找到這幾則相關新聞：\n",
          render_news_items(news_cards),
      ]
      if overview:
        parts.append("\n整體來看：" + overview)
      return "\n".join(parts) + render_sources(news_cards)
    if llm_failed:
      return "剛剛模型回應有點狀況，可以再問我一次嗎？"
    answer = raw.strip()
    return answer

  def run(self):
    try:
      recent_chat = self._format_history()
      last_run = getattr(self.agent, "last_run_summary", None)

      # 步驟 1 前置思考：決定走 TASK（交給 main.py 的 CodeAgent）或 CHAT
      need_coding_agent = classify_intent_with_llm(
          self.agent,
          self.user_text,
          history_text=recent_chat,
          last_run_summary=last_run,
      )
      self.kind = "task" if need_coding_agent else "chat"

      if need_coding_agent:
        self.status_signal.emit("🛠️ 處理程式任務中...")
        self.reply_signal.emit(
            f"收到，我開始處理程式任務：`{self.user_text}`（詳細步驟可看終端機）"
        )
        history_ctx = (
            f"【近期對話紀錄】\n{recent_chat}"
            if recent_chat != "（尚無先前對話）"
            else ""
        )
        # main.py 內部的程式流程維持原樣不動；它正在自己練習寫程式的話，等它練完
        if not PIPELINE_LOCK.acquire(blocking=False):
          self.status_signal.emit("我正在練習寫程式，練完馬上幫你做...")
          PIPELINE_LOCK.acquire()
        try:
          self.agent.run(
              self.user_text,
              max_steps=10,
              history_context=history_ctx,
          )
        finally:
          PIPELINE_LOCK.release()
        last = getattr(self.agent, "last_run_summary", None) or {}
        chat_log.append("event", self.user_text, kind="task", extra={
            "goal": last.get("goal", self.user_text),
            "test_passed": bool(last.get("test_passed")),
            "target_file": last.get("target_file", ""),
        })
        summary = f"✅ 任務流程已結束：{self.user_text}"
        self.reply_signal.emit(summary)
        self.finished_signal.emit("任務完成")
      else:
        answer = self._chat_reply(recent_chat)
        self.reply_signal.emit(answer)
        # 詳細回答在 ChatDialog 顯示，桌寵頭上氣泡只顯示簡短狀態
        self.finished_signal.emit("已回覆在對話框")
    except Exception as e:
      err_msg = f"❌ 處理時發生錯誤：{e}"
      self.reply_signal.emit(err_msg)
      self.finished_signal.emit("處理發生錯誤")


class LearnWorkerThread(QThread):
  """背景自主學習：照 topics.json 上網找新文章存進知識庫（不用模型），學完同步向量庫"""

  done_signal = pyqtSignal(str, object)   # (頭上氣泡的一句話, 學習結果 dict)

  def __init__(self, agent: CodeAgent):
    super().__init__()
    self.agent = agent

  def run(self):
    try:
      result = run_learning()
      chat_log.append("event", summary_text(result), kind="learn", extra={
          "topics": result.get("topics", []), "total": result.get("total", 0)})
      if result.get("total") and not getattr(self.agent, "_vector_sync_running", False):
        retriever = getattr(self.agent, "retriever", None)
        if retriever is not None:
          self.agent._vector_sync_running = True
          try:
            retriever.initialize_memory()
          finally:
            self.agent._vector_sync_running = False
      self.done_signal.emit(summary_text(result), result)
    except Exception as e:
      print(f"[LEARN_ERR] {e!r}", flush=True)
      self.done_signal.emit("自主學習時出了點狀況（細節看終端機）", {})


class TalkWorkerThread(QThread):
  """主動說話：把提示詞交給模型寫成一兩句話（寫壞了就回空字串，不說）"""

  text_signal = pyqtSignal(str, str)   # (要說的話, 種類 share/greet/topic)

  def __init__(self, agent: CodeAgent, prompt: str, kind: str):
    super().__init__()
    self.agent = agent
    self.prompt = prompt
    self.kind = kind

  def run(self):
    try:
      text = talk.clean_reply(self.agent.call_llm(self.prompt, temperature=0.8, num_predict=200))
    except Exception as e:
      print(f"[TALK_ERR] {e!r}", flush=True)
      text = ""
    self.text_signal.emit(text, self.kind)


class AutonomyWorkerThread(QThread):
  """自主時間：程式整理現況和能做的事 → 7b 挑一件並寫一句內心獨白 → 程式執行、記錄"""

  thought_signal = pyqtSignal(str)     # 內心獨白（顯示在頭上）
  done_signal = pyqtSignal(object)     # {"action", "line", "articles"}

  def __init__(self, agent: CodeAgent, last_user: datetime | None, can_chat: bool):
    super().__init__()
    self.agent = agent
    self.last_user = last_user
    self.can_chat = can_chat

  def _llm(self, prompt: str, **kw) -> str:
    text = self.agent.call_llm(prompt, **kw)
    return "" if isinstance(text, str) and text.startswith("LLM 呼叫失敗") else (text or "")

  def run(self):
    try:
      now = datetime.now()
      today = now.date()
      today_recs = chat_log.read_day(today)
      learned = []
      for i in range(auto.NOTE_DAYS):
        learned += diary.learned_articles(today - timedelta(days=i))
      topics = auto.note_topics(learned, auto.records_since(today, auto.NOTE_DAYS))
      retry = auto.retry_candidates(auto.records_since(today, auto.RETRY_DAYS))
      searched = auto.recent_searches(auto.records_since(today, 3))
      counts = auto.counts_today(today_recs)
      avail = auto.available_actions(now, counts, self.last_user, can_chat=self.can_chat,
                                     has_note_topics=bool(topics))
      state = auto.state_text(now, self.last_user, counts, today_recs, retry, topics, searched,
                              [t for _, t, _ in learned])
      raw = self._llm(auto.choose_prompt(diary.persona_block(), state, avail), temperature=0.7, num_predict=200)
      choice, why = auto.parse_choice(raw, avail, retry, list(topics), searched)
      print(f"[AUTO] 這次可以做：{'、'.join(auto.ACTIONS[a] for a in avail)}", flush=True)
      if choice is None:
        print(f"[AUTO] 它的選擇不採用（{why}），改成休息；模型原文：{raw[:200]!r}", flush=True)
        choice = {"action": "rest", "content": "", "thought": ""}
      print(f"[AUTO] 選了：{auto.ACTIONS[choice['action']]}"
            + (f"「{choice['content']}」" if choice["content"] else "")
            + (f"；想法：{choice['thought']}" if choice["thought"] else ""), flush=True)
      if choice["thought"]:
        self.thought_signal.emit(choice["thought"])
      outcome = self._do(choice, topics)
      line = auto.result_line(choice, outcome)
      print(f"[AUTO] {line}", flush=True)
      if choice["action"] != "chat":   # 聊天的內容由主動說話那邊記
        chat_log.append("event", line, kind="autonomy", extra={
            "action": choice["action"], "content": choice["content"], "thought": choice["thought"],
            "retry": bool(choice.get("retry")), "ok": bool(outcome.get("ok")),
            "saved": outcome.get("saved", 0)})
      self.done_signal.emit({"action": choice["action"], "line": line,
                             "articles": outcome.get("articles", [])})
    except Exception as e:
      print(f"[AUTO_ERR] {e!r}", flush=True)
      self.done_signal.emit({"action": "error", "line": "自己找事做時出了點狀況（細節看終端機）", "articles": []})

  def _do(self, choice: dict, topics: dict) -> dict:
    a, c = choice["action"], choice["content"]
    if a == "search":
      saved, arts = learn_query(c, auto.SELF_SEARCH_FILE, auto.SELF_SEARCH_LABEL)
      if saved:
        _sync_retriever(self.agent)
      return {"ok": saved > 0, "saved": saved, "articles": arts}
    if a == "practice":
      if not PIPELINE_LOCK.acquire(blocking=False):   # 你剛好交辦了程式任務：這次不練
        return {"ok": False, "error": "你交辦的任務正在跑，這次先不練"}
      try:
        print(f"\n💻 [AUTO] 自主練習（寫在 practice/ 裡）：{c}", flush=True)
        return auto.run_practice(c, self._llm, bases=getattr(self.agent, "bases", None))
      finally:
        PIPELINE_LOCK.release()
    if a == "notes":
      arts = topics.get(c, [])
      text = diary._ask(self._llm, auto.note_prompt(diary.persona_block(), c, arts),
                        temperature=0.6, num_predict=500, reject=auto.note_banned)
      if not auto.note_thought_ok(text):
        print(f"[AUTO] 筆記沒寫好，不存：{text[:120]!r}", flush=True)
        return {"ok": False}
      path = auto.save_note(date.today(), c, text, arts)
      print(f"[AUTO] 筆記存到 {path}", flush=True)
      _sync_retriever(self.agent)
      return {"ok": True}
    return {"ok": True}


class BriefingWorkerThread(QThread):
  """每天的簡報：程式挑文章、照搬原文；7b 只寫最上面一兩句開場"""

  done_signal = pyqtSignal(object)   # briefing.make 的結果 dict

  def __init__(self, agent: CodeAgent, recent_user_texts: list[str]):
    super().__init__()
    self.agent = agent
    self.recent = recent_user_texts

  def run(self):
    def llm(prompt, **kw):
      text = self.agent.call_llm(prompt, **kw)
      return "" if isinstance(text, str) and text.startswith("LLM 呼叫失敗") else (text or "")
    try:
      res = briefing.make(datetime.now(), llm, diary.persona_block(), self.recent,
                          refresh=lambda topic: refresh_topic(topic))
      print(f"[BRIEF] 簡報{'存到 ' + res['path'] if res['has_articles'] else '沒有任何文章，改成一般打招呼'}", flush=True)
    except Exception as e:
      print(f"[BRIEF_ERR] {e!r}", flush=True)
      res = {"text": "", "opener": "", "has_articles": False, "path": ""}
    self.done_signal.emit(res)


class DiaryWorkerThread(QThread):
  """背景寫日記：整理那一天的紀錄 → 日記、日誌（反省）、視情況更新自我認識；寫完同步向量庫"""

  done_signal = pyqtSignal(str, str)   # (頭上氣泡的短訊息, 日記內容；沒寫成時是空字串)

  def __init__(self, agent: CodeAgent, day: date):
    super().__init__()
    self.agent = agent
    self.day = day

  def run(self):
    try:
      res = diary.write_day(self.day, llm=self.agent.call_llm)
      if not res["written"]:
        self.done_signal.emit(f"{self.day:%m/%d} 沒什麼可以寫的", "")
        return
      retriever = getattr(self.agent, "retriever", None)
      if retriever is not None and not getattr(self.agent, "_vector_sync_running", False):
        self.agent._vector_sync_running = True
        try:
          retriever.initialize_memory()
        finally:
          self.agent._vector_sync_running = False
      msg = f"📔 寫好 {self.day:%m/%d} 的日記了"
      if res.get("trait"):
        msg += "，也更了解自己一點了"
      self.done_signal.emit(msg, res.get("diary", ""))
    except Exception as e:
      print(f"[DIARY_ERR] {e!r}", flush=True)
      self.done_signal.emit("寫日記時出了點狀況（細節看終端機）", "")


class ChatDialog(QDialog):
  """桌寵專屬聊天對話框，負責顯示完整對話與任務進度"""

  send_requested = pyqtSignal(str)

  def __init__(self, parent=None):
    super().__init__(parent)
    self.setWindowTitle("Evernight 聊天對話框")
    self.resize(440, 520)
    self._init_ui()

  def _init_ui(self):
    layout = QVBoxLayout(self)

    self.status_label = QLabel(
        "狀態：待機中（可聊天、問問題，或直接輸入寫程式需求）"
    )
    self.status_label.setStyleSheet("color: #555555; font-size: 12px;")
    layout.addWidget(self.status_label)

    self.chat_view = QTextEdit(self)
    self.chat_view.setReadOnly(True)
    self.chat_view.setStyleSheet("""
        QTextEdit {
            background-color: #fafafa;
            border: 1px solid #dddddd;
            border-radius: 8px;
            padding: 8px;
            font-family: 'Microsoft JhengHei';
            font-size: 13px;
        }
    """)
    layout.addWidget(self.chat_view)

    input_row = QHBoxLayout()
    self.input_box = QLineEdit(self)
    self.input_box.setPlaceholderText("跟我聊聊天、問問題，或叫我幫你寫程式...")
    self.input_box.setStyleSheet("padding: 6px; font-size: 13px;")
    self.input_box.returnPressed.connect(self._emit_message)

    self.send_btn = QPushButton("傳送", self)
    self.send_btn.setStyleSheet("padding: 6px 14px; font-size: 13px;")
    self.send_btn.clicked.connect(self._emit_message)

    input_row.addWidget(self.input_box)
    input_row.addWidget(self.send_btn)
    layout.addLayout(input_row)

  def _emit_message(self):
    text = self.input_box.text().strip()
    if not text:
      return
    self.input_box.clear()
    self.send_requested.emit(text)

  def append_message(self, sender: str, text: str):
    escaped = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br>")
    )
    color = "#005a9e" if sender == "你" else "#222222"
    self.chat_view.append(
        f"<p style='margin:6px 0; color:{color};'><b>{sender}：</b><br>{escaped}</p>"
    )
    sb = self.chat_view.verticalScrollBar()
    sb.setValue(sb.maximum())

  def set_busy(self, busy: bool, status_text: str | None = None):
    self.send_btn.setEnabled(not busy)
    self.input_box.setEnabled(not busy)
    if status_text:
      self.status_label.setText(f"狀態：{status_text}")


class DesktopPet(QWidget):
  """桌面寵物本體：負責動畫顯示、拖曳、右鍵選單與串接對話/任務執行緒"""

  def __init__(self):
    super().__init__()
    self.agent = CodeAgent(knowledge_dir="knowledge", cache_dir=".agent_memory")
    chat_log.prune()
    # 重開桌寵時接著今天的對話（載入今天最後幾句）
    self.chat_history: list[tuple[str, str]] = chat_log.recent_chat()
    self.last_proactive_notify_at: datetime | None = None
    self.last_counted_proactive_at: datetime | None = None   # 算冷卻時間用（打招呼不算）
    self.auto_worker = None
    self.brief_worker = None
    self.started_at = datetime.now()
    self.last_user_at: datetime | None = None
    self.talk_worker = None
    self.greet_tried_on: date | None = None   # 這次開著的期間，哪一天已經試過打招呼（寫壞了也不一直重試）
    for r in reversed(chat_log.read_day(date.today())):   # 今天稍早最後一次互動的時間（重開桌寵時接續）
      if r.get("kind") == "chat":
        t = datetime.strptime(r["time"], "%Y-%m-%d %H:%M:%S")
        if r.get("role") == "user" and self.last_user_at is None:
          self.last_user_at = t
        if r.get("proactive") and self.last_proactive_notify_at is None:
          self.last_proactive_notify_at = t
        if r.get("proactive") and r.get("proactive") != "greet" and self.last_counted_proactive_at is None:
          self.last_counted_proactive_at = t
    self.cache_max_age_days = 7
    self.startup_idle_seconds = 5 * 60

    self.classify_ctrl = ProactiveClassifyController(
        call_llm=self.agent.call_llm,
        max_age_days=self.cache_max_age_days,
    )

    self.chat_dialog = ChatDialog(self)
    self.chat_dialog.send_requested.connect(self.handle_user_message)
    if self.chat_history:
      self.chat_dialog.append_message("Evernight", "（接續今天稍早的對話）")
      for role, content in self.chat_history:
        self.chat_dialog.append_message("你" if role == "user" else "Evernight", content)
    else:
      self.chat_dialog.append_message(
          "Evernight", "嗨！你可以點我聊天、問問題，或叫我幫你寫程式。"
      )

    self.dragging = False
    self.moved_during_drag = False
    self.drag_offset = QPoint()
    self.worker = None
    self.learn_worker = None
    self.diary_worker = None
    self.diary_manual = False
    diary.ensure_persona()
    briefing.ensure_config()
    self.initUI()
    self._init_proactive_timer()

  def initUI(self):
    self.setWindowFlags(
        Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.WindowStaysOnTopHint
        | Qt.WindowType.SubWindow
    )
    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    self.resize(150, 220)

    screen = QApplication.primaryScreen().geometry()
    self.move(screen.width() - 250, screen.height() - 350)

    # 頭上氣泡只顯示短狀態提示，完整回覆統一在 ChatDialog 顯示
    self.speech_label = QLabel("點我聊天 / 右鍵開選單", self)
    self.speech_label.setGeometry(5, 0, 140, 65)
    self.speech_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    self.speech_label.setWordWrap(True)
    self.speech_label.setStyleSheet("""
        background-color: rgba(255, 255, 255, 230);
        color: #333333;
        border: 2px solid #555555;
        border-radius: 10px;
        font-family: 'Microsoft JhengHei';
        font-size: 11px;
        font-weight: bold;
        padding: 4px;
    """)

    self.label = QLabel(self)
    self.label.setGeometry(0, 70, 150, 150)
    self.label.setScaledContents(True)

    # 會動的素材（pet_motion.json 的 sprite_dir）；讀不到就退回原本的 GIF
    self.motion = None
    try:
      self.motion = pet_motion.PetMotion(self, self.label, is_paused=self._motion_paused,
                                         activity=self.current_activity)
      return
    except (OSError, ValueError, KeyError) as e:
      print(f"[MOTION] 動作素材讀不到，改用原本的 GIF：{e!r}", flush=True)

    image_path = "pgif/Evernight.gif"
    if os.path.exists(image_path):
      self.movie = QMovie(image_path)
      self.label.setMovie(self.movie)
      self.movie.start()
    else:
      self.label.setText("🤖")
      self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)

  def _motion_paused(self) -> bool:
    """聊天視窗開著：不要自己飄走，也不躲、不跟"""
    return self.chat_dialog.isVisible()

  def current_activity(self) -> str | None:
    """現在在做什麼（只讀背景工作的狀態，不改它們）；對應的動作在 pet_motion.json 的 activity_anims"""
    running = lambda w: w is not None and w.isRunning()
    if running(self.worker):
      return getattr(self.worker, "kind", "chat")
    for w, key in ((self.diary_worker, "diary"), (self.brief_worker, "briefing"),
                   (self.learn_worker, "learn"), (self.auto_worker, "autonomy"), (self.talk_worker, "talk")):
      if running(w):
        return key
    return None

  def _init_proactive_timer(self):
    # 每 10 秒檢查一次 3 分鐘確認是否逾時（不卡 UI）
    self.timeout_timer = QTimer(self)
    self.timeout_timer.setInterval(10 * 1000)
    self.timeout_timer.timeout.connect(self._check_classify_timeout)
    self.timeout_timer.start()

    # 每 60 分鐘巡檢一次，但開機先待機一段時間不立刻執行
    self.proactive_timer = QTimer(self)
    self.proactive_timer.setInterval(60 * 60 * 1000)
    self.proactive_timer.timeout.connect(
        lambda: self.start_classify_batch(
            trigger_source="定時巡檢", manual_request=False
        )
    )
    QTimer.singleShot(
        self.startup_idle_seconds * 1000, self._start_periodic_classify_timer
    )

    # 自主學習：每 LEARN_INTERVAL_HOURS 小時一次，桌寵在忙就跳過這一輪
    self.learn_timer = QTimer(self)
    self.learn_timer.setInterval(int(LEARN_INTERVAL_HOURS * 60 * 60 * 1000))
    self.learn_timer.timeout.connect(lambda: self.start_learning(manual=False))
    self.learn_timer.start()

    # 主動說話：開機 1 分鐘後送上今天的簡報（一天一次，取代打招呼），之後每 5 分鐘看要不要主動開話題
    QTimer.singleShot(60 * 1000, self.maybe_greet)
    self.talk_timer = QTimer(self)
    self.talk_timer.setInterval(5 * 60 * 1000)
    self.talk_timer.timeout.connect(self.maybe_open_topic)
    self.talk_timer.start()

    # 自主時間：開機待機一段時間後開始，之後每 AUTONOMY_MINUTES 分鐘一次（在忙就跳過）
    self.auto_timer = QTimer(self)
    self.auto_timer.setInterval(auto.AUTONOMY_MINUTES * 60 * 1000)
    self.auto_timer.timeout.connect(lambda: self.start_autonomy(manual=False))
    QTimer.singleShot(self.startup_idle_seconds * 1000, self.auto_timer.start)

    # 日記：每 15 分鐘看一次，閒著而且有前幾天還沒寫的日記就補寫
    self.diary_timer = QTimer(self)
    self.diary_timer.setInterval(15 * 60 * 1000)
    self.diary_timer.timeout.connect(self.maybe_write_diary)
    QTimer.singleShot((self.startup_idle_seconds + 60) * 1000, self._start_diary_timer)

  def _start_diary_timer(self):
    self.maybe_write_diary()
    self.diary_timer.start()

  def _busy(self, exclude=None) -> bool:
    """exclude：剛做完、正在發「完成」訊號的那個背景工作（它的執行緒可能還沒完全結束，不算在忙）"""
    workers = [self.worker, self.learn_worker, self.diary_worker, self.talk_worker, self.auto_worker,
               self.brief_worker]
    return self.classify_ctrl.is_waiting_user() or any(
        w is not None and w is not exclude and w.isRunning() for w in workers)

  def maybe_write_diary(self):
    if self._busy():
      return
    day = diary.day_to_catch_up()
    if day is not None:
      self.start_diary(day, manual=False)

  def start_diary(self, day, manual: bool = False):
    if self._busy():
      if manual:
        self.speech_label.setText("正在忙，晚點再寫日記")
      return
    self.diary_manual = manual
    self.speech_label.setText(f"📔 正在寫 {day:%m/%d} 的日記...")
    self.diary_worker = DiaryWorkerThread(self.agent, day)
    self.diary_worker.done_signal.connect(self.on_diary_done)
    self.diary_worker.start()

  def on_diary_done(self, msg: str, text: str):
    self.speech_label.setText(msg)
    if self.diary_manual and text:
      self.show_latest_diary()

  def show_latest_diary(self):
    got = diary.latest_diary()
    self.open_chat_dialog()
    if got is None:
      self.chat_dialog.append_message("Evernight", "我還沒有寫過日記喔。")
    else:
      day, text = got
      self.chat_dialog.append_message(f"Evernight 的日記（{day}）", text)

  def start_learning(self, manual: bool = False):
    busy = self._busy()
    if busy:
      print("[LEARN] 桌寵正在忙，這輪自主學習跳過", flush=True)
      if manual:
        self.speech_label.setText("正在忙，晚點再去學")
      return
    self.speech_label.setText("🌐 自己去學新東西中...")
    self.learn_worker = LearnWorkerThread(self.agent)
    self.learn_worker.done_signal.connect(self.on_learn_done)
    self.learn_worker.start()

  # ───────── 主動說話 ─────────
  def _recent_user_texts(self) -> list[str]:
    return [c for r, c in self.chat_history if r == "user"][-5:]

  def _why_not_talk(self, busy: bool | None = None) -> str:
    return talk.why_not_talk(datetime.now(), busy=self._busy() if busy is None else busy,
                             last_proactive=self.last_proactive_notify_at, last_user=self.last_user_at,
                             last_counted=self.last_counted_proactive_at)

  def _can_talk(self, what: str = "", busy: bool | None = None) -> bool:
    why = self._why_not_talk(busy)
    if why and what:
      print(f"[TALK] 不{what}：{why}", flush=True)
    return not why

  def _start_talk(self, prompt: str, kind: str):
    self.talk_worker = TalkWorkerThread(self.agent, prompt, kind)
    self.talk_worker.text_signal.connect(self.on_talk)
    self.talk_worker.start()

  def on_learn_done(self, msg: str, result):
    self.speech_label.setText(msg)
    articles = (result or {}).get("articles") or []
    if articles and self._can_talk("分享學到的文章", busy=self._busy(exclude=self.learn_worker)):
      art = talk.choose_share(articles, self._recent_user_texts())
      self._start_talk(talk.share_prompt(diary.persona_block(), art, self._recent_user_texts()), "share")

  def _greeted_today(self) -> bool:
    return any(r.get("proactive") == "greet" for r in chat_log.read_day(date.today()))

  def maybe_greet(self):
    if self._busy() or self._greeted_today() or self.greet_tried_on == date.today():
      return
    self.greet_tried_on = date.today()
    self.speech_label.setText("📰 整理今天的簡報中...")
    self.brief_worker = BriefingWorkerThread(self.agent, self._user_texts_recent_days())
    self.brief_worker.done_signal.connect(self.on_briefing_done)
    self.brief_worker.start()

  def _user_texts_recent_days(self, days: int = 2) -> list[str]:
    out = []
    for i in range(days - 1, -1, -1):
      out += [r.get("text", "") for r in chat_log.read_day(date.today() - timedelta(days=i))
              if r.get("kind") == "chat" and r.get("role") == "user"]
    return out[-8:]

  def on_briefing_done(self, res: dict):
    if not res.get("has_articles"):   # 沒網路、知識庫也沒新文章：退回一般打招呼
      y = date.today() - timedelta(days=1)
      y_user = [r.get("text", "") for r in chat_log.read_day(y)
                if r.get("kind") == "chat" and r.get("role") == "user"]
      self._start_talk(talk.greet_prompt(diary.persona_block(), diary.read_diary(y), y_user, date.today()), "greet")
      return
    self.last_proactive_notify_at = datetime.now()   # 算「還沒被回」，但和打招呼一樣不算冷卻時間
    short = res.get("opener") or "我整理好今天的簡報了。"
    self.chat_history.append(("assistant", short))   # 對話歷史只記開場，不塞整份簡報
    chat_log.append("assistant", short, extra={"proactive": "greet", "briefing": res.get("path", "")})
    self.chat_dialog.append_message("Evernight", res["text"])
    if not self.chat_dialog.isVisible():
      self.chat_dialog.show()   # 只顯示，不搶走使用者正在用的視窗
    self.speech_label.setText("📰 今天的簡報整理好了")

  def show_today_briefing(self):
    text = briefing.read(date.today())
    self.open_chat_dialog()
    if text:
      self.chat_dialog.append_message("Evernight", text)
    elif self.brief_worker is not None and self.brief_worker.isRunning():
      self.chat_dialog.append_message("Evernight", "簡報還在整理中，等我一下。")
    else:
      self.chat_dialog.append_message("Evernight", "今天還沒有簡報（可能沒網路，或知識庫裡沒有新文章）。")

  def maybe_open_topic(self):
    if not self._greeted_today() and self.greet_tried_on != date.today():
      self.maybe_greet()
      return
    last = self.last_user_at or self.started_at
    if not talk.should_open_topic(datetime.now(), last) or not self._can_talk("主動開話題"):
      return
    titles = [t for _, t, _ in diary.learned_articles(date.today())]
    self._start_talk(talk.topic_prompt(diary.persona_block(), titles, self._recent_user_texts()), "topic")

  def on_talk(self, text: str, kind: str):
    if not text:
      return
    self.last_proactive_notify_at = datetime.now()
    if kind != "greet":
      self.last_counted_proactive_at = self.last_proactive_notify_at
    self.chat_history.append(("assistant", text))
    chat_log.append("assistant", text, extra={"proactive": kind})
    self.chat_dialog.append_message("Evernight", text)
    if not self.chat_dialog.isVisible():
      self.chat_dialog.show()   # 只顯示，不搶走使用者正在打字的視窗
    self.speech_label.setText("💬 " + (text[:16] + "…" if len(text) > 16 else text))

  # ───────── 自主時間 ─────────
  def start_autonomy(self, manual: bool = False):
    if self._busy():
      print("[AUTO] 桌寵正在忙，這次自主時間跳過", flush=True)
      if manual:
        self.speech_label.setText("正在忙，晚點再說")
      return
    can_chat = self._can_talk(busy=False)
    self.speech_label.setText("💭 想想接下來要做什麼...")
    self.auto_worker = AutonomyWorkerThread(self.agent, self.last_user_at, can_chat)
    self.auto_worker.thought_signal.connect(lambda t: self.speech_label.setText("💭 " + t))
    self.auto_worker.done_signal.connect(self.on_autonomy_done)
    self.auto_worker.start()

  def on_autonomy_done(self, res: dict):
    action = res.get("action")
    if action == "chat":
      if self._can_talk("找你聊天", busy=self._busy(exclude=self.auto_worker)):
        titles = [t for _, t, _ in diary.learned_articles(date.today())]
        self._start_talk(talk.topic_prompt(diary.persona_block(), titles, self._recent_user_texts()), "topic")
      return
    self.speech_label.setText(res.get("line", ""))
    arts = res.get("articles") or []
    if action == "search" and arts and self._can_talk("分享自己查到的東西", busy=self._busy(exclude=self.auto_worker)):
      art = talk.choose_share(arts, self._recent_user_texts())
      self._start_talk(talk.share_prompt(diary.persona_block(), art, self._recent_user_texts()), "share")

  def _start_periodic_classify_timer(self):
    self.start_classify_batch(
        trigger_source="待機後巡檢", manual_request=False
    )
    self.proactive_timer.start()

  def _apply_classify_outcome(self, outcome: dict | None):
    if not outcome:
      return
    kind = outcome.get("kind")
    msg = outcome.get("message")
    if msg:
      self.open_chat_dialog()
      self.on_assistant_reply(msg)

    if kind == "ASK_USER":
      self.speech_label.setText("請確認資料分類")
    elif kind == "FINISHED":
      self.speech_label.setText("分類整理完成")
    elif kind == "NO_NEW_MANUAL":
      self.speech_label.setText("無新資料待分")

  def _check_classify_timeout(self):
    outcome = self.classify_ctrl.check_timeout()
    if outcome and outcome.get("message"):
      self.on_assistant_reply(outcome["message"])
      self.speech_label.setText("逾時已自動分完")

  def start_classify_batch(
      self, trigger_source: str = "手動整理", manual_request: bool = False
  ):
    outcome = self.classify_ctrl.trigger_batch(
        trigger_source=trigger_source, manual_request=manual_request
    )
    self._apply_classify_outcome(outcome)

  def open_chat_dialog(self):
    self.chat_dialog.show()
    self.chat_dialog.raise_()
    self.chat_dialog.activateWindow()

  def handle_user_message(self, text: str):
    msg = text.strip()
    if not msg:
      return
    self.last_user_at = datetime.now()
    if self.motion:
      self.motion.note_activity()

    if self.classify_ctrl.is_waiting_user():
      self.open_chat_dialog()
      self._remember("user", msg)
      self.chat_dialog.append_message("你", msg)
      outcome = self.classify_ctrl.handle_user_reply(msg)
      self._apply_classify_outcome(outcome)
      return

    if is_manual_classify_command(msg):
      self.open_chat_dialog()
      self._remember("user", msg)
      self.chat_dialog.append_message("你", msg)
      self.start_classify_batch(
          trigger_source="對話指令觸發", manual_request=True
      )
      return

    if self.worker and self.worker.isRunning():
      self.speech_label.setText("處理中，請稍候...")
      return

    self.open_chat_dialog()
    self._remember("user", msg)
    self.chat_dialog.append_message("你", msg)
    self.chat_dialog.set_busy(True, "處理中...")

    self.worker = AgentWorkerThread(self.agent, msg, self.chat_history)
    self.worker.status_signal.connect(self.update_status)
    self.worker.reply_signal.connect(self.on_assistant_reply)
    self.worker.finished_signal.connect(self.on_worker_finished)
    self.worker.start()

  def _remember(self, role: str, text: str):
    """記進這次的對話歷史，也存進當天的對話紀錄檔"""
    self.chat_history.append((role, text))
    chat_log.append(role, text)

  def on_assistant_reply(self, reply_text: str):
    self._remember("assistant", reply_text)
    self.chat_dialog.append_message("Evernight", reply_text)

  def on_worker_finished(self, status_text: str):
    self.speech_label.setText(status_text)
    self.chat_dialog.set_busy(False, "待機中")

  def mousePressEvent(self, event):
    if event.button() == Qt.MouseButton.LeftButton:
      self.dragging = True
      self.moved_during_drag = False
      self.drag_offset = event.globalPosition().toPoint() - self.pos()
      event.accept()

  def mouseMoveEvent(self, event):
    if self.dragging and event.buttons() == Qt.MouseButton.LeftButton:
      next_pos = event.globalPosition().toPoint() - self.drag_offset
      if (next_pos - self.pos()).manhattanLength() > 4:
        if not self.moved_during_drag and self.motion:
          self.motion.on_drag()   # 第一次確定是拖曳：換成被抓的動作
        self.moved_during_drag = True
      self.move(next_pos)
      event.accept()

  def mouseReleaseEvent(self, event):
    if event.button() == Qt.MouseButton.LeftButton:
      was_click = self.dragging and not self.moved_during_drag
      if self.dragging and self.motion:
        self.motion.on_release(was_click)   # 點擊：開心揮手；拖完放開：沉一下再浮回來
      self.dragging = False
      self.moved_during_drag = False
      event.accept()
      if was_click:
        self.open_chat_dialog()

  def contextMenuEvent(self, event):
    menu = QMenu(self)
    menu.setStyleSheet("""
        QMenu {
            background-color: #ffffff;
            border: 1px solid #cccccc;
            font-family: 'Microsoft JhengHei';
            font-size: 12px;
        }
        QMenu::item {
            padding: 6px 20px;
        }
        QMenu::item:selected {
            background-color: #007acc;
            color: white;
        }
    """)

    action_chat = menu.addAction("💬 開啟聊天對話框...")
    action_agent_cmd = menu.addAction("🪄 快速輸入單行指令...")
    action_maintain = menu.addAction("🧹 立即清理與分類網路資料")
    action_learn = menu.addAction("🌐 立即學習一次")
    action_diary = menu.addAction("📔 寫今天的日記")
    action_read = menu.addAction("📔 看最新日記")
    action_auto = menu.addAction("💭 讓它自己決定做什麼")
    action_brief = menu.addAction("📰 看今天的簡報")
    menu.addSeparator()
    action_quit = menu.addAction("❌ 關閉桌寵")

    chosen = menu.exec(event.globalPos())

    if chosen == action_chat:
      self.open_chat_dialog()
    elif chosen == action_agent_cmd:
      text, ok = QInputDialog.getText(
          self, "AI Agent 任務輸入", "請告訴 Evernight 你想做什麼："
      )
      if ok and text.strip():
        self.handle_user_message(text.strip())
    elif chosen == action_maintain:
      self.start_classify_batch(trigger_source="手動整理", manual_request=True)
    elif chosen == action_learn:
      self.start_learning(manual=True)
    elif chosen == action_diary:
      self.start_diary(date.today(), manual=True)
    elif chosen == action_read:
      self.show_latest_diary()
    elif chosen == action_auto:
      self.start_autonomy(manual=True)
    elif chosen == action_brief:
      self.show_today_briefing()
    elif chosen == action_quit:
      if self.motion:
        self.motion.close()   # 桌面上的假資料夾也一起關掉
      QApplication.quit()

  def update_status(self, status_msg: str):
    self.speech_label.setText(status_msg)
    self.chat_dialog.set_busy(True, status_text=status_msg)


if __name__ == "__main__":
  app = QApplication(sys.argv)
  pet = DesktopPet()
  pet.show()
  sys.exit(app.exec())