import sys
import os
import re
from PyQt6.QtWidgets import QApplication, QLabel, QWidget, QMenu, QInputDialog
from PyQt6.QtCore import Qt, QPoint, QThread, pyqtSignal
from PyQt6.QtGui import QMovie, QCursor, QAction
from google import genai

# 匯入你的早報模組
import newspapers

class AgentTaskThread(QThread):
    # 💡 增加一個狀態更新的訊號，讓背景可以隨時回報進度
    status_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(str)

    def __init__(self, prompt_text):
        super().__init__()
        self.prompt_text = prompt_text

    def run(self):
        try:
            # 1. 狀態回報：正在找大腦
            self.status_signal.emit("🧠 AI 正在構思與撰寫程式碼...")
            
            client = genai.Client(api_key="AQ.Ab8RN6Jb7l-cbbC6Bg3e4hXYF9TP4C0cOFeCDxMGhMpPufH_5w")
            
            system_prompt = f"""
            你是一個桌上型 AI Agent。使用者會給你一個任意指令，請你撰寫一段完整的 Python 程式碼來完成它。
            注意事項：
            - 可以使用 requests, bs4, os, json, datetime, webbrowser 等常見標準或第三方庫。
            - 程式碼必須完整、可執行。
            - **如果使用者要求「用網頁方式呈現」或「產生報表」，請將內容寫成漂亮的 HTML 檔案（例如存成 'report.html'），並使用 `import webbrowser; webbrowser.open('report.html')` 自動在系統預設瀏覽器中打開它！**
            - 請將最終的執行狀態說明（例如「網頁已成功開啟」等提示訊息），指派給一個名為 `result` 的變數。
            - 請務必將程式碼包在 ```python 與 ``` 之間，不要有多餘的廢話。
            
            使用者指令: {self.prompt_text}
            """
            
            response = client.models.generate_content(
                model='gemini-3.8-flash',
                contents=system_prompt
            )
            
            ai_response = response.text
            
            code_match = re.search(r'```python\s*(.*?)\s*```', ai_response, re.DOTALL)
            if not code_match:
                self.finished_signal.emit("AI 沒有生成可執行的程式碼。")
                return
            
            code_to_run = code_match.group(1)
            
            # 2. 狀態回報：準備執行程式碼
            self.status_signal.emit("⚙️ 程式碼已生成，正在本地執行...")
            
            local_vars = {}
            exec(code_to_run, {"__builtins__": __builtins__}, local_vars)
            
            final_result = local_vars.get("result", "執行完成，但 AI 未指定 result 變數。")
            
            result_msg = f"執行成功！\n{str(final_result)}"
            self.finished_signal.emit(result_msg[:160])
            
        except Exception as e:
            self.finished_signal.emit(f"執行報錯: {str(e)}")

class FetchNewsThread(QThread):
    finished_signal = pyqtSignal(str)

    def run(self):
        try:
            result_msg = newspapers.run_news_pipeline()
            self.finished_signal.emit(result_msg)
        except Exception as e:
            self.finished_signal.emit(f"執行失敗: {str(e)}")

class DesktopPet(QWidget):
    def __init__(self):
        super().__init__()
        self.initUI()
        self.dragging = False
        self.offset = QPoint()

    def initUI(self):
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint | 
            Qt.WindowType.SubWindow
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.resize(150, 220)
        
        screen = QApplication.primaryScreen().geometry()
        self.move(screen.width() - 250, screen.height() - 350)

        # 上方對話氣泡 Label
        self.speech_label = QLabel("點擊右鍵開啟 AI Agent 選單", self)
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

        # 下方桌寵 GIF Label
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

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = True
            self.offset = event.globalPosition().toPoint() - self.pos()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.dragging and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.offset)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = False
            event.accept()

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

        action_news = menu.addAction("📰 執行今日技術早報")
        action_agent_cmd = menu.addAction("🪄 輸入 AI Agent 任意指令...")
        
        menu.addSeparator()
        action_quit = menu.addAction("❌ 關閉桌寵")

        action = menu.exec(event.globalPos())

        if action == action_news:
            self.speech_label.setText("小美稍等！我正在背景統整早報中...")
            self.worker = FetchNewsThread()
            self.worker.finished_signal.connect(self.show_news_result)
            self.worker.start()
            
        elif action == action_agent_cmd:
            text, ok = QInputDialog.getText(self, "AI Agent 任務輸入", "請告訴 Evernight 你想做什麼：")
            if ok and text:
                self.speech_label.setText(f"🧠 準備連接 AI...")
                self.worker = AgentTaskThread(text)
                # 💡 綁定狀態更新與完成訊號
                self.worker.status_signal.connect(self.update_status)
                self.worker.finished_signal.connect(self.show_agent_result)
                self.worker.start()
            
        elif action == action_quit:
            QApplication.quit()

    def update_status(self, status_msg):
        # 即時更新背景進度到對話框
        self.speech_label.setText(status_msg)

    def show_news_result(self, msg):
        if "HIGH VALUE" in msg or "摘要" in msg:
            self.speech_label.setText("✨ 早報已過濾完畢！\n(請至終端機查看詳情)")
        else:
            self.speech_label.setText(msg[:60] + "...")

    def show_agent_result(self, msg):
        self.speech_label.setText(msg)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    pet = DesktopPet()
    pet.show()
    sys.exit(app.exec())