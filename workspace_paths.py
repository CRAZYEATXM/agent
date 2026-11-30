import os

GENERATED_CODE_DIR = "generated_py"
GENERATED_TEST_DIR = "agent_tests"


def normalize_new_file_path(
    filepath: str,
    code_dir: str = GENERATED_CODE_DIR,
    test_dir: str = GENERATED_TEST_DIR,
) -> str:
  """
  若 filepath 尚未存在且未指定子資料夾：
  - 測試檔（test_*.py）導向 test_dir
  - 一般新建檔導向 code_dir
  若檔案已存在或已明確帶目錄，維持原路徑。
  """
  cleaned = filepath.strip().strip("`").strip('"').strip("'")
  if not cleaned:
    return cleaned
  if os.path.exists(cleaned):
    return cleaned

  norm = os.path.normpath(cleaned)
  if os.path.dirname(norm) not in ("", "."):
    return norm

  base_name = os.path.basename(norm)
  is_test = base_name.startswith("test_") and base_name.endswith(".py")
  target_dir = test_dir if is_test else code_dir
  return os.path.join(target_dir, base_name)


def resolve_run_args(
    args: list[str],
    test_dir: str = GENERATED_TEST_DIR,
) -> list[str]:
  """若執行測試指令時只寫 test_xxx.py 且根目錄不存在，自動補上 test_dir 路徑"""
  if not args:
    return args
  resolved = list(args)
  for i, token in enumerate(resolved):
    if token.startswith("-"):
      continue
    base = os.path.basename(token)
    if (
        base.startswith("test_")
        and base.endswith(".py")
        and not os.path.exists(token)
    ):
      candidate = os.path.join(test_dir, base)
      if os.path.exists(candidate):
        resolved[i] = candidate
  return resolved


def build_subprocess_env(
    code_dir: str = GENERATED_CODE_DIR,
) -> dict[str, str]:
  """建立子行程環境變數，讓測試檔能順利 import 專案根目錄與 code_dir 模組"""
  env = os.environ.copy()
  cwd = os.getcwd()
  gen_dir = os.path.abspath(code_dir)
  extra_paths = [p for p in (cwd, gen_dir) if p]
  existing_pp = env.get("PYTHONPATH", "")
  if existing_pp:
    extra_paths.append(existing_pp)
  env["PYTHONPATH"] = os.pathsep.join(extra_paths)
  return env