"""桌寵像素素材產生器（原創角色：社恐幽靈，經典白床單造型）
設定：幽靈本該嚇人，牠卻很怕人。游標一靠近就用小手摀臉、變透明躲起來；
你沒在看牠的時候，才偷偷跟在游標後面。
畫布 32x32，輸出放大 4 倍（128x128）的 PNG 影格與 GIF。"""
import os, math
import numpy as np
from PIL import Image

W = H = 32
SCALE = 4
C = {
  "out":   (34, 34, 58),     # 描邊：深藍黑
  "body":  (250, 250, 255),  # 身體：白
  "shade": (206, 212, 232),  # 陰影：淡藍灰
  "shade2": (176, 184, 214), # 更深的陰影（下襬內側）
  "eye":   (24, 24, 40), "white": (255, 255, 255),
  "cheek": (255, 178, 196),
  "sweat": (150, 200, 255), "z": (170, 180, 230),
  "folder": (240, 190, 70), "folder_d": (180, 125, 30),
  "metal": (120, 128, 156), "metal_d": (84, 90, 116), "glow": (190, 230, 255),
  "paper": (255, 255, 250), "ink": (150, 156, 180),
  "book": (214, 120, 140), "book_d": (160, 80, 100), "pencil": (250, 200, 80),
  "lens": (200, 236, 255), "wood": (170, 110, 60),
}
def col(k, a=255): return C[k] + (a,)
def px(img, x, y, k, a=255):
  x, y = int(round(x)), int(round(y))
  if 0 <= x < W and 0 <= y < H: img[y, x] = col(k, a)

def body(img, cx, top, hem=0, lean=0.0, sq=0.0):
  """白床單：上面大圓頂、兩側直直往下、底部 3 個尖尖的波浪（hem 讓波浪左右移動）。
  sq > 0 壓扁變寬、sq < 0 拉長變窄。回傳 (遮罩, 頭頂 y, 底部 y, 半寬)"""
  half = 9.5 * (1 + sq * 0.8)
  height = 24 * (1 - sq)
  bottom = top + height
  mask = np.zeros((H, W), bool)
  for y in range(H):
    for x in range(W):
      yy = y + 0.5
      if yy < top: continue
      sx = cx + lean * (yy - top) / height             # 往前飄時下半身拖在後面
      dx = x + 0.5 - sx
      if yy < top + half:                               # 圓頂
        inside = dx * dx + (yy - top - half) ** 2 <= half * half
      else:
        # 下襬：4 個尖角，用三角波；hem 讓尖角左右滑動
        u = (dx + half) / (2 * half) * 3 + hem
        tri = abs((u % 1) - 0.5) * 2                    # 0 在尖角、1 在凹處
        inside = abs(dx) <= half and yy <= bottom - tri * 4.0
      mask[y, x] = inside
  # 上色：描邊、陰影（右側和下襬）、白色
  for y in range(H):
    for x in range(W):
      if not mask[y, x]: continue
      edge = any(not (0 <= y + j < H and 0 <= x + i < W and mask[y + j, x + i]) for i, j in ((1,0),(-1,0),(0,1),(0,-1)))
      sx = cx + lean * (y + 0.5 - top) / height
      d = x + 0.5 - sx
      if edge: k = "out"
      elif y > bottom - 5 and not (0 <= y + 2 < H and mask[y + 2, x]): k = "shade2"   # 尖角的底部
      elif d > half * 0.55 or y > bottom - 6: k = "shade"
      else: k = "body"
      img[y, x] = col(k)
  return mask, top, bottom, half

def nubs(img, cx, y, half, pose="side", lean=0.0):
  """小手：side 兩側小突起 / cover 摀臉 / wave 右手舉高"""
  spots = []
  if pose == "none": return
  if pose == "side":   spots = [(-half - 2, 0), (half, 0)]
  elif pose == "cover": spots = [(-6, -5), (4, -5)]
  elif pose == "wave":  spots = [(-half - 2, 0), (half + 1, -5)]
  elif pose == "up":    spots = [(-half - 2, -4), (half, -4)]
  for (dx, dy) in spots:
    x0, y0 = int(round(cx + dx + lean * 0.4)), int(round(y + dy))
    if pose != "cover":
      hand(img, x0, y0)
      continue
    for (i, j) in ((0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)): px(img, x0 + i, y0 + j, "body")
    for i in range(-1, 4):
      for j in range(-1, 3):
        if 0 <= i < 3 and 0 <= j < 2: continue
        if i in (-1, 3) and j in (-1, 2): continue
        px(img, x0 + i, y0 + j, "out")

