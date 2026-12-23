"""桌寵的「動」：播動畫、決定現在要做什麼、移動視窗。

分成兩層：
  - MotionBrain：純邏輯（不用 Qt），決定狀態、要播哪個動作、往哪裡飄。
  - PetMotion：Qt 這層，負責計時器、讀游標位置、讀素材圖、移動視窗、假資料夾小視窗。

狀態一覽：
  一般    idle 待機 / float 閒晃 / sleep 睡覺 / happy 被點、偶爾揮手
  被碰    drag 被抓 / drop 放開
  做事    work（播哪個動作由桌寵告訴它：寫程式、看報告、學東西、寫日記、想事情）
  社恐    shy 摀臉 → hide 變透明 → peek 偷看；sneak 偷偷跟著游標
  偷東西  carry 扛著假資料夾 / fetch 飛去收回假資料夾
  ※ 假資料夾只是畫在畫面上的圖示，不讀、不改、不移動任何真正的檔案。

所有速度、距離、時間、機率都在 pet_motion.json（第一次執行自動建立；缺的欄位用預設值補）。

單獨執行 `python pet_motion.py` 只看動作（不載入模型）：
  左鍵點/拖曳試試；先點一下讓它取得焦點，再按
  1 寫程式 2 看報告 3 學東西 4 寫日記 5 想事情 0 停止做事
  F 馬上偷一次資料夾  S 馬上開始偷偷跟著游標  右鍵 關閉
"""
from __future__ import annotations

import json
import math
import os
import random

CONFIG_PATH = "pet_motion.json"
DEFAULT_CONFIG = {
    "sprite_dir": "sprites/ghost",      # 素材資料夾：裡面有 anims.json、每個動作的子資料夾、folder_icon.png
    "tick_ms": 33,                       # 多久更新一次（約 30fps）

    # 閒晃
    "wander": True,                      # 要不要自己閒晃
    "speed_px_per_sec": 60,
    "wander_every_sec": [8, 20],         # 待機多久之後出發閒晃（隨機挑）
    "wander_area": "bottom",             # bottom：只在螢幕下方一條帶狀區域；anywhere：整個螢幕
    "bottom_band_px": 160,
    "sleep_after_min": 15,               # 多久沒互動就睡著
    "wave_chance_per_min": 0.3,          # 待機時，每分鐘有多少機率鼓起勇氣揮手

    # 社恐：游標靠近就躲
    "shy": True,
    "near_px": 110,                      # 游標離牠多近、而且在動 → 害羞躲起來
    "far_px": 220,                       # 游標離開超過這個距離…
    "recover_sec": 2.5,                  # …持續這麼久，才敢出來
    "shy_cooldown_sec": 6,               # 剛恢復後，多久內不會再被嚇到

    # 社恐：太久沒理牠，偷偷跟著游標
    "follow": True,
    "follow_after_min": 5,               # 多久沒互動才開始跟
    "follow_cooldown_min": 3,            # 跟完一次之後，多久後才會再跟
    "follow_gap_px": 140,                # 跟在游標後面多遠
    "sneak_speed_px_per_sec": 45,
    "sneak_max_sec": 40,                 # 最多跟多久
    "approach_px_per_sec": 250,          # 游標以這個速度朝牠衝過來 → 被發現，嚇得躲起來

    # 偷資料夾（純視覺）
    "steal": True,
    "steal_every_min": [20, 45],         # 多久偷一次（隨機挑）
    "folder_stay_sec": 90,               # 假資料夾放在桌面上多久後，牠自己收走

    # 做事中要播的動作：key 由桌寵告訴它（desktop_pet.py 的 current_activity）
    "activity_anims": {
        "task": "work_code",
        "chat": "think",
        "learn": "work_learn",
        "diary": "work_diary",
        "briefing": "work_report",
        "autonomy": "think",
        "talk": "think",
    },
}


def load_config(path: str = CONFIG_PATH) -> dict:
  """讀設定檔；沒有就建一份預設的。缺的欄位用預設值補（舊設定檔不會壞）"""
  cfg = json.loads(json.dumps(DEFAULT_CONFIG))
  if os.path.exists(path):
    try:
      with open(path, encoding="utf-8") as f:
        user = json.load(f)
      for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
          cfg[k].update(v)
        else:
          cfg[k] = v
    except (OSError, json.JSONDecodeError) as e:
      print(f"[MOTION] 設定檔讀不了，用預設值：{e!r}", flush=True)
  else:
    try:
      with open(path, "w", encoding="utf-8") as f:
        json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
    except OSError:
      pass
  return cfg


