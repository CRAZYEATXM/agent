import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from todo import Task, TodoList


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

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
            Task('Buy groceries', -1)

    def test_Task_5(self):
        task = Task('Fix the roof', 100)
        self.assertEqual(task.priority, 100)

    def test_Task_6(self):
        with self.assertRaises(TypeError):
            Task(123, 3)

    def test_Task_7(self):
        with self.assertRaises(TypeError):
            Task('Call mom', 'high')

    def test_TodoList_8(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 1)
        todo_list.add(task1)
        self.assertEqual(todo_list.pending(), ['Buy milk'])

    def test_TodoList_9(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 1)
        todo_list.add(task1)
        with self.assertRaises(ValueError):
            todo_list.done('Buy bread')

    def test_TodoList_10(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 2)
        todo_list.add(task1)
        todo_list.add(task2)
        self.assertEqual(todo_list.pending(), ['Buy bread', 'Buy milk'])

    def test_TodoList_11(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 2)
        todo_list.add(task1)
        todo_list.add(task2)
        todo_list.done('Buy milk')
        self.assertEqual(todo_list.pending(), ['Buy bread'])

    def test_TodoList_12(self):
        task1 = Task('Buy groceries', 1)
        task2 = Task('Buy groceries', 1)
        task3 = Task('Buy milk', 2)
        self.assertEqual(task1 == task3, False)

    def test_TodoList_13(self):
        todo_list = TodoList()
        task1 = Task('Buy milk', 1)
        task2 = Task('Buy bread', 2)
        todo_list.add(task1)
        todo_list.add(task2)
        todo_list.done('Buy bread')
        self.assertEqual(todo_list.pending(), ['Buy milk'])


if __name__ == '__main__':
    unittest.main()
