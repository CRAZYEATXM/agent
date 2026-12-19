"""CSV 文字處理工具：讀入有標題列的 CSV 文字、依某一欄分組計數、取出前幾名。

用 csv 模組解析，所以用雙引號包起來、裡面有逗號的欄位也能正確讀取。
"""
import csv
import io


def read_rows(csv_text):
    """把有標題列的 CSV 文字讀成 list[dict]；沒有任何內容時回傳 []"""
    reader = csv.DictReader(io.StringIO(csv_text))
    return [dict(row) for row in reader]


def require_columns(csv_text, *names):
    """確認標題列裡有這些欄位，缺少任何一個就丟 ValueError"""
    header = next(csv.reader(io.StringIO(csv_text)), [])
    missing = [n for n in names if n not in header]
    if missing:
        raise ValueError(f"缺少欄位：{missing}")


def count_by(csv_text, key):
    """依 key 欄分組，回傳 {分組: 筆數}；key 欄不存在丟 ValueError"""
    require_columns(csv_text, key)
    counts = {}
    for row in read_rows(csv_text):
        counts[row[key]] = counts.get(row[key], 0) + 1
    return counts


def top_n(counts, n):
    """回傳前 n 名的 (分組, 數量) list：數量由大到小，數量相同時依分組名稱排序"""
    if n < 0:
        raise ValueError("n 不能是負數")
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def format_lines(pairs):
    """[(名稱, 數值), ...] → 每行「名稱: 數值」的多行字串"""
    return "\n".join(f"{name}: {value}" for name, value in pairs)
