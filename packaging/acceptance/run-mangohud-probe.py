"""Run the source acceptance probe without ambient Python imports."""
import runpy
import sys

sys.path.insert(0, "/source/src")
print("Loading MangoHud acceptance probe", flush=True)
runpy.run_path("/source/packaging/acceptance/real-mangohud.py", run_name="__main__")
