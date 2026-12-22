from dataclasses import dataclass, field
from datetime import datetime, timedelta
import hashlib
import json
import os
import re
from typing import Any, Callable

from kb_common import URL_PATTERN, WEB_AUTO_LOCK, canonical_url

_SIG_BLOCK_RE = re.compile(
    r"(<!--\s*kb_sig:[a-zA-Z0-9_-]+\s*-->\s*\n(?:.*?\n)*?)(?=\n?<!--\s*kb_sig:|\Z)",
    re.DOTALL,
)
_HEADING_DATE_RE = re.compile(r"^##\s*\[(20\d{2}-\d{2}-\d{2})\]", re.MULTILINE)
_INGEST_TIME_RE = re.compile(
    r"^-\s*收錄時間：\s*(20\d{2}-\d{2}-\d{2})(?:\s+\d{2}:\d{2})?", re.MULTILINE
)
_TITLE_RE = re.compile(r"^##\s*\[[^\]]+\]\s*(.+)$", re.MULTILINE)
_SUMMARY_RE = re.compile(r"^-\s*摘要：\s*(.+)$", re.MULTILINE)
_SOURCE_RE = re.compile(r"^-\s*來源：\s*(.+)$", re.MULTILINE)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WEB_AUTO_PATH = os.path.join(BASE_DIR, "knowledge", "web", "web_auto.md")
DEFAULT_OUTPUT_DIR = os.path.join(BASE_DIR, "knowledge", "web")
DEFAULT_TOPICS_PATH = os.path.join(BASE_DIR, "knowledge", "web", "topics.json")
DEFAULT_REPORTS_DIR = os.path.join(
    BASE_DIR, "knowledge", "web", "classify_reports"
)
DEFAULT_SEEN_SIGS_PATH = os.path.join(
    BASE_DIR, "knowledge", "web", ".classified_sigs.json"
)

_AUTO_FINISH_WORDS = (
    "自動分完",
    "後面自己分",
    "剩下自己分",
    "全自動",
    "不用問了",
    "都自動",
)
_APPROVE_WORDS = (
    "可以",
    "可行",
    "ok",
    "okay",
    "對",
    "沒問題",
    "行",
    "好",
    "同意",
    "準",
)
_DEFAULT_TOPIC_SLUGS = {
    "科技": "tech",
    "財經": "finance",
    "物理": "physics",
}


def _sanitize_slug(raw_name: str, fallback: str = "topic") -> str:
  cleaned = re.sub(
      r"[^a-zA-Z0-9_-]+", "_", (raw_name or "").strip().lower()
  ).strip("_")
  return cleaned or fallback


def _entry_fingerprint(item: dict[str, Any]) -> str:
  sig = (item.get("sig") or "").strip()
  if sig:
    return f"sig:{sig}"
  raw_key = f"{item.get('ref_date', '')}|{item.get('title', '')}|{item.get('summary', '')[:120]}"
  digest = hashlib.md5(raw_key.encode("utf-8")).hexdigest()[:16]
  return f"fp:{digest}"


def _load_seen_sigs(path: str = DEFAULT_SEEN_SIGS_PATH) -> set[str]:
  if not os.path.exists(path):
    return set()
  try:
    with open(path, "r", encoding="utf-8-sig") as f:
      data = json.load(f)
    if isinstance(data, list):
      return {str(x).strip() for x in data if str(x).strip()}
  except Exception:
    pass
  return set()


def _save_seen_sigs(seen: set[str], path: str = DEFAULT_SEEN_SIGS_PATH) -> None:
  os.makedirs(os.path.dirname(path), exist_ok=True)
  with open(path, "w", encoding="utf-8") as f:
    json.dump(sorted(seen), f, ensure_ascii=False, indent=2)


