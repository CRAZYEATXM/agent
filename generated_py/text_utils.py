import re
from collections import Counter

def is_palindrome(s):
    cleaned = re.sub(r'[^a-zA-Z]', '', s).lower()
    return cleaned == cleaned[::-1]


import re
from collections import Counter


def word_count(s):
    words = re.findall(r'\b\w+\b', s)
    return dict(Counter(words))
