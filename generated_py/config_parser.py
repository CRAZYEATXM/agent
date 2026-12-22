def parse_config(text: str) -> dict:
    result = {}
    for item in text.split(';'):
        item = item.strip()
        if not item:
            continue
        if '=' not in item:
            raise ValueError
        key, value = item.split('=', 1)
        key = key.strip()
        value = value.strip()
        if not key or not value:
            raise ValueError
        result[key] = value
    return result
