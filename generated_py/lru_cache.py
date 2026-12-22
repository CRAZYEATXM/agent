class LRUCache:
    def __init__(self, capacity):
        if capacity < 0:
            raise ValueError("Capacity must be a non-negative integer")
        self.capacity = capacity
        self.cache = {}
        self.order = []

    def get(self, key):
        if key not in self.cache:
            return -1
        self.order.remove(key)
        self.order.append(key)
        return self.cache[key]

    def put(self, key, value):
        if key in self.cache:
            self.cache[key] = value
            self.order.remove(key)
        else:
            if len(self.cache) >= self.capacity:
                oldest_key = self.order.pop(0)
                del self.cache[oldest_key]
            self.cache[key] = value
        self.order.append(key)

    def __eq__(self, other):
        if not isinstance(other, LRUCache):
            return False
        return self.capacity == other.capacity and self.cache == other.cache and self.order == other.order
