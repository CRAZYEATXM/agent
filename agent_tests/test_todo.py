import unittest
from todo import Task, TodoList


class TestGenerated(unittest.TestCase):
    def test_Task_1(self):
        task = Task('Buy milk', 1)
        self.assertEqual(task.name, 'Buy milk')

    def test_Task_2(self):
        task = Task('Buy milk', 1)
        self.assertEqual(task.priority, 1)

    def test_Task_3(self):
        with self.assertRaises(TypeError):
            Task('Buy milk', '1')

    def test_Task_4(self):
        with self.assertRaises(ValueError):
            Task('', 1)

    def test_Task_5(self):
        with self.assertRaises(TypeError):
            Task(123, 1)

    def test_Task_6(self):
        with self.assertRaises(TypeError):
            Task('Buy milk', 1.5)

    def test_Task_7(self):
        task = Task('Buy milk', 1)
        task._priority = 2
        self.assertEqual(task.priority, 2)

    def test_Task_8(self):
        task = Task('Buy milk', 1)
        task._name = 'Buy eggs'
        self.assertEqual(task.name, 'Buy eggs')

    def test_TodoList_9(self):
        todo_list = TodoList()
        task = Task('Buy milk', 1)
        todo_list.add(task)
        self.assertEqual(todo_list.pending(), ['Buy milk'])

    def test_TodoList_10(self):
        todo_list = TodoList()
        task = Task('Buy milk', 1)
        todo_list.add(task)
        with self.assertRaises(ValueError):
            todo_list.done('Buy bread')

    def test_TodoList_11(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 2)
        todo_list.add(task1)
        todo_list.add(task2)
        todo_list.done('Buy milk')
        self.assertEqual(todo_list.pending(), ['Buy bread'])

    def test_TodoList_12(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 2)
        task2 = Task('Buy bread', 1)
        todo_list.add(task1)
        todo_list.add(task2)
        self.assertEqual(todo_list.pending(), ['Buy bread', 'Buy milk'])


if __name__ == '__main__':
    unittest.main()
