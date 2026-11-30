import unittest
from generated_py.task_queue import TaskQueue

class TestTaskQueue(unittest.TestCase):
    def setUp(self):
        self.task_queue = TaskQueue()

    def test_add_task(self):
        self.task_queue.add_task("task1", priority=2)
        self.task_queue.add_task("task2", priority=1)
        self.assertEqual(self.task_queue.tasks, [("task2", 1, 3), ("task1", 2, 3)])

    def test_get_next_task(self):
        self.task_queue.add_task("task1", priority=2)
        self.task_queue.add_task("task2", priority=1)
        task, priority, retries = self.task_queue.get_next_task()
        self.assertEqual(task, "task2")
        self.assertEqual(priority, 1)
        self.assertEqual(retries, 3)

    def test_mark_task_complete(self):
        self.task_queue.add_task("task1", priority=2)
        self.task_queue.mark_task_complete("task1")
        self.assertEqual(self.task_queue.tasks, [])

    def test_mark_task_failed(self):
        self.task_queue.add_task("task1", priority=2)
        self.task_queue.mark_task_failed("task1")
        self.assertEqual(self.task_queue.tasks, [])

if __name__ == '__main__':
    unittest.main()