class Task:
    def __init__(self, name, priority):
        if not isinstance(name, str):
            raise TypeError("Name must be a string")
        if not isinstance(priority, int):
            raise TypeError("Priority must be an integer")
        self._name = name
        self._priority = priority

    @property
    def name(self):
        return self._name

    @property
    def priority(self):
        return self._priority


class TodoList:
    def __init__(self):
        self._tasks = []

    def add(self, task):
        self._tasks.append(task)

    def done(self, name):
        for task in self._tasks:
            if task.name == name:
                self._tasks.remove(task)
                return
        raise ValueError("Task does not exist")

    def pending(self):
        return [task.name for task in sorted(self._tasks, key=lambda x: (-x.priority, self._tasks.index(x)))]

    def __eq__(self, other):
        return self._tasks == other._tasks
