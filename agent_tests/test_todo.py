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
        with self.assertRaises(TypeError):
            Task('Buy groceries', 2.5)

    def test_TodoList_5(self):
        todo_list = TodoList()
        task = Task('Buy groceries', 2)
        todo_list.add(task)
        self.assertEqual(todo_list.pending(), ['Buy groceries'])

    def test_TodoList_6(self):
        todo_list = TodoList()
        task = Task('Buy groceries', 2)
        todo_list.add(task)
        with self.assertRaises(ValueError):
            todo_list.done('Clean house')

    def test_TodoList_7(self):
        todo_list = TodoList()
        task1 = Task('Buy groceries', 2)
        task2 = Task('Clean house', 1)
        todo_list.add(task1)
        todo_list.add(task2)
        todo_list.done('Buy groceries')
        self.assertEqual(todo_list.pending(), ['Clean house'])

    def test_TodoList_8(self):
        todo_list = TodoList()
        task1 = Task('Buy groceries', 2)
        task2 = Task('Clean house', 1)
        todo_list.add(task1)
        todo_list.add(task2)
        self.assertEqual(todo_list.pending(), ['Clean house', 'Buy groceries'])

    def test_TodoList_9(self):
        t1 = Task('task1', 1)
        t2 = Task('task1', 1)
        t3 = Task('task2', 2)
        self.assertEqual(t1 == t3, False)


if __name__ == '__main__':
    unittest.main()
