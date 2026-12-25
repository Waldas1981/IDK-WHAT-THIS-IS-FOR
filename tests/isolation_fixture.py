"""Fixture project for isolation tests. Scenarios here are trivial; the tests supply hostile source text."""

from labsandbox.adapters import ProjectAdapter
from labsandbox.model import Scenario


def _ok(ctx) -> None:
    ctx.obs.check(True, "fixture scenario ran")


def _allocate(ctx) -> None:
    buf = bytearray(900 * 1024 * 1024)  # far above the memory cap used in the test
    ctx.obs.check(len(buf) > 0, "allocated")


SCENARIOS = (
    Scenario(id="fixture.ok", func=_ok, features=("fixture",), timeout_s=5.0),
    Scenario(id="fixture.allocate", func=_allocate, features=("fixture",), timeout_s=5.0),
)

PROJECT = ProjectAdapter(name="isolation-fixture", source_path="demo_app/shop.py", app_class_name="Shop",
                         scenarios=SCENARIOS)
