import os
import shutil
from retriever import CodeRetriever

TEST_KNOWLEDGE = "_test_knowledge"
TEST_CACHE = "_test_memory"


def cleanup():
  for d in (TEST_KNOWLEDGE, TEST_CACHE):
    if os.path.exists(d):
      shutil.rmtree(d)


def main():
  cleanup()
  try:
    os.makedirs(os.path.join(TEST_KNOWLEDGE, "web", "tech"), exist_ok=True)
    os.makedirs(os.path.join(TEST_KNOWLEDGE, "code"), exist_ok=True)
    os.makedirs(os.path.join(TEST_KNOWLEDGE, "memory"), exist_ok=True)

    with open(
        os.path.join(TEST_KNOWLEDGE, "code", "sample.py"), "w", encoding="utf-8"
    ) as f:
      f.write("def add(a: int, b: int) -> int:\n    return a + b\n")

    with open(
        os.path.join(TEST_KNOWLEDGE, "web", "tech", "note1.md"),
        "w",
        encoding="utf-8",
    ) as f:
      f.write("# Python 列表推導式\n使用列表推導式可以簡潔地建立新串列。")

    print("=== 1. 首次初始化 ===")
    retriever = CodeRetriever(
        knowledge_dir=TEST_KNOWLEDGE,
        cache_dir=TEST_CACHE,
        similarity_threshold=0.80,
    )
    retriever.initialize_memory()
    print("初始筆數:", len(retriever.db.records), "向量形狀:", retriever.db.vectors.shape)

    print("\n=== 2. 二次初始化（應跳過向量化）===")
    retriever.initialize_memory()

    print("\n=== 3. 寫入相似/更新的網路知識（測試替換）===")
    stats = retriever.add_knowledge_chunk(
        content="# Python 列表推導式（更新版）\n列表推導式能快速過濾與轉換串列元素，效能通常優於傳統迴圈。",
        name="note1_updated.md",
        file_path=os.path.join(TEST_KNOWLEDGE, "web", "tech", "note1_updated.md"),
        zone="web",
        subtopic="tech",
    )
    print("寫入統計:", stats)
    print("目前筆數:", len(retriever.db.records), "向量形狀:", retriever.db.vectors.shape)
    for r in retriever.db.records:
      print("  紀錄:", r["zone"], r["subtopic"], r["name"], "replaced_from:", r.get("replaced_from"))

    print("\n=== 4. 搜尋與分區過濾 ===")
    res_all = retriever.search("列表推導式", top_k=2)
    print("全區搜尋筆數:", len(res_all))
    res_code_only = retriever.search("列表推導式", top_k=2, zone="code")
    print("只搜 code 分區筆數:", len(res_code_only))

  finally:
    cleanup()
    print("\n測試暫存已清理完畢。")


if __name__ == "__main__":
  main()