def load_topic_definitions(
    topics_path: str = DEFAULT_TOPICS_PATH,
) -> tuple[dict[str, str], dict[str, str]]:
  """從 JSON 載入 (topic_defs, topic_files)"""
  if not os.path.exists(topics_path):
    return {}, {}

  try:
    with open(topics_path, "r", encoding="utf-8-sig") as f:
      data = json.load(f)
    if not isinstance(data, dict):
      return {}, {}

    topic_defs: dict[str, str] = {}
    topic_files: dict[str, str] = {}

    for idx, (topic, spec) in enumerate(data.items(), start=1):
      if not isinstance(topic, str) or not topic.strip():
        continue
      t_name = topic.strip()
      default_slug = _DEFAULT_TOPIC_SLUGS.get(t_name, f"topic_{idx}")

      if isinstance(spec, dict):
        raw_file = str(spec.get("file") or spec.get("slug") or "").strip()
        topic_files[t_name] = _sanitize_slug(raw_file, fallback=default_slug)

        parts: list[str] = []
        desc_val = spec.get("description")
        kw_val = spec.get("keywords")
        if isinstance(desc_val, str) and desc_val.strip():
          parts.append(desc_val.strip())
        if isinstance(kw_val, list):
          kws = [str(w).strip() for w in kw_val if str(w).strip()]
          if kws:
            parts.append(f"相關詞彙：{', '.join(kws)}")
        elif isinstance(kw_val, str) and kw_val.strip():
          parts.append(f"相關詞彙：{kw_val.strip()}")
        topic_defs[t_name] = "；".join(parts)

      elif isinstance(spec, list):
        kws = [str(w).strip() for w in spec if str(w).strip()]
        topic_defs[t_name] = f"相關詞彙：{', '.join(kws)}" if kws else ""
        topic_files[t_name] = default_slug

      elif isinstance(spec, str):
        topic_defs[t_name] = spec.strip()
        topic_files[t_name] = default_slug

    return topic_defs, topic_files
  except Exception:
    return {}, {}


def _parse_entries(markdown_text: str) -> list[dict]:
  if not markdown_text or not markdown_text.strip():
    return []

  entries: list[dict] = []
  for match in _SIG_BLOCK_RE.finditer(markdown_text):
    raw_block = match.group(1).strip()
    if not raw_block:
      continue

    sig_m = re.search(r"<!--\s*kb_sig:([a-zA-Z0-9_-]+)\s*-->", raw_block)
    date_m = _HEADING_DATE_RE.search(raw_block)
    ingest_m = _INGEST_TIME_RE.search(raw_block)
    title_m = _TITLE_RE.search(raw_block)
    summary_m = _SUMMARY_RE.search(raw_block)
    source_m = _SOURCE_RE.search(raw_block)
    url_m = URL_PATTERN.search(source_m.group(1)) if source_m else None
    url = url_m.group(0) if url_m else ""

    entries.append({
        # 同一篇文章的網址鍵；舊版用內文算指紋，同一篇會有不同 sig，要靠網址才認得出來
        "url_key": canonical_url(url) if url else "",
        "sig": sig_m.group(1) if sig_m else "",
        "ref_date": (
            date_m.group(1)
            if date_m
            else (ingest_m.group(1) if ingest_m else "")
        ),
        "title": title_m.group(1).strip() if title_m else "",
        "summary": summary_m.group(1).strip() if summary_m else "",
        "raw": raw_block,
    })

  return entries


def _age_days(date_str: str, now: datetime) -> int | None:
  if not date_str:
    return None
  try:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return max(0, (now.date() - dt.date()).days)
  except ValueError:
    return None


def prune_stale_web_cache(
    web_auto_path: str = DEFAULT_WEB_AUTO_PATH,
    max_age_days: int = 7,
    now: datetime | None = None,
) -> dict[str, int]:
  # 清理會把整個檔案重寫，必須和 kb_ingest 的附加寫入互斥，否則新收錄的文章可能被蓋掉
  with WEB_AUTO_LOCK:
    return _prune_stale_web_cache_unlocked(web_auto_path, max_age_days, now)


