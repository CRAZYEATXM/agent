class BoundedQueue:
    def __init__(self, capacity):
        if capacity <= 0:
            raise ValueError
        self.capacity = capacity
        self.queue = []

    def enqueue(self, x):
        if len(self.queue) >= self.capacity:
            raise OverflowError
        self.queue.append(x)

    def dequeue(self):
        if len(self.queue) == 0:
            raise IndexError
        return self.queue.pop(0)

    def is_full(self):
        return len(self.queue) == self.capacity

    def is_empty(self):
        return len(self.queue) == 0

    def __len__(self):
        return len(self.queue)

    def __eq__(self, other):
        if not isinstance(other, BoundedQueue):
            return False
        return self.capacity == other.capacity and self.queue == other.queue
