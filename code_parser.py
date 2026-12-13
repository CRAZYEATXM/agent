import ast


class CodeParser(ast.NodeVisitor):
  """
  把 Python 檔切成「函式／方法」與「類別大綱」區塊。
  - 方法名稱帶類別前綴（Foo.bar），避免不同類別的同名方法混在一起
  - 類別區塊只放標頭、docstring 與方法清單；方法本身各自成為區塊，不重複收錄
  - 巢狀函式屬於外層函式的一部分，不另外切
  - 支援 async def
  語法錯誤會直接丟出 SyntaxError，由呼叫端處理。
  """

  def __init__(self, filepath: str):
    self.filepath = filepath
    self.chunks = []
    self._class_stack: list[str] = []
    with open(filepath, "r", encoding="utf-8") as f:
      self.source_code = f.read()
    self.source_lines = self.source_code.splitlines()

  def parse(self):
    tree = ast.parse(self.source_code)
    self.visit(tree)
    return self.chunks

  def _qualified(self, name: str) -> str:
    return ".".join(self._class_stack + [name])

  def visit_FunctionDef(self, node):
    self._extract_node_info(node, "Method" if self._class_stack else "Function")
    # 不往下走：巢狀函式已包含在外層函式的原始碼裡

  def visit_AsyncFunctionDef(self, node):
    self._extract_node_info(node, "Method" if self._class_stack else "Function")

  def visit_ClassDef(self, node):
    methods = [
        n.name
        for n in node.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    header = self.source_lines[node.lineno - 1]
    doc = ast.get_docstring(node) or ""
    outline = header
    if doc:
      outline += f'\n  """{doc}"""'
    if methods:
      outline += "\n  # methods: " + ", ".join(methods)
    self._add(node, "Class", self._qualified(node.name), doc, outline)
    self._class_stack.append(node.name)
    for child in node.body:
      self.visit(child)
    self._class_stack.pop()

  def _extract_node_info(self, node, node_type):
    start_line = node.lineno
    end_line = getattr(node, "end_lineno", None) or node.lineno
    snippet = "\n".join(self.source_lines[start_line - 1 : end_line])
    self._add(
        node, node_type, self._qualified(node.name),
        ast.get_docstring(node) or "", snippet,
    )

  def _add(self, node, node_type, name, docstring, snippet):
    self.chunks.append({
        "file_path": self.filepath,
        "type": node_type,
        "name": name,
        "start_line": node.lineno,
        "end_line": getattr(node, "end_lineno", None) or node.lineno,
        "docstring": docstring,
        "code_snippet": snippet,
    })


if __name__ == "__main__":
  import sys

  target_file = sys.argv[1] if len(sys.argv) > 1 else __file__
  chunks = CodeParser(target_file).parse()
  print(f"成功解析出 {len(chunks)} 個語法區塊：\n")
  for chunk in chunks:
    print(
        f"[{chunk['type']}] 名稱: {chunk['name']} (行號 {chunk['start_line']}~"
        f"{chunk['end_line']})"
    )
    print("-" * 40)