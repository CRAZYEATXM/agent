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
from kb_ingest import filter_web_entries_for_kb, save_filtered_web_to_knowledge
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
        # main.py 內部的程式流程維持原樣不動
        self.agent.run(
            self.user_text,
            max_steps=10,
            history_context=history_ctx,
        )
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
    self.chat_history: list[tuple[str, str]] = []
    self.last_proactive_notify_at: datetime | None = None
    self.proactive_cooldown = timedelta(minutes=180)
    self.cache_max_age_days = 7
    self.startup_idle_seconds = 5 * 60

    self.classify_ctrl = ProactiveClassifyController(
        call_llm=self.agent.call_llm,
        max_age_days=self.cache_max_age_days,
    )

    self.chat_dialog = ChatDialog(self)
    self.chat_dialog.send_requested.connect(self.handle_user_message)
    self.chat_dialog.append_message(
        "Evernight", "嗨！你可以點我聊天、問問題，或叫我幫你寫程式。"
    )

    self.dragging = False
    self.moved_during_drag = False
    self.drag_offset = QPoint()
    self.worker = None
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

    image_path = "pgif/Evernight.gif"
    if os.path.exists(image_path):
      self.movie = QMovie(image_path)
      self.label.setMovie(self.movie)
      self.movie.start()
    else:
      self.label.setText("🤖")
      self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)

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

    if self.classify_ctrl.is_waiting_user():
      self.open_chat_dialog()
      self.chat_history.append(("user", msg))
      self.chat_dialog.append_message("你", msg)
      outcome = self.classify_ctrl.handle_user_reply(msg)
      self._apply_classify_outcome(outcome)
      return

    if is_manual_classify_command(msg):
      self.open_chat_dialog()
      self.chat_history.append(("user", msg))
      self.chat_dialog.append_message("你", msg)
      self.start_classify_batch(
          trigger_source="對話指令觸發", manual_request=True
      )
      return

    if self.worker and self.worker.isRunning():
      self.speech_label.setText("處理中，請稍候...")
      return

    self.open_chat_dialog()
    self.chat_history.append(("user", msg))
    self.chat_dialog.append_message("你", msg)
    self.chat_dialog.set_busy(True, "處理中...")

    self.worker = AgentWorkerThread(self.agent, msg, self.chat_history)
    self.worker.status_signal.connect(self.update_status)
    self.worker.reply_signal.connect(self.on_assistant_reply)
    self.worker.finished_signal.connect(self.on_worker_finished)
    self.worker.start()

  def on_assistant_reply(self, reply_text: str):
    self.chat_history.append(("assistant", reply_text))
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
        self.moved_during_drag = True
      self.move(next_pos)
      event.accept()

  def mouseReleaseEvent(self, event):
    if event.button() == Qt.MouseButton.LeftButton:
      was_click = self.dragging and not self.moved_during_drag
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
    elif chosen == action_quit:
      QApplication.quit()

  def update_status(self, status_msg: str):
    self.speech_label.setText(status_msg)
    self.chat_dialog.set_busy(True, status_text=status_msg)


if __name__ == "__main__":
  app = QApplication(sys.argv)
  pet = DesktopPet()
  pet.show()
  sys.exit(app.exec())