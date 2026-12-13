from datetime import datetime
import re
from typing import Any, Callable

from kb_classify import WebClassifySession

_MANUAL_CLASSIFY_RE = re.compile(
    r"(分類|整理).*(網路資料|暫存|知識|網頁|web_auto)|^(立刻|馬上|幫我)?(分類|整理網路資料)$"
)


def is_manual_classify_command(text: str) -> bool:
  return bool(_MANUAL_CLASSIFY_RE.search((text or "").strip()))


class ProactiveClassifyController:
  """獨立管理背景巡檢、批次分類確認會話與逾時自動接手"""

  def __init__(
      self,
      call_llm: Callable[[str], str] | None = None,
      max_age_days: int = 7,
      confirm_timeout_seconds: int = 180,
  ):
    self.session = WebClassifySession(
        call_llm=call_llm,
        max_age_days=max_age_days,
        confirm_timeout_seconds=confirm_timeout_seconds,
    )

  def is_waiting_user(self) -> bool:
    return self.session.is_waiting()

  def trigger_batch(
      self,
      trigger_source: str = "定時巡檢",
      manual_request: bool = False,
      now: datetime | None = None,
  ) -> dict[str, Any]:
    """
    觸發一批資料整理。
    回傳 {"kind": "NONE" | "ASK_USER" | "FINISHED" | "ALREADY_WAITING" | "NO_NEW_MANUAL", "message": ...}
    """
    if self.session.is_waiting():
      if manual_request:
        return {
            "kind": "ALREADY_WAITING",
            "message": (
                "目前已經有一批網路資料在等你確認分類囉，可以直接回覆「可以」、修改主題，"
                "或回「自動分完」。"
            ),
        }
      return {"kind": "NONE", "message": None}

    outcome = self.session.start_batch(trigger_source=trigger_source, now=now)
    action = outcome.get("action")
    msg = outcome.get("message")

    if msg:
      kind = "ASK_USER" if action == "ASK_USER" else "FINISHED"
      return {"kind": kind, "message": msg}

    if manual_request and action in ("NO_NEW_WORK", "NO_WORK"):
      return {
          "kind": "NO_NEW_MANUAL",
          "message": "目前 `web_auto.md` 裡沒有還沒分類過的新資料喔。",
      }

    return {"kind": "NONE", "message": None}

  def handle_user_reply(
      self, reply_text: str, now: datetime | None = None
  ) -> dict[str, Any] | None:
    if not self.session.is_waiting():
      return None
    outcome = self.session.handle_user_reply(reply_text, now=now)
    if not outcome:
      return None
    action = outcome.get("action")
    kind = "ASK_USER" if action == "ASK_USER" else "FINISHED"
    return {"kind": kind, "message": outcome.get("message")}

  def check_timeout(self, now: datetime | None = None) -> dict[str, Any] | None:
    outcome = self.session.poll_timeout(now=now)
    if not outcome:
      return None
    return {"kind": "FINISHED", "message": outcome.get("message")}