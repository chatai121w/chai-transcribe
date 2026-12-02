# -*- coding: utf-8 -*-
import subprocess
import sys
import unittest
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent

# תהליך נפרד, כדי לא לשנות את עדיפות הבדיקות עצמן. מתחיל נמוך, כמו תחת שירות התזמון
CODE = """
import ctypes, psutil, process_priority as p
psutil.Process().ionice(psutil.IOPRIO_LOW)
k = p._kernel32(); low = ctypes.c_ulong(2)
k.SetProcessInformation(k.GetCurrentProcess(), 0, ctypes.byref(low), 4)
print(int(psutil.Process().ionice()), p.memory_priority())
p.use_normal_disk_and_memory_priority()
print(int(psutil.Process().ionice()), p.memory_priority())
"""


@unittest.skipUnless(sys.platform == "win32", "עדיפות דיסק וזיכרון קיימת כך רק בחלונות")
class ProcessPriorityTests(unittest.TestCase):
    def test_raises_a_low_priority_process_to_normal(self):
        out = subprocess.run([sys.executable, "-c", CODE], cwd=SERVER_DIR, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.split(), ["1", "2", "2", "5"], out.stderr)


if __name__ == "__main__":
    unittest.main()