def _prune_stale_web_cache_unlocked(
    web_auto_path: str,
    max_age_days: int,
    now: datetime | None,
) -> dict[str, int]:
  if not os.path.exists(web_auto_path):
    return {"kept": 0, "removed": 0}

  current_time = now or datetime.now()
  with open(web_auto_path, "r", encoding="utf-8", errors="ignore") as f:
    entries = _parse_entries(f.read())
  if not entries:
    return {"kept": 0, "removed": 0}

  kept_blocks: list[str] = []
  removed_count = 0
  for item in entries:
    days = _age_days(item["ref_date"], current_time)
    if days is not None and days > max_age_days:
      removed_count += 1
      continue
    kept_blocks.append(item["raw"])

  new_text = ("\n\n".join(kept_blocks) + "\n") if kept_blocks else ""
  with open(web_auto_path, "w", encoding="utf-8") as f:
    f.write(new_text)

  return {"kept": len(kept_blocks), "removed": removed_count}


def _strip_auto_finish_words(text: str) -> str:
  """去掉「自動分完」這類切換指令，只留使用者可能順帶說的分類修改（例如「財經，後面自己分」）"""
  out = text or ""
  for w in _AUTO_FINISH_WORDS:
    out = out.replace(w, " ")
  return re.sub(r"[\s，,。、；;！!]+", " ", out).strip()


def _urls_of_classified(output_dir: str, web_auto_path: str) -> set[str]:
  """已經分類入庫的文章網址鍵（讀各主題檔，不含暫存檔、報告與隱藏檔）"""
  urls: set[str] = set()
  if not os.path.isdir(output_dir):
    return urls
  staging = os.path.abspath(web_auto_path)
  for name in os.listdir(output_dir):
    path = os.path.join(output_dir, name)
    if (
        name.startswith(".")
        or name.startswith("auto_")  # 自主學習存的檔（learn_kb），不算使用者確認過的分類
        or not name.endswith(".md")
        or not os.path.isfile(path)
        or os.path.abspath(path) == staging
    ):
      continue
    try:
      with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for e in _parse_entries(f.read()):
          if e.get("url_key"):
            urls.add(e["url_key"])
    except Exception:
      continue
  return urls


def _extract_json_list(raw_text: str) -> list[str]:
  if not raw_text:
    return []
  cleaned = (
      re.sub(r"```(?:json)?", "", raw_text, flags=re.IGNORECASE)
      .replace("```", "")
      .strip()
  )
  match = re.search(r"\[[\s\S]*\]", cleaned)
  candidate = match.group(0) if match else cleaned

  try:
    parsed = json.loads(candidate)
    if isinstance(parsed, list):
      return [str(x).strip() for x in parsed if str(x).strip()]
  except Exception:
    pass

  parts = re.split(r"[,、，/]+", cleaned.strip("[]\"' "))
  return [p.strip(" \"'[]") for p in parts if p.strip(" \"'[]")]


def suggest_categories_with_agent(
    title: str,
    summary: str,
    topic_defs: dict[str, str],
    call_llm: Callable[[str], str] | None = None,
) -> list[str]:
  if not call_llm or not topic_defs:
    return ["other"]

  topics_lines = "\n".join(
      f"- {name}" + (f"：{desc}" if desc else "")
      for name, desc in topic_defs.items()
  )
  prompt = (
      "你是一位資料分類助手。請先思考「文章標題與摘要」跟各「主題與關鍵詞」的關聯性，再決定分類：\n"
      "1. 找出文章中的關鍵詞、事件或概念，並說明它與哪些主題有實質關聯及原因。\n"
      "2. 只從【主題與關鍵詞】中挑出相關主題（可多選；皆無關則為 []），嚴禁自創主題。\n\n"
      "請嚴格照以下兩行格式輸出：\n"
      "思考：簡述關聯性與原因\n"
      '分類：["主題1", "主題2"]\n\n'
      f"【主題與關鍵詞】\n{topics_lines}\n\n"
      f"【文章標題】{title}\n"
      f"【文章摘要】{summary[:800]}\n"
  )

  try:
    raw = call_llm(prompt) or ""
  except Exception:
    return ["other"]

  if not raw.strip():
    return ["other"]

  after_label = (
      re.split(r"分類\s*[：:]", raw, maxsplit=1)[1]
      if re.search(r"分類\s*[：:]", raw)
      else raw
  )
  picked = _extract_json_list(after_label) or _extract_json_list(raw)
  valid_topics = [t for t in picked if t in topic_defs]
  if not valid_topics:
    valid_topics = [name for name in topic_defs if name in raw]

  return valid_topics if valid_topics else ["other"]


