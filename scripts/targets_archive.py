"""Reproduce the sealed first run in a dedicated subprocess."""
from importlib.util import module_from_spec, spec_from_file_location
import runpy
import sys

from scripts.targets_eval import ROOT,load


if __name__=="__main__":
    load()
    name = "backend.discovery.targets.language"
    spec = spec_from_file_location(name,ROOT/"archive/language.py")
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    runpy.run_module("scripts.targets_runner",run_name="__main__")
