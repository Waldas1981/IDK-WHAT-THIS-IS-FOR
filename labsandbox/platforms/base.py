"""Platform adapter contract.

An adapter describes one platform's development process: which tools it needs, how to
install, build, launch and test a project, and which completion categories each command
can prove. Adapters never report success themselves; the pipeline runs the commands and
records what actually happened.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Completion categories (section 22.8), in order.
CATEGORIES: tuple[tuple[str, str], ...] = (
    ("source_written", "Source code written"),
    ("dependencies_configured", "Dependencies configured"),
    ("compilation", "Compilation successful"),
    ("artifact", "Build artifact generated"),
    ("launched", "Application launched"),
    ("features_loaded", "Features loaded"),
    ("unit_tests", "Unit tests passed"),
    ("integration_tests", "Integration tests passed"),
    ("end_to_end_tests", "End-to-end tests passed"),
    ("regression_tests", "Regression tests passed"),
    ("compatibility", "Compatibility verified"),
    ("acceptance", "Final acceptance criteria satisfied"),
)
CATEGORY_KEYS: tuple[str, ...] = tuple(k for k, _ in CATEGORIES)
# Never satisfied by a command. Only the user can supply acceptance criteria.
USER_DEFINED_CATEGORIES = frozenset({"acceptance"})
STAGES = ("install", "build", "launch", "test")


@dataclass(frozen=True)
class ToolRequirement:
    name: str
    probe: tuple[str, ...]  # argv that prints a version and exits 0 when the tool works
    purpose: str
    min_version: str | None = None  # dotted numbers, e.g. "21" or "18.0"
    install_hint: str = ""


@dataclass(frozen=True)
class CommandSpec:
    stage: str  # one of STAGES
    categories: tuple[str, ...]  # completion categories this command can satisfy
    argv: tuple[str, ...]
    purpose: str
    network: str = "off"
    timeout_s: float = 120.0
    expect: str | None = None  # substring that must appear in stdout for success
    memory_mb: int = 2048


@dataclass(frozen=True)
class ProjectProfile:
    platform: str
    language: str
    framework: str
    build_system: str
    install_method: str
    launch_method: str
    test_method: str
    dependencies: tuple[str, ...] = ()
    docs: tuple[str, ...] = ()  # official documentation to consult
    limitations: tuple[str, ...] = ()


class PlatformAdapter:
    name: str = ""
    marker_files: tuple[str, ...] = ()

    def detect(self, project: Path) -> bool:
        return any((project / marker).exists() for marker in self.marker_files)

    def profile(self, project: Path) -> ProjectProfile:  # pragma: no cover - abstract
        raise NotImplementedError

    def tools(self) -> tuple[ToolRequirement, ...]:  # pragma: no cover - abstract
        raise NotImplementedError

    def commands(self) -> tuple[CommandSpec, ...]:  # pragma: no cover - abstract
        raise NotImplementedError

    def not_applicable(self) -> frozenset[str]:
        """Categories that do not apply to this platform. Must be justified in the profile."""
        return frozenset()