def _parse_user_category_override(
    reply_text: str,
    topic_defs: dict[str, str],
    fallback_categories: list[str],
    call_llm: Callable[[str], str] | None = None,
    topic_files: dict[str, str] | None = None,
) -> list[str]:
  msg = (reply_text or "").strip()
  low = msg.lower()
  fallback = list(fallback_categories) if fallback_categories else ["other"]

  if not msg or (any(w in low for w in _APPROVE_WORDS) and len(msg) <= 12):
    return fallback

  allowed_topics = list(topic_defs.keys()) if topic_defs else []
  slug_to_topic = {
      (slug or "").strip().lower(): t_name
      for t_name, slug in (topic_files or {}).items()
      if (slug or "").strip()
  }

  hits: list[str] = []
  for t in allowed_topics:
    if t.lower() in low and t not in hits:
      hits.append(t)
  for slug, t_name in slug_to_topic.items():
    if re.search(rf"\b{re.escape(slug)}\b", low) and t_name not in hits:
      hits.append(t_name)
  if ("other" in low or "其他" in msg) and "other" not in hits:
    hits.append("other")
  if hits:
    return hits

  if call_llm and allowed_topics:
    prompt = (
        "使用者正在確認資料分類並回覆修改指示。\n"
        f"允許的主題：{', '.join(allowed_topics)}，以及 other。\n"
        f"原本建議：{', '.join(fallback)}\n"
        f"使用者回覆：{msg}\n"
        '請只輸出最終主題 JSON 陣列（例如 ["科技"]），嚴禁輸出其他名稱。'
    )
    try:
      raw = call_llm(prompt) or ""
      picked = _extract_json_list(raw)
      valid: list[str] = []
      for p in picked:
        mapped = p if (p in allowed_topics or p == "other") else slug_to_topic.get(p.lower())
        if mapped and mapped not in valid:
          valid.append(mapped)
      if valid:
        return valid
    except Exception:
      pass

  return fallback


def _append_unique_block(target_path: str, sig: str, raw_block: str) -> bool:
  os.makedirs(os.path.dirname(target_path), exist_ok=True)
  existing = ""
  if os.path.exists(target_path):
    with open(target_path, "r", encoding="utf-8", errors="ignore") as f:
      existing = f.read()

  if (sig and f"<!-- kb_sig:{sig} -->" in existing) or (raw_block in existing):
    return False

  sep = "\n\n" if existing and not existing.endswith("\n\n") else ""
  if existing and existing.endswith("\n") and not existing.endswith("\n\n"):
    sep = "\n"
  elif not existing:
    sep = ""

  with open(target_path, "a", encoding="utf-8") as f:
    f.write(f"{sep}{raw_block}\n")
  return True


