"""Shared helpers for the test suite."""

from __future__ import annotations

import tempfile
from pathlib import Path

from labsandbox.faults import load_module_from_source
from labsandbox.model import Scenario
from labsandbox.registry import Feature, FeatureRegistry
from labsandbox.runner import Runner
from labsandbox.store import Store

TOY_SOURCE = """
class App:
    def __init__(self):
        self.n = 0
    def inc(self):
        self.n += 1
        return self.n
"""


def toy_module():
    return load_module_from_source(TOY_SOURCE, filename="<toy>")


def toy_registry() -> FeatureRegistry:
    registry = FeatureRegistry()
    registry.register(Feature(name="inc", description="increment"))
    return registry


def temp_store() -> Store:
    directory = tempfile.mkdtemp(prefix="labtest-")
    return Store(Path(directory) / "test.db")


def toy_runner(store: Store | None = None) -> Runner:
    return Runner(registry=toy_registry(), app_class_name="App", project="toy", store=store)


def scenario(sid: str, func, *, features=("inc",), **kwargs) -> Scenario:
    return Scenario(id=sid, func=func, features=tuple(features), **kwargs)
