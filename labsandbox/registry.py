"""Feature registry: discovers testable features and tracks coverage.

Features are discovered by introspecting the public methods of the application
class, so a new public method cannot silently escape the testing process: it is
registered automatically and reported as untested until a scenario links to it.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping


class RegistryError(Exception):
    """Invalid registry operation (duplicate, unknown feature, bad link)."""


@dataclass
class Feature:
    name: str
    description: str = ""
    dependencies: tuple[str, ...] = ()
    expected: str = ""
    documented: bool = True
    scenarios: list[str] = field(default_factory=list)


class FeatureRegistry:
    def __init__(self) -> None:
        self._features: dict[str, Feature] = {}

    def __contains__(self, name: object) -> bool:
        return name in self._features

    def __len__(self) -> int:
        return len(self._features)

    def register(self, feature: Feature) -> Feature:
        if feature.name in self._features:
            raise RegistryError(f"feature {feature.name!r} already registered")
        self._features[feature.name] = feature
        return feature

    def get(self, name: str) -> Feature:
        try:
            return self._features[name]
        except KeyError:
            raise RegistryError(f"unknown feature {name!r}") from None

    def all(self) -> list[Feature]:
        return [self._features[n] for n in sorted(self._features)]

    def names(self) -> list[str]:
        return sorted(self._features)

    def discover_class(self, cls: type, docs: Mapping[str, Mapping[str, Any]]) -> list[str]:
        """Register every public method of cls as a feature, enriched with docs when present."""
        discovered: list[str] = []
        for name, member in inspect.getmembers(cls, predicate=inspect.isfunction):
            if name.startswith("_"):
                continue
            doc = docs.get(name)
            if name not in self._features:
                self.register(Feature(
                    name=name,
                    description=(doc or {}).get("description") or (inspect.getdoc(member) or ""),
                    dependencies=tuple((doc or {}).get("dependencies", ())),
                    expected=(doc or {}).get("expected", ""),
                    documented=doc is not None,
                ))
            discovered.append(name)
        return discovered

    def link(self, scenario_id: str, feature_names: Iterable[str]) -> None:
        """Associate a scenario with features. Unknown features are an error, never ignored."""
        for name in feature_names:
            feature = self.get(name)
            if scenario_id not in feature.scenarios:
                feature.scenarios.append(scenario_id)

    def validate(self) -> tuple[list[str], list[str]]:
        """Return (problems, warnings) about the registry's structure."""
        problems: list[str] = []
        warnings: list[str] = []
        for feature in self.all():
            for dep in feature.dependencies:
                if dep not in self._features:
                    problems.append(f"{feature.name} depends on unregistered feature {dep!r}")
            if not feature.documented:
                warnings.append(f"{feature.name} has no documentation entry")
            if not feature.scenarios:
                warnings.append(f"{feature.name} has no linked test scenario")
        problems.extend(self._cycles())
        return problems, warnings

    def _cycles(self) -> list[str]:
        found: list[str] = []
        state: dict[str, int] = {}  # 0 = visiting, 1 = done

        def visit(name: str, path: list[str]) -> None:
            if state.get(name) == 1:
                return
            if state.get(name) == 0:
                found.append("dependency cycle: " + " -> ".join(path + [name]))
                return
            state[name] = 0
            dependencies = self._features[name].dependencies if name in self._features else ()
            for dep in dependencies:
                if dep in self._features:
                    visit(dep, path + [name])
            state[name] = 1

        for name in self.names():
            visit(name, [])
        return found

    def coverage(self, executed_scenarios: Iterable[str]) -> dict[str, Any]:
        """Feature coverage: share of registered features exercised by any executed scenario."""
        executed = set(executed_scenarios)
        covered = sorted(f.name for f in self.all() if executed.intersection(f.scenarios))
        uncovered = sorted(set(self.names()) - set(covered))
        total = len(self._features)
        percent = round(100.0 * len(covered) / total, 1) if total else 0.0
        return {"total": total, "covered": covered, "uncovered": uncovered, "percent": percent}
