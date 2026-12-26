# Feature traceability matrix

Status values: NOT STARTED, IN PROGRESS, IMPLEMENTED, VERIFIED, BLOCKED.
A row is VERIFIED only when an automated test or a recorded run demonstrates it.

**Source limitation.** The original reference document (Parts 0–24, Appendices A–G) is not in
this repository. This matrix maps the sections of the build prompt received in this session
(sections 1–26). Appendix and Part-level rows must be added once the reference is supplied.

The repository today is a *sandbox testing laboratory* (feature discovery, scenario runner,
mutation testing, repair search, results store, reports) with a demo shop as the system under
test. It is not a coding agent. Most rows below are therefore NOT STARTED.

| § | Requirement | Status | Implementation | Verification | Limitations |
|---|---|---|---|---|---|
| 3 | Agent loop (perception → verification → completion) | NOT STARTED | — | — | No LLM integration exists. |
| 3 | Checkpointing, replay, resume | PARTIAL | `labsandbox/store.py` records runs and results; `labsandbox/cli.py replay` replays scenarios with a seed | `tests/test_store_triage.py`, `tests/test_cli.py` | Lab replay, not agent-session replay. |
| 4 | Model providers, routing, fallback, streaming, token/cost tracking | NOT STARTED | — | — | No provider adapters; no API keys configured. |
| 5 | File operations (read/write/edit/glob/snapshots/undo) | NOT STARTED as product tools | Lab reads and writes only via project adapters | — | — |
| 5 | Execution: subprocess with timeouts | VERIFIED (timeouts, crashes, memory cap) | `labsandbox/isolation.py` (`SubprocessExecutor`), `labsandbox/worker.py` | `tests/test_isolation.py`: clean pass in a child process; full 32-scenario baseline and mutation path run isolated and match in-process verdicts (12/12 kills, identical kill set); a hanging import is killed by the parent; a worker exit is an error; a 256 MB cap raises MemoryError while the same scenario passes uncapped | Limits are timeout, address space, and process isolation only. No network or filesystem restriction. |
| 5 | Browser automation, LSP, tree-sitter, Git tools, MCP, external integrations | NOT STARTED | — | — | — |
| 6 | Context engineering and compaction | NOT STARTED | — | — | — |
| 7 | Memory tiers, AGENTS.md / CLAUDE.md | NOT STARTED | — | — | — |
| 8 | Sandboxing: OS, Docker, Podman, microVM, remote | PARTIAL: process isolation only | `isolation.py` | `tests/test_isolation.py` (see §5) | No Docker/Podman/microVM backend; no network or filesystem restriction; no egress control. |
| 9 | Permission modes and granular permissions | NOT STARTED | — | — | Lab has no permission engine. |
| 9 | Lifecycle hooks | NOT STARTED | — | — | — |
| 9 | Secret redaction, audit log | NOT STARTED | — | — | The results DB stores scenario traces; no redaction pass. |
| 10 | Multi-agent system | NOT STARTED | — | — | Lab has no agent roles. Any future roles must be labelled as simulated roles in one process. |
| 11 | Syntax, type, unit, integration, lint, build, security checks | PARTIAL | Full scenario suite (`python3 -m labsandbox cycle`), unit suite (`tests/`), pyflakes run manually | Unit suite 70 tests OK | No type checker, linter, or build gate wired into the lab. |
| 11 | Independent code review, browser verification | NOT STARTED | — | — | — |
| 12 | Branch/worktree/commit/PR delivery | NOT STARTED as product feature | Manual git use only | — | — |
| 13 | Desktop, web, IDE, mobile, CLI surfaces | PARTIAL | CLI (`labsandbox/cli.py`); static HTML dashboard (`reports/dashboard.html`) | `tests/test_cli.py` | Dashboard is static; no desktop, IDE, or mobile surfaces. |
| 14 | Skills, plugins, MCP, custom subagents | PARTIAL | `ProjectAdapter` lets a project be plugged in without changing the core | `tests/test_workflows.py` | No skills, plugins, MCP, or trust model. |
| 15 | Cost tracking, budgets, rate limits | NOT STARTED | — | — | — |
| 16 | Operations: scheduling, queues, circuit breakers, shutdown | NOT STARTED | — | — | — |
| 17 | Repository intelligence (affected analysis, build cache) | NOT STARTED | — | — | — |
| 18 | MCP security (allowlists, hashing, approval) | NOT STARTED | — | — | — |
| 19 | Evaluation: scenario suites, mutation testing, deterministic grading | PARTIAL | Scenario suite (32 scenarios), mutation testing (12 operators), per-run results store | `docs/evidence/cycle-output.txt` | No SWE-bench-style, pass@k, or LLM-judge evaluation. Mutants were written knowing the tests, so the score is biased. |
| 19 | Autonomous repair | PARTIAL | `labsandbox/repair.py`: coverage-based Ochiai localisation, generic edit tiers, full-suite acceptance on two seeds, isolated certification | Run results recorded in `docs/evidence/repair-results.txt` | Repairs only defects reachable by the generic edit vocabulary. Accepted fixes are verified by the suite, not proven correct. |
| 20 | Human-in-the-loop approvals | NOT STARTED | — | — | — |
| 21 | Self-improvement | NOT STARTED | — | — | — |
| 22 | Multimodal (images, PDFs, diagrams) | NOT STARTED | — | — | — |
| 23 | Product quality (architecture, logging, security defaults) | PARTIAL | Modular packages, typed dataclasses, structured results store | Unit suite | Logging is not structured; no secure-defaults review. |
| 24 | Implementation rules | PARTIAL | No fabricated results in the lab; tests exist for the lab's own behaviour | Unit suite | Several rules apply only to a product that does not exist yet. |
| 25 | Stages 1–8 (audit → final audit) | IN PROGRESS | Stage 1 audit: this document. Stage 3 core: sandbox subprocess and repair search only. | — | Stages 3–8 are largely not started. |
| 26 | Final acceptance criteria | NOT MET | — | — | See the rows above. |