def face(img, cx, ey, eye="open", mouth="smile", look=0, blush=True):
  lx, rx = cx - 4 + look, cx + 3 + look
  if eye == "open":                    # 黑豆眼（2x3 直立橢圓）
    for x in (lx, rx):
      for dy in (0, 1, 2): px(img, x, ey + dy, "eye"); px(img, x + 1, ey + dy, "eye")
  elif eye == "look_away":             # 往旁邊瞄（小一點）
    for x in (lx + 1, rx + 1):
      for dy in (1, 2): px(img, x, ey + dy, "eye")
  elif eye == "closed":
    for x in (lx, rx): px(img, x, ey + 2, "eye"); px(img, x + 1, ey + 2, "eye")
  elif eye == "down":                  # 專心往下看：眼睛大小跟平常一樣，只是位置低一格
    for x in (lx, rx):
      for dy in (1, 2, 3): px(img, x, ey + dy, "eye"); px(img, x + 1, ey + dy, "eye")
  elif eye == "up":                    # 往上看：眼睛大小跟平常一樣，位置高一格、往右一格
    for x in (lx + 1, rx + 1):
      for dy in (-1, 0, 1): px(img, x, ey + dy, "eye"); px(img, x + 1, ey + dy, "eye")
  elif eye == "happy":                 # ^ ^
    for x in (lx, rx): px(img, x - 1, ey + 2, "eye"); px(img, x, ey + 1, "eye"); px(img, x + 1, ey + 1, "eye"); px(img, x + 2, ey + 2, "eye")
  elif eye == "panic":                 # > <
    px(img, lx, ey, "eye"); px(img, lx + 1, ey + 1, "eye"); px(img, lx, ey + 2, "eye")
    px(img, rx + 1, ey, "eye"); px(img, rx, ey + 1, "eye"); px(img, rx + 1, ey + 2, "eye")
  my = ey + 4; mx = cx + look
  if mouth == "smile":
    px(img, mx - 2, my, "eye"); px(img, mx - 1, my + 1, "eye"); px(img, mx, my + 1, "eye"); px(img, mx + 1, my, "eye")
  elif mouth == "flat":                # 專心時的小嘴
    px(img, mx - 1, my + 1, "eye"); px(img, mx, my + 1, "eye")
  elif mouth == "o":
    px(img, mx - 1, my, "eye"); px(img, mx, my, "eye"); px(img, mx - 1, my + 1, "eye"); px(img, mx, my + 1, "eye")
  elif mouth == "wobble":              # 不安的波浪嘴 ~
    px(img, mx - 2, my + 1, "eye"); px(img, mx - 1, my, "eye"); px(img, mx, my + 1, "eye"); px(img, mx + 1, my, "eye")
  if blush:
    for dx in (-1, 0): px(img, lx - 1 + dx, ey + 3, "cheek")
    for dx in (1, 2): px(img, rx + 1 + dx, ey + 3, "cheek")

def shadow(img, cx, lift):
  w = max(3, 7 - lift)
  for x in range(int(cx - w), int(cx + w) + 1):
    if 0 <= x < W and img[31, x, 3] == 0: img[31, x] = col("shade2", 90)

def sweat(img, x, y):
  px(img, x, y, "sweat"); px(img, x, y + 1, "sweat"); px(img, x - 1, y + 1, "sweat")

def folder(img, cx, top):
  """假的資料夾（純圖案，不碰任何真的檔案）"""
  x0, y0 = int(cx - 5), int(top)
  for x in range(x0, x0 + 4): px(img, x, y0, "folder_d")
  for y in range(y0 + 1, y0 + 7):
    for x in range(x0, x0 + 11):
      px(img, x, y, "folder_d" if y in (y0 + 1, y0 + 6) or x in (x0, x0 + 10) else "folder")

