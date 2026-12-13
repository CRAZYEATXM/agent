import re


def slugify(s):
    s = s.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def truncate(s, n):
    if n < 0:
        raise ValueError
    if len(s) > n:
        return s[:n] + '...'
    return s
