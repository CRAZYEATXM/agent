import os


class DocParser:

  def __init__(self, filepath: str):
    self.filepath = filepath

  def parse(self) -> list:
    """讀取一般文字或 Markdown 文件，並回傳標準格式的 chunk"""
    try:
      with open(self.filepath, "r", encoding="utf-8") as f:
        content = f.read()

      # 這裡未來可以擴充更聰明的段落切分邏輯（例如依據 Markdown 標題 # 切割）
      # 目前先以整份文件作為一個基本 Knowledge Chunk
      chunk = {
          "file_path": self.filepath,
          "type": "document",
          "name": os.path.basename(self.filepath),
          "docstring": "General document or note",
          "code_snippet": content,
      }
      return [chunk]
    except Exception as e:
      print(f"❌ 讀取文件失敗 {self.filepath}: {str(e)}")
      return []