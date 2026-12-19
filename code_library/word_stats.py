"""文字統計：單字數、最常出現的單字、平均單字長度。

單字定義：連續的英文字母或數字（用正規表示式 [A-Za-z0-9]+ 切），比較時不分大小寫（一律轉小寫）。
"""
import re
from collections import Counter

_WORD = re.compile(r"[A-Za-z0-9]+")


def words(text):
    return [w.lower() for w in _WORD.findall(text)]


def word_count(text):
    return len(words(text))


def most_common(text, n=1):
    """回傳前 n 個 (單字, 次數)：次數由大到小，次數相同時依單字字母順序"""
    counts = Counter(words(text))
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def average_length(text):
    ws = words(text)
    return round(sum(len(w) for w in ws) / len(ws), 2) if ws else 0
