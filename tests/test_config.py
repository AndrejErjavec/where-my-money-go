import os
import tempfile
import unittest
from pathlib import Path

from app.config import load_environment


class ConfigTests(unittest.TestCase):
    def test_loads_dotenv_without_overriding_process_environment(self):
        variable = "TRANSACTION_CATEGORIZER_DOTENV_TEST"
        original = os.environ.get(variable)
        try:
            with tempfile.TemporaryDirectory() as directory:
                env_file = Path(directory) / ".env"
                env_file.write_text(f"{variable}=from-file\n", encoding="utf-8")

                os.environ.pop(variable, None)
                self.assertTrue(load_environment(env_file))
                self.assertEqual(os.environ[variable], "from-file")

                os.environ[variable] = "from-process"
                load_environment(env_file)
                self.assertEqual(os.environ[variable], "from-process")
        finally:
            if original is None:
                os.environ.pop(variable, None)
            else:
                os.environ[variable] = original


if __name__ == "__main__":
    unittest.main()
