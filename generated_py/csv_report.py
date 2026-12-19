import csv
from io import StringIO

def summarize(csv_text, key, value):
    reader = csv.DictReader(StringIO(csv_text))
    summary = {}
    for row in reader:
        if key not in row or value not in row:
            raise ValueError("Key or value column does not exist")
        key_value = row[key]
        value_value = row[value]
        if key_value not in summary:
            summary[key_value] = []
        summary[key_value].append(value_value)
    return summary


def format_report(summary):
    sorted_summary = sorted(summary.items(), key=lambda x: (-sum(float(item) for item in x[1]), x[0]))
    return '\n'.join(f"{total}: {', '.join(names)}" for total, names in sorted_summary)
