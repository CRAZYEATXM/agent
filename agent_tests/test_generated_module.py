# agent_tests\test_generated_module.py

import unittest
from generated_py.generated_module import fetch_news, display_news

class TestGeneratedModule(unittest.TestCase):
    def test_fetch_news(self):
        news = fetch_news()
        self.assertIsNotNone(news)
        self.assertIsInstance(news, str)

    def test_display_news(self):
        news = "Test news"
        display_news(news)
        # Since display_news prints to stdout, we can't directly test the output
        # Instead, we can check if the function executes without errors

if __name__ == '__main__':
    unittest.main()