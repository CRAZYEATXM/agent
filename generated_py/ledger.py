import json
import os


class Ledger:
    def __init__(self, path):
        self.path = path
        self.entries = []
        self.next_id = 1
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.entries = data.get("entries", [])
            self.next_id = data.get("next_id", len(self.entries) + 1)

    def _save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"entries": self.entries, "next_id": self.next_id}, f, ensure_ascii=False)

    def add(self, desc, amount):
        if amount < 0:
            raise ValueError("Amount cannot be negative")
        entry_id = self.next_id
        self.next_id += 1
        self.entries.append({"id": entry_id, "desc": desc, "amount": amount})
        self._save()
        return entry_id

    def remove(self, id):
        for entry in self.entries:
            if entry["id"] == id:
                self.entries.remove(entry)
                self._save()
                return
        raise ValueError("Entry not found")

    def balance(self):
        return sum(entry["amount"] for entry in self.entries)

    def find(self, keyword):
        k = keyword.lower()
        return [entry["desc"] for entry in self.entries if k in entry["desc"].lower()]