# 只播一次的動作 → 播完接著做什麼
ONE_SHOT_NEXT = {"drop": "idle", "happy": "idle", "shy": "hide", "hide": "peek"}
# 狀態 → 動畫名稱（沒列的就是同名）
STATE_ANIM = {"fetch": "float"}


class MotionBrain:
  """決定現在的狀態與移動（不碰 Qt，方便單獨檢查邏輯）。

  座標：pos 是視窗左上角；center 是幽靈身體中心（螢幕座標）；cursor 是游標（螢幕座標）。
  bounds = (左, 上, 右, 下) 是視窗左上角能去的範圍。
  """

  def __init__(self, cfg: dict, anim_ms: dict[str, int], rng: random.Random | None = None):
    self.cfg = cfg
    self.anim_ms = anim_ms               # 每個動作播一輪要多久（毫秒）
    self.rng = rng or random.Random()
    self.state = "idle"
    self.state_ms = 0
    self.work_anim = "idle"              # 做事中要播的動作
    self.facing = 1                      # 1 面向右、-1 面向左
    self.target: tuple[float, float] | None = None
    self.idle_ms = 0                     # 距離上次有人互動多久
    self.events: list[tuple] = []        # 給 Qt 那層處理的事件：("drop_folder",) / ("pickup_folder",)
    self.folder_out = False              # 桌面上現在有沒有假資料夾
    self._carry_drops = False            # 這趟 carry 到了要不要放下資料夾
    self._next_wander_ms = self._pick(self.cfg["wander_every_sec"]) * 1000
    self._next_steal_ms = self._pick(self.cfg["steal_every_min"]) * 60000
    self._steal_clock = 0
    self._far_ms = 0                     # 偷看時，游標已經離開多久
    self._shy_cool_ms = 0                # 還要多久才會再被嚇到
    self._follow_cool_ms = 0
    self._prev_cursor = None
    self._cursor_moving_ms = 99999       # 距離游標上次移動多久

  def _pick(self, rng_pair) -> float:
    lo, hi = rng_pair
    return self.rng.uniform(lo, hi)

  def _set(self, state: str):
    if state != self.state:
      self.state = state
      self.state_ms = 0

  @property
  def anim(self) -> str:
    if self.state == "work":
      return self.work_anim
    return STATE_ANIM.get(self.state, self.state)

  # ── 外部事件 ──
  def note_activity(self):
    """有互動（點它、跟它聊天）：重算多久沒理它；睡著的話叫醒；偷跟到一半就停"""
    self.idle_ms = 0
    if self.state in ("sleep", "sneak"):
      self._set("idle")

  def on_drag(self):
    self.target = None
    self.note_activity()
    self._set("drag")

  def on_release(self, was_click: bool):
    self.note_activity()
    self._set("happy" if was_click else "drop")

  def fetch_folder(self, window_pos_at_folder: tuple[float, float]):
    """假資料夾被點了（或放太久）：飛過去收走"""
    if not self.folder_out or self.state in ("drag", "fetch"):
      return
    self.target = window_pos_at_folder
    self._set("fetch")

  def steal_now(self):
    self._steal_clock = self._next_steal_ms

  def follow_now(self):
    self.idle_ms = max(self.idle_ms, int(self.cfg["follow_after_min"] * 60000))
    self._follow_cool_ms = 0

  # ── 每一格 ──
  def tick(self, dt: int, pos, bounds, paused: bool, activity_anim: str | None = None,
           cursor=None, center=None):
    """推進一格。回傳視窗要移到的新位置（不用動就回傳 None）"""
    self.state_ms += dt
    self.idle_ms += dt
    self._steal_clock += dt
    self._shy_cool_ms = max(0, self._shy_cool_ms - dt)
    self._follow_cool_ms = max(0, self._follow_cool_ms - dt)
    approach = self._read_cursor(dt, cursor, center)
    dist = self._dist(cursor, center)
    s = self.state

    if s == "drag":
      return None

    # 只播一次的動作：播完接下一個
    if s in ONE_SHOT_NEXT:
      if self.state_ms >= self.anim_ms.get(s, 0):
        nxt = ONE_SHOT_NEXT[s]
        self._set(nxt)
        if s == "drop":                    # 被拖到範圍外：飄回來
          inside = self._clamp(pos, bounds)
          if inside != tuple(pos):
            self.target = inside
            self._set("float")
      return None

    # 做事中：原地播做事的動作（被抓、被點除外）
    if activity_anim and s not in ("carry", "fetch"):
      self.work_anim = activity_anim if activity_anim in self.anim_ms else "think"
      if self.work_anim not in self.anim_ms:
        self.work_anim = "idle"
      self.target = None
      self._set("work")
      return None
    if s == "work":                        # 做完了
      self._set("idle")
      return None

    # 扛資料夾 / 收資料夾：做完這趟才停
    if s in ("carry", "fetch"):
      return self._move_to_target(pos, bounds, dt, self.cfg["speed_px_per_sec"], arrive=self._arrive_trip)

    if paused:                             # 聊天視窗開著：原地待著，也不躲、不跟
      if s in ("float", "sneak", "peek"):
        self.target = None
        self._set("idle")
      return None

    if s == "sleep":
      return None

    # 社恐：偷看中，等游標走遠一陣子才出來
    if s == "peek":
      if dist is not None and dist > self.cfg["far_px"]:
        self._far_ms += dt
        if self._far_ms >= self.cfg["recover_sec"] * 1000:
          self._far_ms = 0
          self._shy_cool_ms = int(self.cfg["shy_cooldown_sec"] * 1000)
          self._set("idle")
      else:
        self._far_ms = 0
      return None

    # 社恐：游標在動、而且靠很近 → 嚇到
    if (self.cfg.get("shy", True) and s in ("idle", "float", "sneak") and self._shy_cool_ms == 0
        and dist is not None and dist < self.cfg["near_px"] and self._cursor_moving_ms < 400):
      self._start_shy()
      return None

    if s == "sneak":
      if approach > self.cfg["approach_px_per_sec"] or self.state_ms >= self.cfg["sneak_max_sec"] * 1000:
        if approach > self.cfg["approach_px_per_sec"]:
          self._start_shy()                # 被發現了
        else:
          self._set("idle")
        self._follow_cool_ms = int(self.cfg["follow_cooldown_min"] * 60000)
        return None
      if cursor is None or center is None:
        return None
      dx, dy = center[0] - cursor[0], center[1] - cursor[1]
      d = math.hypot(dx, dy) or 1
      gap = self.cfg["follow_gap_px"]
      want_center = (cursor[0] + dx / d * gap, cursor[1] + dy / d * gap)
      self.target = self._clamp((pos[0] + want_center[0] - center[0], pos[1] + want_center[1] - center[1]), bounds)
      return self._move_to_target(pos, bounds, dt, self.cfg["sneak_speed_px_per_sec"], arrive=None, keep=True)

    if s == "idle":
      if self.idle_ms >= self.cfg["sleep_after_min"] * 60000:
        self._set("sleep")
        return None
      if (self.cfg.get("steal", True) and not self.folder_out and self._steal_clock >= self._next_steal_ms):
        self._steal_clock = 0
        self._next_steal_ms = self._pick(self.cfg["steal_every_min"]) * 60000
        self.target = self._pick_target(bounds)
        self._carry_drops = True
        self._set("carry")
        return None
      if (self.cfg.get("follow", True) and self._follow_cool_ms == 0 and cursor is not None
          and self.idle_ms >= self.cfg["follow_after_min"] * 60000
          and dist is not None and dist > self.cfg["far_px"] and self._cursor_moving_ms < 1000):
        self._set("sneak")
        return None
      if dt > 0 and self.rng.random() < self.cfg["wave_chance_per_min"] * dt / 60000 and self.state_ms > 3000:
        self._set("happy")
        return None
      if self.cfg.get("wander", True) and self.state_ms >= self._next_wander_ms:
        self.target = self._pick_target(bounds)
        self._next_wander_ms = self._pick(self.cfg["wander_every_sec"]) * 1000
        self._set("float")
      return None

    if s == "float":
      return self._move_to_target(pos, bounds, dt, self.cfg["speed_px_per_sec"], arrive=lambda: self._set("idle"))

    return None

  # ── 小工具 ──
  def _start_shy(self):
    self.target = None
    self._far_ms = 0
    self._set("shy")

  def _arrive_trip(self):
    if self.state == "fetch":                # 到了資料夾旁邊：撿起來、扛走
      self.events.append(("pickup_folder",))
      self.folder_out = False
      self._steal_clock = 0                   # 下一次偷，從收回來之後重新算
      self._carry_drops = False
      self.target = None
      self._set("carry")
      return
    if self._carry_drops:                     # 扛到目的地：放下假資料夾
      self.events.append(("drop_folder",))
      self.folder_out = True
    self._carry_drops = False
    self._set("happy")

  def _move_to_target(self, pos, bounds, dt, speed, arrive, keep=False):
    if self.target is None:
      if self.state == "carry" and not self._carry_drops:   # 撿起來之後：往旁邊飄一小段再結束
        self.target = self._clamp((pos[0] + self.facing * 200, pos[1]), bounds)
      else:
        self._set("idle")
        return None
    tx, ty = self.target
    dx, dy = tx - pos[0], ty - pos[1]
    dist = math.hypot(dx, dy)
    step = speed * dt / 1000
    if abs(dx) > 1:
      self.facing = 1 if dx > 0 else -1
    if dist <= step:
      if not keep:
        self.target = None
        if arrive:
          arrive()
      return (tx, ty)
    return (pos[0] + dx / dist * step, pos[1] + dy / dist * step)

  def _read_cursor(self, dt, cursor, center) -> float:
    """回傳游標朝牠靠近的速度（px/秒；遠離是負的），順便記游標有沒有在動"""
    if cursor is None:
      return 0.0
    approach = 0.0
    if self._prev_cursor is not None:
      vx, vy = cursor[0] - self._prev_cursor[0], cursor[1] - self._prev_cursor[1]
      if abs(vx) + abs(vy) > 1:
        self._cursor_moving_ms = 0
      else:
        self._cursor_moving_ms += dt
      if center is not None and dt > 0:
        tx, ty = center[0] - cursor[0], center[1] - cursor[1]
        d = math.hypot(tx, ty) or 1
        approach = (vx * tx + vy * ty) / d * 1000 / dt
    self._prev_cursor = tuple(cursor)
    return approach

  @staticmethod
  def _dist(a, b):
    if a is None or b is None:
      return None
    return math.hypot(a[0] - b[0], a[1] - b[1])

  def _clamp(self, pos, bounds):
    l, t, r, b = bounds
    return (min(max(pos[0], l), r), min(max(pos[1], t), b))

  def _pick_target(self, bounds):
    l, t, r, b = bounds
    x = self.rng.uniform(l, r)
    if self.cfg.get("wander_area") == "anywhere":
      y = self.rng.uniform(t, b)
    else:
      y = self.rng.uniform(max(t, b - self.cfg["bottom_band_px"]), b)
    return (x, y)


