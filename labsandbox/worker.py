"""Worker entry point: executes one scenario from a JSON request on stdin.

Protocol: the request is a single JSON object on stdin. The result is printed
on stdout as one line prefixed with LABRESULT:. Anything the scenario prints
goes to stderr, so it cannot corrupt the protocol.
"""

from __future__ import annotations

import json
import sys

from labsandbox.faults import load_module_from_source
from labsandbox.isolation import RESULT_PREFIX
from labsandbox.runner import Runner


def _find_scenario(adapter, scenario_id: str):  # noqa: ANN001, ANN202
    from labsandbox.selfcheck import CANARIES  # canaries are verified through the same path
    for scenario in adapter.scenarios:
        if scenario.id == scenario_id:
            return scenario
    for scenario, _expected in CANARIES:
        if scenario.id == scenario_id:
            return scenario
    raise LookupError(f"scenario {scenario_id!r} is not registered in {adapter.name}")


def main() -> int:
    request = json.loads(sys.stdin.read())
    from labsandbox.adapters import load_adapter
    adapter = load_adapter(request["adapter"])
    scenario = _find_scenario(adapter, request["scenario"])
    module = load_module_from_source(request["source"], filename=adapter.source_path)
    runner = Runner(app_class_name=adapter.app_class_name, coverage_file=adapter.source_path)
    real_stdout = sys.stdout
    sys.stdout = sys.stderr  # scenario output must not corrupt the protocol
    try:
        result = runner.run_one(scenario, module, seed=request["seed"], iteration=request["iteration"],
                                mutant=request["mutant"], run_id=request["run_id"],
                                collect_coverage=request["collect_coverage"])
    finally:
        sys.stdout = real_stdout
    real_stdout.write(RESULT_PREFIX + json.dumps(result.to_dict()) + "\n")
    real_stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