def _write_classify_report(
    reports_dir: str,
    started_at: datetime,
    finished_at: datetime,
    trigger_source: str,
    finish_reason: str,
    pruned_stats: dict[str, int],
    records: list[dict[str, Any]],
) -> str:
  os.makedirs(reports_dir, exist_ok=True)
  day_str = finished_at.strftime("%Y-%m-%d")
  report_path = os.path.join(reports_dir, f"classify_{day_str}.md")

  topic_added_counts: dict[str, int] = {}
  for rec in records:
    if rec.get("written_any"):
      for cat in rec.get("categories", []):
        topic_added_counts[cat] = topic_added_counts.get(cat, 0) + 1

  run_lines: list[str] = [
      f"## 執行時段：{started_at.strftime('%H:%M:%S')} ~ {finished_at.strftime('%H:%M:%S')}",
      f"- 觸發來源：{trigger_source}",
      f"- 完成模式：{finish_reason}",
      f"- 暫存區清理：移除 {pruned_stats.get('removed', 0)} 筆過期、保留 {pruned_stats.get('kept', 0)} 筆",
      f"- 本次處理條目數：{len(records)} 筆",
  ]

  if topic_added_counts:
    summary_str = "、".join(f"{k} +{v}" for k, v in topic_added_counts.items())
    run_lines.append(f"- 各主題新增入庫：{summary_str}")
  else:
    run_lines.append("- 各主題新增入庫：無新條目寫入（可能已存在或無待分類資料）")

  run_lines.append("")
  if not records:
    run_lines.append("（本次無待分類條目）")
  else:
    for idx, rec in enumerate(records, start=1):
      cats_str = "、".join(rec.get("categories", ["other"]))
      status_str = "已寫入" if rec.get("written_any") else "已存在/略過"
      files_str = "、".join(rec.get("files", []))
      file_note = f"｜檔案：{files_str}" if files_str else ""
      run_lines.append(
          f"{idx}. **[{rec.get('ref_date') or '無日期'}]** {rec.get('title') or '無標題'}"
      )
      run_lines.append(
          f"   - 最終分類：{cats_str}{file_note}｜方式：{rec.get('mode', '自動')}｜狀態：{status_str}｜`kb_sig:{rec.get('sig', '')}`"
      )

  run_block = "\n".join(run_lines) + "\n"

  if not os.path.exists(report_path):
    header = f"# 網路資料分類整理報告（{day_str}）\n\n"
    with open(report_path, "w", encoding="utf-8") as f:
      f.write(header + run_block)
  else:
    with open(report_path, "r", encoding="utf-8", errors="ignore") as f:
      existing = f.read()
    sep = "\n---\n\n" if existing and not existing.endswith("\n---\n\n") else ""
    with open(report_path, "a", encoding="utf-8") as f:
      f.write(f"{sep}{run_block}")

  return report_path


