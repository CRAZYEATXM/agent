import ast
import json
from pathlib import Path


class CodeParser(ast.NodeVisitor):

  def __init__(self, filepath: str):
    self.filepath = filepath
    self.chunks = []
    with open(filepath, "r", encoding="utf-8") as f:
      self.source_code = f.read()
    self.source_lines = self.source_code.splitlines()

  def parse(self):
    tree = ast.parse(self.source_code)
    self.visit(tree)
    return self.chunks

  def visit_FunctionDef(self, node):
    self._extract_node_info(node, node_type="Function")
    self.generic_visit(node)

  def visit_ClassDef(self, node):
    self._extract_node_info(node, node_type="Class")
    self.generic_visit(node)

  def _extract_node_info(self, node, node_type):
    # 取得該函式或類別的起始與結束行號
    start_line = node.lineno
    end_line = node.end_lineno if hasattr(node, "end_lineno") else node.lineno

    # 擷取對應的原始碼片段
    snippet_lines = self.source_lines[start_line - 1 : end_line]
    snippet = "\n".join(snippet_lines)

    # 提取 docstring (如果有的話)
    docstring = ast.get_docstring(node) or ""

    chunk_data = {
        "file_path": self.filepath,
        "type": node_type,
        "name": node.name,
        "start_line": start_line,
        "end_line": end_line,
        "docstring": docstring,
        "code_snippet": snippet,
    }
    self.chunks.append(chunk_data)


# 測試執行
if __name__ == "__main__":
  # 這裡可以換成你自己的任意 python 檔案路徑進行測試
  target_file = "astpy.py"  # 先拿自己當白老鼠測試
  parser = CodeParser(target_file)
  chunks = parser.parse()

  print(f"成功解析出 {len(chunks)} 個語法區塊：\n")
  for chunk in chunks:
    print(
        f"[{chunk['type']}] 名稱: {chunk['name']} (行號 {chunk['start_line']}~"
        f"{chunk['end_line']})"
    )
    print("-" * 40)