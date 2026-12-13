import unittest
from todo import Task, TodoList


class TestGenerated(unittest.TestCase):
    def test_Task_1(self):
        task = Task('Buy groceries', 2)
        self.assertEqual(task.name, 'Buy groceries')

    def test_Task_2(self):
        task = Task('Buy groceries', 2)
        self.assertEqual(task.priority, 2)

    def test_Task_3(self):
        with self.assertRaises(TypeError):
            Task('Buy groceries', 'two')

    def test_Task_4(self):
        with self.assertRaises(ValueError):
            Task('', 2)

    def test_Task_5(self):
        with self.assertRaises(TypeError):
            Task(123, 2)

    def test_Task_6(self):
        with self.assertRaises(TypeError):
            Task('Buy groceries', 2.5)

    def test_TodoList_7(self):
        todo = TodoList()
        task1 = Task('Buy milk', 1)
        todo.add(task1)
        self.assertEqual(todo.pending(), ['Buy milk'])

    def test_TodoList_8(self):
        todo = TodoList()
        task1 = Task('Buy milk', 1)
        todo.add(task1)
        with self.assertRaises(ValueError):
            todo.done('Buy bread')

    def test_TodoList_9(self):
        todo = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 2)
        todo.add(task1)
        todo.add(task2)
        todo.done('Buy milk')
        self.assertEqual(todo.pending(), ['Buy bread'])

    def test_TodoList_10(self):
        task1 = Task('Task1', 1)
        task2 = Task('Task1', 1)
        task3 = Task('Task2', 1)
        self.assertEqual(task1 == task3, False)

    def test_TodoList_11(self):
        todo = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy milk', 2)
        todo.add(task1)
        todo.add(task2)
        todo.done('Buy milk')
        self.assertEqual(todo.pending(), ['Buy milk'])

    def test_TodoList_12(self):
        todo = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 1)
        todo.add(task1)
        todo.add(task2)
        todo.done('Buy milk')
        todo.done('Buy bread')
        self.assertEqual(todo.pending(), [])

    def test_TodoList_13(self):
        todo = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 2)
        todo.add(task1)
        todo.add(task2)
        todo.done('Buy bread')
        todo.done('Buy milk')
        self.assertEqual(todo.pending(), [])

    def test_TodoList_14(self):
        todo = TodoList()
        task1 = Task('Task1', 1)
        task2 = Task('Task2', 2)
        task3 = Task('Task3', 1)
        todo.add(task1)
        todo.add(task2)
        todo.add(task3)
        todo.done('Task2')
        self.assertEqual(todo.pending(), ['Task1', 'Task3'])

    def test_TodoList_15(self):
        todo = TodoList()
        task1 = Task('Task1', 1)
        task2 = Task('Task1', 1)
        todo.add(task1)
        todo.add(task2)
        todo.done('Task1')
        self.assertEqual(todo.pending(), ['Task1'])

    def test_TodoList_16(self):
        todo = TodoList()
        task1 = Task('Task1', 1)
        task2 = Task('Task1', 2)
        todo.add(task1)
        todo.add(task2)
        todo.done('Task1')
        self.assertEqual(todo.pending(), ['Task1'])


if __name__ == '__main__':
    unittest.main()
