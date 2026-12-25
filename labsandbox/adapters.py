"""Project adapters: the single interface through which a project is registered with the laboratory.

A project supplies a ProjectAdapter (see lab_suites/shop_project.py). The
laboratory knows nothing else about the project, which keeps the engine
reusable: the same runner, simulator, mutation tester and reports work for any
project that can be loaded from source and exposes a class of features.
"""

from __future__ import annotations

import dataclasses
import importlib
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Mapping

from labsandbox.faults import MutationOperator, load_module_from_source
from labsandbox.model import Scenario
from labsandbox.registry import FeatureRegistry
from labsandbox.runner import Runner
from labsandbox.store import Store

REPO_ROOT = Path(__file__).resolve().parents[1]


class AdapterError(Exception):
    """A project adapter is malformed or cannot be loaded."""


@dataclass(frozen=True)
class ProjectAdapter:
    name: str
    source_path: str  # relative to the repository root
    app_class_name: str
    scenarios: tuple[Scenario, ...]
    feature_docs: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    mutation_operators: tuple[MutationOperator, ...] = ()
    adapter_module: str = ""  # dotted import path, filled in by load_adapter

    def __post_init__(self) -> None:
        ids = [s.id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            raise AdapterError(f"{self.name}: duplicate scenario ids {dupes}")
        names = [m.name for m in self.mutation_operators]
        if len(names) != len(set(names)):
            raise AdapterError(f"{self.name}: duplicate mutation operator names")

    def read_source(self) -> str:
        path = REPO_ROOT / self.source_path
        if not path.exists():
            raise AdapterError(f"{self.name}: source file {self.source_path} not found")
        return path.read_text(encoding="utf-8")

    def build(self, store: Store | None = None, *, isolation: str = "thread") -> "Lab":
        """Wire the project into the laboratory. isolation is 'thread' or 'subprocess'."""
        source = self.read_source()
        module = load_module_from_source(source, filename=self.source_path)
        if not hasattr(module, self.app_class_name):
            raise AdapterError(f"{self.name}: {self.source_path} defines no {self.app_class_name!r}")
        registry = FeatureRegistry()
        registry.discover_class(getattr(module, self.app_class_name), self.feature_docs)
        for scenario in self.scenarios:
            registry.link(scenario.id, scenario.features)
        executor = None
        if isolation == "subprocess":
            from labsandbox.isolation import SubprocessExecutor
            executor = SubprocessExecutor(self.adapter_module)
        elif isolation != "thread":
            raise AdapterError(f"unknown isolation mode {isolation!r}")
        runner = Runner(registry=registry, app_class_name=self.app_class_name, project=self.name, store=store,
                        executor=executor, coverage_file=self.source_path)
        return Lab(adapter=self, module=module, registry=registry, runner=runner, source=source)


@dataclass
class Lab:
    """A project wired into the laboratory: discovered features, scenarios, runner and source."""

    adapter: ProjectAdapter
    module: ModuleType
    registry: FeatureRegistry
    runner: Runner
    source: str

    @property
    def scenarios(self) -> tuple[Scenario, ...]:
        return self.adapter.scenarios


def load_adapter(dotted_name: str) -> ProjectAdapter:
    """Import a module by name and return its PROJECT attribute."""
    try:
        module = importlib.import_module(dotted_name)
    except ImportError as exc:
        raise AdapterError(f"cannot import project module {dotted_name!r}: {exc}") from exc
    project = getattr(module, "PROJECT", None)
    if not isinstance(project, ProjectAdapter):
        raise AdapterError(f"{dotted_name} must define PROJECT = ProjectAdapter(...)")
    return dataclasses.replace(project, adapter_module=dotted_name)
