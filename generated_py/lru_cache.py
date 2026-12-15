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
        if self.capacity == 0:
            raise ValueError("Capacity must be greater than 0")
        if key in self.cache:
            self.cache[key] = value
        else:
            if len(self.cache) >= self.capacity:
                oldest_key = self.order.pop(0)
                del self.cache[oldest_key]
            self.cache[key] = value
        self.order.append(key)

    def __eq__(self, other):
        if not isinstance(other, LRUCache):
            return False
        if self.capacity != other.capacity:
            return False
        if self.cache != other.cache:
            return False
        return True
