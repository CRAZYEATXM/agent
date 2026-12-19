"""筆記本：資料存在 JSON 檔，重新開啟後資料還在。

- add(title, body) 新增一筆，回傳編號（從 1 開始遞增，刪除後也不重複使用）
- delete(note_id) 刪除，不存在丟 KeyError
- search(keyword) 回傳標題或內容含有 keyword（不分大小寫）的標題 list，依新增順序
- 每次新增、刪除後立刻寫回檔案；檔案不存在就當作空的筆記本
"""
import json
import os


class NotesStore:
    def __init__(self, path):
        self.path = path
        self.notes = []
        self.next_id = 1
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.notes = data.get("notes", [])
            self.next_id = data.get("next_id", len(self.notes) + 1)

    def _save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"notes": self.notes, "next_id": self.next_id}, f, ensure_ascii=False)

    def add(self, title, body=""):
        note_id = self.next_id
        self.next_id += 1
        self.notes.append({"id": note_id, "title": title, "body": body})
        self._save()
        return note_id

    def delete(self, note_id):
        for note in self.notes:
            if note["id"] == note_id:
                self.notes.remove(note)
                self._save()
                return
        raise KeyError(note_id)

    def search(self, keyword):
        k = keyword.lower()
        return [n["title"] for n in self.notes if k in n["title"].lower() or k in n["body"].lower()]

    def count(self):
        return len(self.notes)
