"""tests/run_all.py finds the Vulkan and SPIR-V headers a Linux distribution installs (/usr/include/vulkan, /usr/include/spirv).

It looked only at HOOKSHOT_VULKAN_HEADERS / HOOKSHOT_SPIRV_HEADERS and the build's CPM cache: on a Linux PC with the
vulkan-headers and spirv-headers packages and no CPM cache, every check that names {vulkan_headers} or {spirv_headers}
was skipped, or failed with --strict ("not found: vulkan_headers"), 79 of them. Handing such a check /usr/include itself
is no answer: passed as -I or -isystem it moves the system's include folder ahead of the C++ library's, whose
#include_next <stdlib.h> then finds nothing. So the system's headers come as a folder of links to their own folders.

  - a fake system include folder: the headers' folders linked, nothing else of it (its stdlib.h stays out);
  - the environment variable still wins, and a folder without the headers gives None;
  - with the real /usr/include headers (skipped without them and a C++ compiler): a C++ file including <cstdlib> and
    <vulkan/vulkan.h> compiles with the folder run_all gives as -isystem.

python -I -B tests/test_run_all_system_headers.py
"""
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_all_under_test", ROOT / "tests" / "run_all.py")
run_all = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_all)
PROBE = os.path.join("vulkan", "vulkan.h")


@unittest.skipIf(os.name == "nt", "the system's include folders are Linux's")
class SystemHeaders(unittest.TestCase):
    def setUp(self):
        self.saved = run_all.SYSTEM_INCLUDE, os.environ.pop("HOOKSHOT_VULKAN_HEADERS", None), os.environ.get("RX_CPM")
        os.environ["RX_CPM"] = os.path.join(tempfile.gettempdir(), "no-cpm-cache-here")

    def tearDown(self):
        run_all.SYSTEM_INCLUDE = self.saved[0]
        for k, v in (("HOOKSHOT_VULKAN_HEADERS", self.saved[1]), ("RX_CPM", self.saved[2])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def lookup(self):
        return run_all.header_dir("HOOKSHOT_VULKAN_HEADERS", "vulkanheaders-none", PROBE, ("vulkan", "vk_video"))

    def test_links_the_headers_folders_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "vulkan").mkdir()
            (base / "vulkan" / "vulkan.h").write_text("", encoding="utf-8")
            (base / "vk_video").mkdir()
            (base / "stdlib.h").write_text("", encoding="utf-8")
            run_all.SYSTEM_INCLUDE = (str(base / "missing"), str(base))
            d = Path(self.lookup())
            self.assertNotEqual(d, base)
            self.assertTrue((d / "vulkan" / "vulkan.h").exists())
            self.assertTrue((d / "vk_video").is_dir())
            self.assertFalse((d / "stdlib.h").exists(), "the system folder's other headers must stay out")

    def test_variable_wins_and_none_without_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_all.SYSTEM_INCLUDE = (tmp,)
            self.assertIsNone(self.lookup())
            os.environ["HOOKSHOT_VULKAN_HEADERS"] = "/somewhere"
            self.assertEqual(self.lookup(), "/somewhere")

    def test_cxx_with_the_folder_finds_its_own_library(self):
        cxx = next((c for c in ("clang++", "g++", "c++") if shutil.which(c)), None)
        if not cxx or not any(os.path.exists(os.path.join(b, PROBE)) for b in run_all.SYSTEM_INCLUDE):
            self.skipTest("needs a C++ compiler and the system's Vulkan headers")
        d = self.lookup()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "t.cpp"
            src.write_text("#include <cstdlib>\n#include <vulkan/vulkan.h>\nint main() { return VK_SUCCESS; }\n",
                           encoding="utf-8")
            r = subprocess.run([cxx, "-std=c++17", "-isystem", d, str(src), "-o", str(Path(tmp) / "t")],
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
