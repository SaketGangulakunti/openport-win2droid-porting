import os
import shutil
import subprocess
import sys

APP_NAME = "OpenPort"
MAIN_FILE = "openport.py"
ICON_FILE = "fahh.ico"

# Clean old builds
for folder in ("build", "dist"):
    if os.path.exists(folder):
        shutil.rmtree(folder)

spec_file = f"{APP_NAME}.spec"
if os.path.exists(spec_file):
    os.remove(spec_file)

cmd = [
    sys.executable,
    "-m",
    "PyInstaller",
    "--onefile",
    "--name",
    APP_NAME,
    "--icon",
    ICON_FILE,
    MAIN_FILE
]

print("Building OpenPort...")
print(" ".join(cmd))

result = subprocess.run(cmd)

if result.returncode == 0:
    print("\nBuild completed successfully!")
    print(f"EXE location: dist\\{APP_NAME}.exe")
else:
    print("\nBuild failed!")