def hand(img, x0, y0):
  """小手（所有動作共用同一個畫法，造型才一致）：2x2 白色＋外圈描邊（四個角不畫，看起來圓）"""
  for (i, j) in ((0, 0), (1, 0), (0, 1), (1, 1)): px(img, x0 + i, y0 + j, "body")
  for (i, j) in ((0, -1), (1, -1), (-1, 0), (2, 0), (-1, 1), (2, 1), (0, 2), (1, 2)): px(img, x0 + i, y0 + j, "out")

def _box(img, x0, y0, w, h, fill, edge="out"):
  for y in range(y0, y0 + h):
    for x in range(x0, x0 + w):
      px(img, x, y, edge if y in (y0, y0 + h - 1) or x in (x0, x0 + w - 1) else fill)

def laptop(step):
  """寫程式：抱著小筆電打字（看到的是螢幕背面），兩手輪流敲，臉被螢幕光照亮"""
  def f(img, top):
    y0 = top + 14
    _box(img, 9, y0, 14, 8, "metal")                       # 螢幕背面
    px(img, 15, y0 + 3, "glow"); px(img, 16, y0 + 3, "glow"); px(img, 15, y0 + 4, "glow"); px(img, 16, y0 + 4, "glow")  # 背面小標誌
    for x in range(7, 25): px(img, x, y0 + 8, "metal_d")   # 鍵盤底座
    for x in range(7, 25): px(img, x, y0 + 9, "out")
    for i, x in enumerate((7, 23)):                          # 兩隻手放在鍵盤兩側輪流敲
      hand(img, x, y0 + 5 - (step + i) % 2)
  return f

def paper(step):
  """看報告：雙手拿著一張紙，眼睛左右掃"""
  def f(img, top):
    y0 = top + 13
    _box(img, 8, y0, 16, 10, "paper")
    for r, w in ((2, 10), (4, 12), (6, 8)):
      for x in range(10, 10 + w): px(img, x, y0 + r, "ink")
    px(img, 21, y0 + 2, "folder"); px(img, 20, y0 + 2, "folder")   # 小圖表
    hand(img, 6, y0 + 4); hand(img, 24, y0 + 4)            # 兩手捏著紙的兩邊
  return f