## Part 22: universal software creation, building, execution and testing

Evidence for "VERIFIED" rows comes from `tests/test_platforms.py` (13 tests on real fixture projects) and from `python3 -m labsandbox pipeline <dir>` runs.

| § | Requirement | Status | Implementation | Verification | Limitations |
|---|---|---|---|---|---|
| 22.1 | Project capability detection and profile | IMPLEMENTED | `labsandbox/platforms/adapters.py` (`ProjectProfile`), `detect()` | `DetectionTests`: each fixture maps to its adapter; unknown project is unsupported | Detection uses marker files only. Version and framework detection is per adapter, not general. |
| 22.2 | Modular adapter architecture | IMPLEMENTED | `labsandbox/platforms/base.py` (contract), `adapters.py` (6 adapters) | Adapters run through the same pipeline | Adapters: Python application, Node/JavaScript, native C, HTTP API service, SQLite database (all VERIFIED on fixtures), and Minecraft Java mod (build path only, BLOCKED here). Every other listed platform is NOT STARTED, see below. |
| 22.3 | Pipeline: environment, copy, install, build, launch, test | VERIFIED for Python, Node, C, API service and SQLite; BLOCKED for Minecraft | `labsandbox/pipeline.py`, `labsandbox/sandbox_exec.py` | `PipelinePassTests`, `PipelineHonestyTests`; CLI runs | Minecraft: tools missing here, so only the blocked path ran. Stage 4 (launch) and Stage 5 (feature discovery) are limited to the commands each adapter declares. |
| 22.3 | Fix errors and rebuild automatically | NOT STARTED | — | — | The pipeline reports failures; it does not diagnose or edit code. |
| 22.4 A–C | Minecraft environment identification and Gradle build | BLOCKED (Java compiler unavailable) | `MinecraftJavaModAdapter`, `docs/MINECRAFT_SETUP.md` | Blocked path tested with tools mocked missing (`test_missing_tools_block_everything_and_claim_nothing`) | Java, javac and Gradle are not installed in this sandbox. Maven, Gradle, Adoptium and mod-loader hosts are unreachable. A JDK runtime exists on PyPI (jdk4py) but has no compiler module. No javac or ECJ was found on PyPI or npm. No mod was built. Loader-specific setup is NOT implemented. Official docs (Fabric, NeoForge, Forge) are listed in the profile but were NOT fetched or verified in this session. |
| 22.4 D–I | Minecraft client/server launch, gameplay tests, virtual player, test worlds, crash detection | NOT STARTED | — | — | Needs a Java runtime, a loader test harness, and a headless or graphical client. None is available here. |
| 22.5 | Unity, Unreal, Godot, websites, desktop, mobile testing | NOT STARTED | — | — | Listed in `PLANNED_PLATFORMS`. Not claimed. Browser automation needs a browser binary. Puppeteer and Playwright download theirs from hosts that are not reachable here. Game engines and mobile SDKs are not installed, and their installers are not reachable. |
| 22.6 | Feature-to-test mapping | PARTIAL | Each `CommandSpec` declares the completion categories it proves. API and database fixtures map features to HTTP checks and table checks. | Pipeline tests | No per-feature mapping for user projects yet. |
| 22.7 | Missing tools: install and configure | NOT STARTED | Pipeline reports missing tools with install hints | `test_missing_tool_is_not_present` | The pipeline does not install tools. Installing needs network access to each tool's distribution host. |
| 22.8 | Twelve separate completion categories | IMPLEMENTED | `CATEGORIES` in `base.py`; derived by `run_pipeline` | Pipeline tests; acceptance is never auto-set | "Fully verified" also needs user-defined acceptance criteria. |
| 22.9 | Capability expansion via research | PARTIAL: API and SQLite added with demo projects | — | — | Official docs are cited in profiles but were NOT all fetched in this session. Each new platform still needs research, an adapter and a demo project. |

### Environment facts behind the BLOCKED and NOT STARTED rows

Checked in this sandbox: Python 3.11, Node 22, npm 10, git, gcc 12, make. Not installed: Java, javac, Gradle, Maven, CMake, Docker, adb. Reachable: github.com, registry.npmjs.org, pypi.org. Not reachable: repo1.maven.org, maven.fabricmc.net, maven.neoforged.net, services.gradle.org, api.adoptium.net, objects.githubusercontent.com (release assets), piston-meta.mojang.com, libraries.minecraft.net. Unprivileged network namespaces work, so network-off runs are available.
