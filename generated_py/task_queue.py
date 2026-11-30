class TaskQueue:
    def __init__(self):
        self.tasks = []

    def add_task(self, task, priority, max_retries=3):
        self.tasks.append((task, priority, max_retries))
        self.tasks.sort(key=lambda x: x[1])

    def get_next_task(self):
        if self.tasks:
            task, priority, retries = self.tasks.pop(0)
            return task, priority, retries
        return None, None, None

    def mark_task_complete(self, task):
        self.tasks = [t for t in self.tasks if t[0] != task]

    def mark_task_failed(self, task):
        for i, (t, p, r) in enumerate(self.tasks):
            if t == task:
                self.tasks[i] = (t, p, r - 1)
                if r == 1:
                    self.tasks.pop(i)
                break

    def get_task_status(self, task):
        for t, p, r in self.tasks:
            if t == task:
                return "Pending", p, r
        return "Completed", None, None