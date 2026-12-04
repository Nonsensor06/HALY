"""
Wspólny loader testów: wyciąga wybrane funkcje i stałe z haly.py przez AST,
bez uruchamiania pętli głównej i bez importu bibliotek Windows/Ollama.
"""
import ast
import json
import math
import re
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
HALY_PATH = PROJECT_DIR / "haly.py"

SHARED_CONSTANTS = {"COMMAND_PATTERN_BODY", "ALLOWED_KEYS", "SKILL_REGISTRY"}


def load_haly(function_names, constant_names=SHARED_CONSTANTS, extra_namespace=None):
    tree = ast.parse(HALY_PATH.read_text(encoding="utf-8"))
    constants = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in constant_names
    ]
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in function_names
    ]
    missing = (set(function_names) - {n.name for n in functions}) | (
        set(constant_names) - {n.targets[0].id for n in constants}
    )
    if missing:
        raise AssertionError(f"Not found in haly.py: {sorted(missing)}")
    namespace = {"re": re, "json": json, "math": math}
    if extra_namespace:
        namespace.update(extra_namespace)
    module = ast.Module(body=constants + functions, type_ignores=[])
    exec(compile(module, str(HALY_PATH), "exec"), namespace)
    return namespace
