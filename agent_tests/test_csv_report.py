import os as _os
import shutil as _shutil
import tempfile as _tempfile
import unittest
from csv_report import summarize, format_report


class TestGenerated(unittest.TestCase):
    # 每個測試在自己的暫存資料夾裡跑：寫出的檔案不會影響其他測試，也不會留在專案資料夾
    def setUp(self):
        self._old_cwd = _os.getcwd()
        self._tmp_dir = _tempfile.mkdtemp()
        _os.chdir(self._tmp_dir)

    def tearDown(self):
        _os.chdir(self._old_cwd)
        _shutil.rmtree(self._tmp_dir, ignore_errors=True)

    def test_summarize_1(self):
        summary = summarize('name,age\nAlice,30\nBob,25', 'age', 'name')
        self.assertEqual(summary, {'30': ['Alice'], '25': ['Bob']})

    def test_summarize_2(self):
        with self.assertRaises(ValueError):
            summarize('name,age\nAlice,30\nBob,25', 'age', 'gender')

    def test_summarize_3(self):
        summary = summarize('name,age\nAlice,"30,000"\nBob,25', 'age', 'name')
        self.assertEqual(summary, {'30,000': ['Alice'], '25': ['Bob']})

    def test_summarize_4(self):
        with self.assertRaises(ValueError):
            summarize('name,age\nAlice,30\nBob,25', 'age', 'name,age')

    def test_summarize_5(self):
        with self.assertRaises(ValueError):
            summarize('name,age\nAlice,30\nBob,25', 'age,', 'name')

    def test_summarize_6(self):
        summary = summarize('name,age\nAlice,30\nBob,25\nCharlie,30', 'age', 'name')
        self.assertEqual(summary, {'30': ['Alice', 'Charlie'], '25': ['Bob']})

    def test_summarize_7(self):
        summary = summarize('name,age\nAlice,"30,000"\nBob,25\nCharlie,"30,000"', 'age', 'name')
        self.assertEqual(summary, {'30,000': ['Alice', 'Charlie'], '25': ['Bob']})

    def test_format_report_8(self):
        summary = summarize('name,age\nAlice,30\nBob,25', 'age', 'name')
        self.assertEqual(summary, {'30': ['Alice'], '25': ['Bob']})

    def test_format_report_9(self):
        with self.assertRaises(ValueError):
            summarize('name,age\nAlice,30\nBob,25', 'age', 'nonexistent')

    def test_format_report_10(self):
        with self.assertRaises(ValueError):
            summarize('name,age\nAlice,30\nBob,25', 'nonexistent', 'name')

    def test_format_report_11(self):
        summary = summarize('name,age\nAlice,"30,000"\nBob,25', 'age', 'name')
        self.assertEqual(summary, {'30,000': ['Alice'], '25': ['Bob']})

    def test_format_report_12(self):
        report = format_report({'30': ['Alice'], '25': ['Bob']})
        self.assertEqual(report, '30: Alice\n25: Bob')

    def test_format_report_13(self):
        report = format_report({'30': ['Alice'], '25': ['Bob'], '20': ['Charlie', 'David']})
        self.assertEqual(report, '30: Alice\n25: Bob\n20: Charlie, David')


if __name__ == '__main__':
    unittest.main()