# ───────── Qt 這層 ─────────
try:
  from PyQt6.QtCore import QObject, QPoint, Qt, QTimer
  from PyQt6.QtGui import QCursor, QGuiApplication, QPixmap, QTransform
  from PyQt6.QtWidgets import QLabel, QWidget
except ImportError:   # 沒有 PyQt6 時，MotionBrain 還是可以單獨用
  QObject = object
  QWidget = object


class SpriteSet:
  """讀素材資料夾：anims.json 記每格毫秒數，<動作>/<動作>_<i>.png 是每一格。
  預先縮放成要顯示的大小（不平滑，保持像素感），也預先做好左右翻轉版"""

  def __init__(self, folder: str, size: int):
    with open(os.path.join(folder, "anims.json"), encoding="utf-8") as f:
      self.durations: dict[str, list[int]] = json.load(f)
    flip = QTransform().scale(-1, 1)
    self.frames: dict[str, list[QPixmap]] = {}
    self.flipped: dict[str, list[QPixmap]] = {}
    for name, durs in self.durations.items():
      pics = []
      for i in range(len(durs)):
        pm = QPixmap(os.path.join(folder, name, f"{name}_{i}.png"))
        if pm.isNull():
          raise FileNotFoundError(f"{folder}/{name}/{name}_{i}.png")
        pics.append(pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.FastTransformation))
      self.frames[name] = pics
      self.flipped[name] = [p.transformed(flip) for p in pics]
    self.scale = size / 32                   # 素材是 32x32 畫的
    icon = QPixmap(os.path.join(folder, "folder_icon.png"))
    self.folder_icon = None if icon.isNull() else icon.scaled(
        int(16 * self.scale), int(14 * self.scale), Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation)

  def total_ms(self) -> dict[str, int]:
    return {k: sum(v) for k, v in self.durations.items()}


