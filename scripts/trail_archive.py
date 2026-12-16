"""Process-local version selection for the byte-verified historical v4 replay."""
from importlib.util import module_from_spec, spec_from_file_location
import runpy
import sys

from scripts.trail_eval import ROOT, validate


if __name__ == "__main__":
    validate(ROOT)
    name = "backend.discovery.dialogue"
    spec = spec_from_file_location(name, ROOT/"archive/dialogue.py")
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    runpy.run_module("scripts.roles_runner",run_name="__main__")
