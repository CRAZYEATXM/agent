"""
單獨測試向量庫，不經過桌寵。
在 VS Code 直接按「執行」就會跑下面 QUERIES 裡的每一句；要測別的就改這個清單。
（也支援終端機：python vdb_demo.py "問題" 5 web）
"""
import sys

from retriever import CodeRetriever

# ===== 在這裡改要測的問題 =====
QUERIES = [
    "AI 晶片出口管制的影響",   # 筆記裡有的內容
    "晶圓代工的產能狀況",       # 同義說法（文章寫「晶圓」「先進製程」）
    "輝達",                    # 單一關鍵詞
    "怎麼煮咖哩",              # 完全無關：看最高分是多少
    "今天天氣好嗎",            # 完全無關
]
TOP_K = 5
ZONE = None  # 可改成 "web" / "code" / "memory"
# ==============================

if len(sys.argv) > 1:
    QUERIES = [sys.argv[1]]
    TOP_K = int(sys.argv[2]) if len(sys.argv) > 2 else TOP_K
    ZONE = sys.argv[3] if len(sys.argv) > 3 else ZONE

r = CodeRetriever(knowledge_dir="knowledge", cache_dir=".agent_memory")
r.initialize_memory()
print(f"\n向量庫共 {len(r.chunks)} 個區塊；目前預設門檻：{r.default_min_score}\n")

summary = []
for q in QUERIES:
    # min_score=-1 表示不過濾，才看得到低分結果；實際使用時 r.default_min_score 以下的會被濾掉
    hits = r.search(q, top_k=TOP_K, zone=ZONE, min_score=-1.0)
    print("=" * 60)
    print(f"查詢：{q!r}")
    if not hits:
        print("（沒有結果）")
        summary.append((q, None))
        continue
    for i, h in enumerate(hits, 1):
        c = h["chunk"]
        snippet = c["code_snippet"].replace("\n", " ")[:60]
        cut = r.default_min_score is not None and h["score"] < r.default_min_score
        print(f"{i}. 分數 {h['score']:.3f}{' ✂被門檻濾掉' if cut else ''} | {c['zone']} | {c['name'][:28]}")
        print(f"   {snippet}")
    summary.append((q, hits[0]["score"]))

print("\n" + "=" * 60)
print("各問題的最高分（用來決定 min_score）：")
for q, top in summary:
    print(f"  {top if top is None else format(top, '.3f'):>6}  {q}")