def magnifier(step):
  """上網學東西：拿著放大鏡東看西看"""
  def f(img, top):
    cx, cy = 19 + (step % 2), top + 10 - (step // 2)   # 鏡片擋在右眼前，左右移動
    for a in range(16):
      ang = a / 16 * 2 * math.pi
      px(img, cx + round(3 * math.cos(ang)), cy + round(3 * math.sin(ang)), "out")
    for dx in (-2, -1, 0, 1, 2):
      for dy in (-2, -1, 0, 1, 2):
        if dx * dx + dy * dy <= 4: px(img, cx + dx, cy + dy, "lens")
    px(img, cx - 1, cy - 1, "white")
    for i in range(1, 5): px(img, cx + 2 + i, cy + 2 + i, "wood")   # 把手
    hand(img, cx + 5, cy + 5)                               # 握著把手
  return f

def diary_book(step):
  """寫日記：攤開的小本子，鉛筆左右移動"""
  def f(img, top):
    y0 = top + 17
    _box(img, 8, y0, 16, 7, "book", "book_d")
    for x in range(10, 22):
      if x != 16: px(img, x, y0 + 2, "paper"); px(img, x, y0 + 3, "paper"); px(img, x, y0 + 4, "paper")
    for x in range(10, 10 + 2 + step * 2):
      if x != 16: px(img, x, y0 + 3, "ink")                 # 越寫越多字
    pxx = 11 + step * 3                                   # 鉛筆跟著字往右移
    for i in range(3): px(img, pxx + i, y0 + i, "pencil")
    px(img, pxx + 3, y0 + 3, "out")
    hand(img, pxx - 1, y0 - 2)                              # 握著鉛筆
  return f

def think_dots(step):
  """想事情：頭頂冒出 . .. ... 的思考泡泡"""
  def f(img, top):
    x0, y0 = 21, max(1, top - 1)
    _box(img, x0, y0, 10, 5, "white")
    for i in range(min(3, step + 1)): px(img, x0 + 2 + i * 2, y0 + 2, "eye")
    px(img, x0 + 1, y0 + 6, "white"); px(img, x0, y0 + 7, "white")
  return f

def letter_z(img, x, y, n=3):
  for i in range(n): px(img, x + i, y, "z"); px(img, x + i, y + n - 1, "z"); px(img, x + n - 1 - i, y + i, "z")

def frame(bob=0, hem=0.0, lean=0.0, eye="open", mouth="smile", look=0, hands="side",
          alpha=255, extra=None, cx=16, sq=0.0, lift=0, blush=True):
  img = np.zeros((H, W, 4), np.uint8)
  top = 3 - lift + bob + (24 * sq)                   # 壓扁時頭頂往下，底部位置不變
  mask, top, bottom, half = body(img, cx, top, hem, lean, sq)
  ey = int(round(top + 8 * (1 - sq * 0.3)))
  if hands != "cover": face(img, cx + int(round(lean * 0.2)), ey, eye, mouth, look, blush)
  else: face(img, cx, ey, "closed", "wobble", 0, blush)
  nubs(img, cx, ey + 7 if hands != "cover" else ey + 6, half, hands, lean)
  if extra: extra(img, int(top))
  if alpha < 255:
    a = img[:, :, 3].astype(int); img[:, :, 3] = (a * alpha // 255).astype(np.uint8)
  shadow(img, cx, lift + max(0, -bob))
  return img

# ───────── 動作 ─────────
anims = {}
N = 8
ph = [i * 2 * math.pi / N for i in range(N)]
fl = [round(1.4 * math.sin(p)) for p in ph]           # 上下飄
hm = [i / N for i in range(N)]                         # 下襬波浪往旁邊滑
# 待機：上下飄、下襬飄動、偶爾眨眼
anims["idle"] = ([frame(bob=fl[i], hem=hm[i], sq=0.03 * math.sin(ph[i] + 1), eye="closed" if i == 6 else "open") for i in range(N)], [150] * N)
# 往前飄（面向右）
anims["float"] = ([frame(bob=fl[i], hem=hm[i] * 2, lean=-2.0, look=1) for i in range(N)], [100] * N)
# 害羞：嚇一跳 → 小手摀臉 → 縮起來
anims["shy"] = ([frame(eye="open", mouth="o", sq=-0.04, bob=-1), frame(hands="cover", sq=0.06),
                 frame(hands="cover", sq=0.1, hem=0.2), frame(hands="cover", sq=0.12, hem=0.4)], [140, 140, 220, 400])
# 躲起來：摀著臉慢慢變透明、往上飄
anims["hide"] = ([frame(hands="cover", sq=0.12, alpha=a, lift=i, hem=i * 0.2) for i, a in enumerate((255, 180, 110, 60))], [120] * 4)
# 偷看：半透明，從指縫偷瞄
anims["peek"] = ([frame(eye="look_away", mouth="wobble", hands="up", sq=0.1, alpha=a, look=lk, lift=3, hem=i * 0.25)
                  for i, (a, lk) in enumerate(((90, 0), (150, 1), (150, 1), (90, 0)))], [300, 400, 400, 300])
# 偷偷跟著游標：飄低、邊飄邊回頭
anims["sneak"] = ([frame(bob=2 + (i % 2), hem=hm[i * 2] * 2, lean=-1.2, look=[1, 1, -1, 1][i],
                         eye="look_away" if i == 2 else "open", mouth="wobble", sq=0.06) for i in range(4)], [180] * 4)
# 被抓起：拉長、慌張、流汗
anims["drag"] = ([frame(eye="panic", mouth="o", hands="up", lean=l, sq=-0.12, hem=i * 0.25, lift=1,
                        extra=(lambda img, top: sweat(img, 27, top + 2)) if i % 2 == 0 else None)
                  for i, l in enumerate((-1.5, 0, 1.5, 0))], [110] * 4)
# 放開：往下一沉、壓扁 → 慢慢浮回來
anims["drop"] = ([frame(eye="panic", mouth="o", sq=-0.08, bob=-1), frame(eye="closed", mouth="wobble", sq=0.14, bob=1),
                  frame(sq=0.05, bob=1, hem=0.2), frame(sq=-0.03, bob=0, hem=0.4), frame(hem=0.6)], [90, 140, 140, 160, 200])
# 睡覺：飄低、扁扁的、Z
def zzz(step):
  def f(img, top):
    letter_z(img, 23, max(0, top - 1 - step))
    if step >= 2: letter_z(img, 27, max(0, top - 5 - step))
  return f
anims["sleep"] = ([frame(eye="closed", mouth="o" if i % 2 else None, bob=2 + (i % 2), sq=0.1, hem=i * 0.1, extra=zzz(i)) for i in range(4)], [450] * 4)
# 開心：小聲揮手、跳一下
anims["happy"] = ([frame(eye="happy", hands="wave", bob=b, sq=q, hem=i * 0.25) for i, (b, q) in enumerate(((0, 0.06), (-2, -0.05), (-1, 0.0), (0, 0.06)))], [150] * 4)
# 偷偷扛著（假的）資料夾飄走
def carry(img, top): folder(img, 16, max(0, top - 7))
anims["carry"] = ([frame(bob=fl[i * 2], hem=hm[i * 2] * 2, lean=-2.0, look=1, hands="up", eye="look_away" if i % 2 else "open",
                         extra=carry) for i in range(4)], [110] * 4)

# 寫程式（你交辦的程式任務）
anims["work_code"] = ([frame(eye="down", mouth="flat", hands="none", bob=fl[i * 2] // 2, hem=i * 0.25, extra=laptop(i)) for i in range(4)], [130] * 4)
# 看報告 / 整理簡報
anims["work_report"] = ([frame(eye="look_away" if i % 2 else "down", look=[-1, 1, -1, 1][i], mouth="flat", hands="none",
                              bob=fl[i * 2] // 2, hem=i * 0.25, extra=paper(i)) for i in range(4)], [300] * 4)
# 上網學東西
anims["work_learn"] = ([frame(eye="open", look=1, mouth="o", hands="none", bob=fl[i * 2] // 2, hem=i * 0.25, extra=magnifier(i)) for i in range(4)], [260] * 4)
# 寫日記
anims["work_diary"] = ([frame(eye="down", mouth="smile", hands="none", bob=0, hem=i * 0.25, extra=diary_book(i)) for i in range(4)], [350] * 4)
# 想事情（回覆前、自己決定要做什麼）
anims["think"] = ([frame(eye="up", mouth="flat", bob=fl[i * 2] // 2, hem=i * 0.25, extra=think_dots(i)) for i in range(4)], [350] * 4)

# ───────── 輸出 ─────────
os.makedirs("out", exist_ok=True)
def up(a): return Image.fromarray(a, "RGBA").resize((W * SCALE, H * SCALE), Image.NEAREST)
cols = max(len(v[0]) for v in anims.values())
sheet = Image.new("RGBA", (W * SCALE * cols, H * SCALE * len(anims)), (0, 0, 0, 0))
for row, (name, (frames, durs)) in enumerate(anims.items()):
  os.makedirs(f"out/{name}", exist_ok=True)
  imgs = [up(f) for f in frames]
  for i, im in enumerate(imgs):
    im.save(f"out/{name}/{name}_{i}.png"); sheet.paste(im, (i * W * SCALE, row * H * SCALE))
  imgs[0].save(f"out/{name}.gif", save_all=True, append_images=imgs[1:], duration=durs, loop=0, disposal=2)
sheet.save("out/sprite_sheet.png")
# 假資料夾圖示（偷資料夾時放在桌面上的那個；純圖案）
icon = np.zeros((14, 16, 4), np.uint8)
_W, _H = W, H
W, H = 16, 14
for x in range(1, 6): px(icon, x, 1, "folder_d")
for x in range(0, 7): px(icon, x, 2, "folder_d")
for y in range(3, 13):
  for x in range(0, 16):
    px(icon, x, y, "folder_d" if y in (3, 12) or x in (0, 15) else "folder")
for x in range(1, 15): px(icon, x, 4, "pencil")      # 上緣亮一點
W, H = _W, _H
Image.fromarray(icon, "RGBA").resize((16 * SCALE, 14 * SCALE), Image.NEAREST).save("out/folder_icon.png")
import json   # 每個動作每一格停多久（毫秒），桌寵程式照這個播
with open("out/anims.json", "w", encoding="utf-8") as f:
  json.dump({name: durs for name, (frames, durs) in anims.items()}, f, ensure_ascii=False, indent=1)
bg = Image.new("RGBA", sheet.size, (40, 46, 84, 255)); bg.alpha_composite(sheet); bg.save("out/preview.png")
print({k: len(v[0]) for k, v in anims.items()})