class FakeFolder(QWidget):
  """桌面上的假資料夾：只是一張圖。點它 → 幽靈飛過來收走。不碰任何真正的檔案"""

  def __init__(self, pixmap, on_click):
    super().__init__(None)
    self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                        | Qt.WindowType.Tool)
    self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    self.setToolTip("（假的資料夾，只是圖案）點我讓幽靈收走")
    self.on_click = on_click
    lab = QLabel(self)
    lab.setPixmap(pixmap)
    lab.resize(pixmap.size())
    self.resize(pixmap.size())

  def mousePressEvent(self, e):
    if e.button() == Qt.MouseButton.LeftButton:
      self.on_click()


class PetMotion(QObject):
  """把 MotionBrain 接到視窗上。

  widget：要移動的視窗；label：放圖的 QLabel；
  is_paused()：回傳 True 時不閒晃、不躲、不跟（例如聊天視窗開著）；
  activity()：回傳目前在做什麼（"task"、"learn"… 或 None），對應的動作在設定檔 activity_anims。
  """

  def __init__(self, widget, label, is_paused=lambda: False, activity=lambda: None, cfg: dict | None = None):
    super().__init__(widget)
    self.cfg = cfg or load_config()
    self.widget = widget
    self.label = label
    self.is_paused = is_paused
    self.activity = activity
    self.size = min(label.width(), label.height())
    self.sprites = SpriteSet(self.cfg["sprite_dir"], self.size)
    self.brain = MotionBrain(self.cfg, self.sprites.total_ms())
    if self.sprites.folder_icon is None:
      self.cfg["steal"] = False
    self.folder = None
    self.label.setScaledContents(False)
    self.label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
    self._anim = None
    self._frame = 0
    self._frame_ms = 0
    self._fpos = (float(widget.x()), float(widget.y()))   # 用小數記位置，慢慢飄才不會卡住
    self.test_activity = None                              # 測試模式按數字鍵用
    self.timer = QTimer(self)
    self.timer.setInterval(int(self.cfg["tick_ms"]))
    self.timer.timeout.connect(self._tick)
    self.timer.start()
    self._show_frame()

  # ── 給桌寵呼叫的事件 ──
  def note_activity(self):
    self.brain.note_activity()

  def on_drag(self):
    self.brain.on_drag()

  def on_release(self, was_click: bool):
    self._fpos = (float(self.widget.x()), float(self.widget.y()))   # 被拖過，從新位置接著算
    self.brain.on_release(was_click)

  # ── 位置換算 ──
  def _body_center_offset(self) -> QPoint:
    """幽靈身體中心相對於視窗左上角的位置（身體在素材 32x32 裡大約是 (16, 15)）"""
    lab = self.label.geometry()
    return QPoint(lab.x() + self.size // 2, lab.y() + lab.height() - self.size + int(15 * self.size / 32))

  def _bounds(self):
    """視窗左上角能去的範圍：視窗所在螢幕扣掉工作列的區域"""
    center = self.widget.frameGeometry().center()
    screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
    g = screen.availableGeometry()
    return (g.left(), g.top(), g.right() - self.widget.width() + 1, g.bottom() - self.widget.height() + 1)

  # ── 每一格 ──
  def _tick(self):
    dt = self.timer.interval()
    if self.brain.state == "drag":
      self._fpos = (float(self.widget.x()), float(self.widget.y()))
    off = self._body_center_offset()
    center = (self._fpos[0] + off.x(), self._fpos[1] + off.y())
    c = QCursor.pos()
    key = self.test_activity or self.activity()
    act_anim = self.cfg["activity_anims"].get(key) if key else None
    new_pos = self.brain.tick(dt, self._fpos, self._bounds(), bool(self.is_paused()),
                              act_anim, (c.x(), c.y()), center)
    if new_pos is not None:
      self._fpos = new_pos
      self.widget.move(int(round(new_pos[0])), int(round(new_pos[1])))
    for ev in self.brain.events:
      self._handle_event(ev[0])
    self.brain.events.clear()
    self._advance_frame(dt)

  def _advance_frame(self, dt):
    name = self.brain.anim if self.brain.anim in self.sprites.frames else "idle"
    if name != self._anim:                 # 換動作：從第一格開始
      self._anim, self._frame, self._frame_ms = name, 0, 0
    else:
      self._frame_ms += dt
      durs = self.sprites.durations[name]
      while self._frame_ms >= durs[self._frame]:
        self._frame_ms -= durs[self._frame]
        self._frame += 1
        if self._frame >= len(durs):
          if name in ONE_SHOT_NEXT:        # 只播一次的停在最後一格（狀態那邊會自己換下一個）
            self._frame, self._frame_ms = len(durs) - 1, 0
            break
          self._frame = 0
    self._show_frame()

  def _show_frame(self):
    name = self._anim or "idle"
    pics = self.sprites.frames if self.brain.facing > 0 else self.sprites.flipped
    self.label.setPixmap(pics[name][min(self._frame, len(pics[name]) - 1)])

  # ── 假資料夾 ──
  def _handle_event(self, kind: str):
    if kind == "drop_folder" and self.sprites.folder_icon is not None:
      if self.folder is None:
        self.folder = FakeFolder(self.sprites.folder_icon, self.fetch_folder)
      off = self._body_center_offset()
      cx = int(self._fpos[0] + off.x())
      bottom = int(self._fpos[1] + self.label.geometry().bottom())
      self.folder.move(cx - self.folder.width() // 2 + self.brain.facing * int(self.size * 0.45),
                       bottom - self.folder.height())
      self.folder.show()
      QTimer.singleShot(int(self.cfg["folder_stay_sec"] * 1000), self.fetch_folder)
    elif kind == "pickup_folder" and self.folder is not None:
      self.folder.hide()

  def fetch_folder(self):
    """假資料夾被點了、或放太久：幽靈飛過去收走"""
    if self.folder is None or not self.folder.isVisible():
      return
    off = self._body_center_offset()
    fc = self.folder.frameGeometry().center()
    target = (fc.x() - off.x(), fc.y() - off.y())
    self.brain.fetch_folder(self._clamp_pos(target))

  def _clamp_pos(self, p):
    l, t, r, b = self._bounds()
    return (min(max(p[0], l), r), min(max(p[1], t), b))

  def close(self):
    if self.folder is not None:
      self.folder.close()


# ───────── 單獨執行：只看動作 ─────────
if __name__ == "__main__":
  import sys
  from PyQt6.QtWidgets import QApplication

  class Demo(QWidget):
    KEYS = {Qt.Key.Key_1: "task", Qt.Key.Key_2: "briefing", Qt.Key.Key_3: "learn",
            Qt.Key.Key_4: "diary", Qt.Key.Key_5: "chat"}

    def __init__(self):
      super().__init__()
      self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                          | Qt.WindowType.SubWindow)
      self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
      self.resize(150, 150)
      g = QGuiApplication.primaryScreen().availableGeometry()
      self.move(g.right() - 250, g.bottom() - 200)
      self.label = QLabel(self)
      self.label.setGeometry(0, 0, 150, 150)
      self.motion = PetMotion(self, self.label)
      self.dragging, self.moved, self.off = False, False, QPoint()

    def keyPressEvent(self, e):
      k = e.key()
      if k in self.KEYS:
        self.motion.test_activity = self.KEYS[k]
        print(f"做事：{self.KEYS[k]}", flush=True)
      elif k == Qt.Key.Key_0:
        self.motion.test_activity = None
        print("停止做事", flush=True)
      elif k == Qt.Key.Key_F:
        self.motion.brain.steal_now()
        print("下一次待機時偷資料夾", flush=True)
      elif k == Qt.Key.Key_S:
        self.motion.brain.follow_now()
        print("開始偷偷跟著游標（游標要在遠處移動）", flush=True)

    def mousePressEvent(self, e):
      if e.button() == Qt.MouseButton.LeftButton:
        self.dragging, self.moved = True, False
        self.off = e.globalPosition().toPoint() - self.pos()
      elif e.button() == Qt.MouseButton.RightButton:
        self.motion.close()
        QApplication.quit()

    def mouseMoveEvent(self, e):
      if self.dragging and e.buttons() == Qt.MouseButton.LeftButton:
        nxt = e.globalPosition().toPoint() - self.off
        if (nxt - self.pos()).manhattanLength() > 4:
          if not self.moved:
            self.motion.on_drag()
          self.moved = True
        self.move(nxt)

    def mouseReleaseEvent(self, e):
      if e.button() == Qt.MouseButton.LeftButton:
        was_click = self.dragging and not self.moved
        self.dragging = False
        self.motion.on_release(was_click)

  app = QApplication(sys.argv)
  d = Demo()
  d.show()
  print(__doc__.split("單獨執行")[1], flush=True)
  sys.exit(app.exec())