@dataclass
class WebClassifySession:
  call_llm: Callable[[str], str] | None = None
  web_auto_path: str = DEFAULT_WEB_AUTO_PATH
  output_dir: str = DEFAULT_OUTPUT_DIR
  topics_path: str = DEFAULT_TOPICS_PATH
  reports_dir: str = DEFAULT_REPORTS_DIR
  seen_sigs_path: str = DEFAULT_SEEN_SIGS_PATH
  max_age_days: int = 7
  confirm_timeout_seconds: int = 180

  state: str = "IDLE"
  trigger_source: str = "定時巡檢"
  started_at: datetime | None = None
  deadline: datetime | None = None
  pruned_stats: dict[str, int] = field(
      default_factory=lambda: {"kept": 0, "removed": 0}
  )
  topic_defs: dict[str, str] = field(default_factory=dict)
  topic_files: dict[str, str] = field(default_factory=dict)
  queue: list[dict[str, Any]] = field(default_factory=list)
  current_index: int = 0
  current_suggestion: list[str] = field(default_factory=list)
  records: list[dict[str, Any]] = field(default_factory=list)
  last_report_path: str | None = None
  skipped_duplicates: int = 0

  def is_waiting(self) -> bool:
    return self.state == "WAITING_CONFIRM"

  def _resolve_target_filename(self, category: str) -> str:
    cat = (category or "other").strip()
    if cat == "other":
      return "other.md"
    slug = self.topic_files.get(cat) or _sanitize_slug(
        cat, fallback=_DEFAULT_TOPIC_SLUGS.get(cat, "other")
    )
    return f"{slug}.md"

  def start_batch(
      self,
      trigger_source: str = "定時巡檢",
      now: datetime | None = None,
  ) -> dict[str, Any]:
    current = now or datetime.now()
    self.started_at = current
    self.trigger_source = trigger_source
    self.records = []
    self.last_report_path = None
    self.current_index = 0
    self.current_suggestion = []
    self.skipped_duplicates = 0

    self.pruned_stats = prune_stale_web_cache(
        web_auto_path=self.web_auto_path,
        max_age_days=self.max_age_days,
        now=current,
    )

    if not os.path.exists(self.web_auto_path):
      self.state = "IDLE"
      return {"action": "NO_NEW_WORK", "message": None, "report_path": None}

    with open(self.web_auto_path, "r", encoding="utf-8", errors="ignore") as f:
      entries = _parse_entries(f.read())
    if not entries:
      self.state = "IDLE"
      return {"action": "NO_NEW_WORK", "message": None, "report_path": None}

    seen_sigs = _load_seen_sigs(self.seen_sigs_path)

    # 同一篇文章可能有不同指紋（舊版用內文算指紋，內文裡的瀏覽數一變就不同）。
    # 所以也用網址比對：已經分類入庫過的、或這批裡已經出現過的，不再重複詢問。
    known_urls = _urls_of_classified(self.output_dir, self.web_auto_path)
    known_urls.update(
        e["url_key"]
        for e in entries
        if e.get("url_key") and _entry_fingerprint(e) in seen_sigs
    )
    unclassified: list[dict[str, Any]] = []
    duplicate_fps: set[str] = set()
    for e in entries:
      fp = _entry_fingerprint(e)
      if fp in seen_sigs:
        continue
      key = e.get("url_key")
      if key and key in known_urls:
        duplicate_fps.add(fp)
        continue
      if key:
        known_urls.add(key)
      unclassified.append(e)

    if duplicate_fps:
      # 記成已處理，之後不會再被當成新資料
      seen_sigs.update(duplicate_fps)
      _save_seen_sigs(seen_sigs, self.seen_sigs_path)
    self.skipped_duplicates = len(duplicate_fps)
    print(
        "[CLASSIFY_START]",
        f"trigger={self.trigger_source!r}",
        f"queue={len(unclassified)}",
        f"skipped_duplicates={self.skipped_duplicates}",
        flush=True,
    )

    if not unclassified:
      self.state = "IDLE"
      return {"action": "NO_NEW_WORK", "message": None, "report_path": None}

    self.topic_defs, self.topic_files = load_topic_definitions(self.topics_path)
    self.queue = unclassified
    return self._prepare_current_or_finish(current)

  def _commit_entry(
      self, item: dict[str, Any], categories: list[str], mode_label: str
  ) -> None:
    cats = categories if categories else ["other"]
    written_any = False
    target_names: list[str] = []
    for cat in cats:
      fname = self._resolve_target_filename(cat)
      target_names.append(fname)
      target_file = os.path.join(self.output_dir, fname)
      if _append_unique_block(
          target_file, item.get("sig", ""), item.get("raw", "")
      ):
        written_any = True

    seen_sigs = _load_seen_sigs(self.seen_sigs_path)
    seen_sigs.add(_entry_fingerprint(item))
    _save_seen_sigs(seen_sigs, self.seen_sigs_path)

    print(
        "[CLASSIFY_COMMIT]",
        f"mode={mode_label}",
        f"cats={cats}",
        f"files={target_names}",
        f"new={written_any}",
        f"title={str(item.get('title', ''))[:24]!r}",
        flush=True,
    )
    self.records.append({
        "sig": item.get("sig", ""),
        "ref_date": item.get("ref_date", ""),
        "title": item.get("title", ""),
        "categories": cats,
        "files": target_names,
        "mode": mode_label,
        "written_any": written_any,
    })

  def _prepare_current_or_finish(self, now: datetime) -> dict[str, Any]:
    if self.current_index >= len(self.queue):
      return self._finish_session(now, finish_reason="逐筆確認完成")

    item = self.queue[self.current_index]
    self.current_suggestion = suggest_categories_with_agent(
        title=item.get("title", ""),
        summary=item.get("summary", ""),
        topic_defs=self.topic_defs,
        call_llm=self.call_llm,
    )
    self.state = "WAITING_CONFIRM"
    self.deadline = now + timedelta(seconds=self.confirm_timeout_seconds)

    suggest_str = "、".join(self.current_suggestion)
    total = len(self.queue)
    pos = self.current_index + 1
    date_part = f"[{item['ref_date']}] " if item.get("ref_date") else ""
    title_part = item.get("title") or "無標題"

    msg = (
        f"📋 網路資料整理（第 {pos}/{total} 筆）：{date_part}{title_part}\n"
        f"建議分類：**{suggest_str}**（支援跨領域多選）\n"
        f"這筆分類可行嗎？3 分鐘內回覆「可以」繼續下一筆、輸入想改的主題，"
        f"或回「自動分完」讓剩餘批次一次完成；逾時未回將自動接手。"
    )
    return {"action": "ASK_USER", "message": msg, "report_path": None}

  def _auto_finish_remaining(
      self,
      now: datetime,
      finish_reason: str,
      include_current_with_reply: str | None = None,
  ) -> dict[str, Any]:
    first = True  # 第一筆就是使用者目前看到的那一筆，沿用當時顯示的建議
    while self.current_index < len(self.queue):
      item = self.queue[self.current_index]
      if first and self.current_suggestion:
        cats = list(self.current_suggestion)
        # 回覆若只是「自動分完」這類切換指令就不改分類，
        # 只有同時說了想改的主題（例如「財經，後面自己分」）才套用，不再拿指令本身去問模型
        override_text = _strip_auto_finish_words(include_current_with_reply or "")
        if override_text:
          cats = _parse_user_category_override(
              override_text,
              self.topic_defs,
              cats,
              call_llm=self.call_llm,
              topic_files=self.topic_files,
          )
      else:
        cats = suggest_categories_with_agent(
            title=item.get("title", ""),
            summary=item.get("summary", ""),
            topic_defs=self.topic_defs,
            call_llm=self.call_llm,
        )
      self._commit_entry(item, cats, mode_label=finish_reason)
      self.current_index += 1
      first = False

    return self._finish_session(now, finish_reason=finish_reason)

  def _finish_session(self, now: datetime, finish_reason: str) -> dict[str, Any]:
    self.state = "DONE"
    self.deadline = None
    report_path = _write_classify_report(
        reports_dir=self.reports_dir,
        started_at=self.started_at or now,
        finished_at=now,
        trigger_source=self.trigger_source,
        finish_reason=finish_reason,
        pruned_stats=self.pruned_stats,
        records=self.records,
    )
    self.last_report_path = report_path

    added_total = sum(1 for r in self.records if r.get("written_any"))
    print(
        "[CLASSIFY_DONE]",
        f"reason={finish_reason!r}",
        f"processed={len(self.records)}",
        f"added={added_total}",
        f"skipped_duplicates={self.skipped_duplicates}",
        flush=True,
    )
    msg = (
        f"✅ 本次網路資料分類整理已完成（{finish_reason}），共處理 {len(self.records)} 筆"
        f"（新入庫 {added_total} 筆）。\n"
        + (
            f"（另有 {self.skipped_duplicates} 筆重複文章已略過）\n"
            if self.skipped_duplicates
            else ""
        )
        + f"📄 當日整理報告已更新：`{report_path}`"
    )
    return {"action": "FINISHED", "message": msg, "report_path": report_path}

  def poll_timeout(self, now: datetime | None = None) -> dict[str, Any] | None:
    if self.state != "WAITING_CONFIRM" or self.deadline is None:
      return None

    current = now or datetime.now()
    if current < self.deadline:
      return None

    return self._auto_finish_remaining(
        current, finish_reason="逾時3分鐘自動接手分完"
    )

  def handle_user_reply(
      self, reply_text: str, now: datetime | None = None
  ) -> dict[str, Any] | None:
    if self.state != "WAITING_CONFIRM":
      return None

    current = now or datetime.now()
    if self.deadline is not None and current >= self.deadline:
      return self._auto_finish_remaining(
          current, finish_reason="逾時3分鐘自動接手分完"
      )

    msg = (reply_text or "").strip()
    low = msg.lower()

    if any(w in low for w in _AUTO_FINISH_WORDS):
      return self._auto_finish_remaining(
          current,
          finish_reason="使用者切換自動分完",
          include_current_with_reply=msg,
      )

    current_item = self.queue[self.current_index]
    chosen_cats = _parse_user_category_override(
        reply_text=msg,
        topic_defs=self.topic_defs,
        fallback_categories=self.current_suggestion,
        call_llm=self.call_llm,
        topic_files=self.topic_files,
    )
    mode_label = (
        "人工確認"
        if chosen_cats == self.current_suggestion
        else "人工修正分類"
    )
    self._commit_entry(current_item, chosen_cats, mode_label=mode_label)
    self.current_index += 1
    return self._prepare_current_or_finish(current)