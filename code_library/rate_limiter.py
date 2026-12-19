"""固定視窗限流器：每個使用者在 window 秒內最多 limit 次請求。

allow(user, now) 回傳 True/False；now 由呼叫端傳入（方便測試），單位是秒。
limit 或 window 不是正數丟 ValueError。
"""


class RateLimiter:
    def __init__(self, limit, window):
        if limit <= 0 or window <= 0:
            raise ValueError("limit 和 window 都要是正數")
        self.limit = limit
        self.window = window
        self._start = {}
        self._count = {}

    def allow(self, user, now):
        start = self._start.get(user)
        if start is None or now - start >= self.window:
            self._start[user] = now
            self._count[user] = 0
        if self._count[user] >= self.limit:
            return False
        self._count[user] += 1
        return True
