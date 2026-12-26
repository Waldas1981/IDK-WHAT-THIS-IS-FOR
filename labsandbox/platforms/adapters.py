"""Concrete adapters. Each one only claims what its commands can actually prove."""

from __future__ import annotations

from pathlib import Path

from labsandbox.platforms.base import CommandSpec, PlatformAdapter, ProjectProfile, ToolRequirement


class PythonApplicationAdapter(PlatformAdapter):
    name = "python-application"
    marker_files = ("pyproject.toml",)

    def profile(self, project: Path) -> ProjectProfile:
        return ProjectProfile(
            platform="Python application", language="Python 3", framework="none (standard library)",
            build_system="zipapp (single-file .pyz)", install_method="none: no third-party dependencies",
            launch_method="python3 dist/app.pyz --selftest", test_method="unittest discover",
            docs=("https://docs.python.org/3/library/zipapp.html", "https://docs.python.org/3/library/unittest.html"),
            limitations=("Only the standard library is supported by this adapter.",),
        )

    def tools(self) -> tuple[ToolRequirement, ...]:
        return (ToolRequirement("python3", ("python3", "--version"), "run and build", "3.9",
                                "Install Python 3.9 or newer."),)

    def commands(self) -> tuple[CommandSpec, ...]:
        return (
            CommandSpec("build", ("compilation",), ("python3", "-m", "compileall", "-q", "src"), "byte-compile sources"),
            CommandSpec("build", ("artifact",),
                        ("python3", "-m", "zipapp", "src", "-o", "dist/app.pyz", "-m", "app:main"),
                        "package a runnable single-file application"),
            CommandSpec("launch", ("launched", "features_loaded"), ("python3", "dist/app.pyz", "--selftest"),
                        "start the packaged app and check its feature list", expect="FEATURES OK"),
            CommandSpec("test", ("unit_tests",), ("python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."),
                        "unit tests"),
        )

    def not_applicable(self) -> frozenset[str]:
        return frozenset({"dependencies_configured", "integration_tests", "end_to_end_tests",
                          "regression_tests", "compatibility"})


class NodeAdapter(PlatformAdapter):
    name = "node-javascript"
    marker_files = ("package.json",)

    def profile(self, project: Path) -> ProjectProfile:
        return ProjectProfile(
            platform="Node.js / JavaScript", language="JavaScript (CommonJS)", framework="none",
            build_system="npm; node --check for syntax; npm pack for the tarball",
            install_method="npm install (registry.npmjs.org)", launch_method="node index.js --selftest",
            test_method="node --test (built-in runner)",
            docs=("https://nodejs.org/api/test.html", "https://docs.npmjs.com/cli/v10/commands/npm-pack"),
            limitations=("Fixture-level adapter: TypeScript, bundlers and frameworks are not handled.",),
        )

    def tools(self) -> tuple[ToolRequirement, ...]:
        return (ToolRequirement("node", ("node", "--version"), "run and test", "18.0", "Install Node.js 18 or newer."),
                ToolRequirement("npm", ("npm", "--version"), "install dependencies", None, "Installed with Node.js."))

    def commands(self) -> tuple[CommandSpec, ...]:
        return (
            CommandSpec("install", ("dependencies_configured",), ("npm", "install", "--no-audit", "--no-fund"),
                        "install dependencies from the registry", network="on", timeout_s=300),
            CommandSpec("build", ("compilation",), ("node", "--check", "index.js"), "syntax-check the entry point"),
            CommandSpec("build", ("artifact",), ("npm", "pack", "--silent"), "build the npm tarball"),
            CommandSpec("launch", ("launched", "features_loaded"), ("node", "index.js", "--selftest"),
                        "run the entry point and check its feature list", expect="FEATURES OK"),
            CommandSpec("test", ("unit_tests",), ("node", "--test"), "unit tests with node:test"),
        )

    def not_applicable(self) -> frozenset[str]:
        return frozenset({"integration_tests", "end_to_end_tests", "regression_tests", "compatibility"})


class CAdapter(PlatformAdapter):
    name = "c-native"
    marker_files = ("Makefile",)

    def profile(self, project: Path) -> ProjectProfile:
        return ProjectProfile(
            platform="Native C program", language="C", framework="none", build_system="GNU make",
            install_method="none: system toolchain", launch_method="./build/app --selftest",
            test_method="make test",
            docs=("https://www.gnu.org/software/make/manual/make.html",),
            limitations=("Assumes a Makefile with build, test and default targets.",),
        )

    def tools(self) -> tuple[ToolRequirement, ...]:
        return (ToolRequirement("gcc", ("gcc", "--version"), "compile", "10", "Install GCC 10 or newer."),
                ToolRequirement("make", ("make", "--version"), "build driver", None, "Install GNU make."))

    def commands(self) -> tuple[CommandSpec, ...]:
        return (
            CommandSpec("build", ("compilation", "artifact"), ("make",), "build via the Makefile default target"),
            CommandSpec("launch", ("launched", "features_loaded"), ("./build/app", "--selftest"),
                        "run the binary and check its feature list", expect="FEATURES OK"),
            CommandSpec("test", ("unit_tests",), ("make", "test"), "run the Makefile test target"),
        )

    def not_applicable(self) -> frozenset[str]:
        return frozenset({"dependencies_configured", "integration_tests", "end_to_end_tests",
                          "regression_tests", "compatibility"})


class MinecraftJavaModAdapter(PlatformAdapter):
    """Minecraft Java Edition mods built with Gradle (Fabric, Forge or NeoForge).

    Honest scope: this adapter detects the project, lists what is required and runs the Gradle
    build when the tools exist. It does NOT run gameplay tests: that needs a headless or
    graphical client and a loader-specific test harness, which is not implemented.
    """

    name = "minecraft-java-mod"
    marker_files = ("build.gradle", "build.gradle.kts")

    def profile(self, project: Path) -> ProjectProfile:
        return ProjectProfile(
            platform="Minecraft Java Edition mod", language="Java", framework="Fabric, Forge or NeoForge (not detected yet)",
            build_system="Gradle (wrapper expected in project)", install_method="Gradle dependency resolution",
            launch_method="not implemented (needs a Minecraft client or dedicated server)",
            test_method="not implemented (needs loader-specific game tests)",
            docs=("https://docs.fabricmc.net/", "https://docs.neoforged.net/", "https://docs.minecraftforge.net/"),
            limitations=(
                "Required Java and Gradle versions depend on the Minecraft and loader versions. Check the loader docs.",
                "Gameplay tests are not implemented.",
                "Compatibility across Minecraft versions is not verified.",
            ),
        )

    def tools(self) -> tuple[ToolRequirement, ...]:
        return (
            ToolRequirement("java", ("java", "-version"), "run Gradle and the game", "21",
                            "Install a JDK matching the target Minecraft version (see loader docs)."),
            ToolRequirement("javac", ("javac", "-version"), "compile mod sources", "21",
                            "Install a JDK (not just a JRE) matching the target version."),
            ToolRequirement("gradle", ("gradle", "--version"), "build driver (or use ./gradlew)", None,
                            "Install Gradle, or ship a Gradle wrapper with the project."),
        )

    def commands(self) -> tuple[CommandSpec, ...]:
        return (
            CommandSpec("build", ("compilation", "artifact"), ("gradle", "build", "--no-daemon"),
                        "compile and package the mod JAR", network="on", timeout_s=1200, memory_mb=3072),
        )

    def not_applicable(self) -> frozenset[str]:
        return frozenset()


# Platforms named in the specification that have no adapter yet. They are reported as
# unsupported. They are never run with a generic test pretending to cover them.
PLANNED_PLATFORMS: tuple[str, ...] = (
    "Unity", "Unreal Engine", "Godot", "Roblox", "Android", "iOS", "Browser extensions",
    "Minecraft Bedrock add-ons", "Minecraft Spigot/Paper plugins", "Desktop (Electron, Qt, WinForms)",
    "C# / .NET", "Java (non-Minecraft)", "C++ (CMake)", "React / web apps", "REST APIs", "Databases",
)


class ApiServiceAdapter(PlatformAdapter):
    """Standard-library HTTP JSON service. Packaged as a zipapp and exercised over real HTTP."""

    name = "api-service"
    marker_files = ("api_service.toml",)

    def profile(self, project: Path) -> ProjectProfile:
        return ProjectProfile(
            platform="HTTP JSON API service", language="Python 3", framework="none (http.server)",
            build_system="zipapp (single-file .pyz)", install_method="none: standard library only",
            launch_method="python3 dist/api.pyz --port N (smoke test starts and stops it)",
            test_method="unittest (handlers) + tests/smoke_api.py over HTTP",
            docs=("https://docs.python.org/3/library/http.server.html",),
            limitations=("Only the standard library is used. No TLS, auth, or production server is configured.",),
        )

    def tools(self) -> tuple[ToolRequirement, ...]:
        return (ToolRequirement("python3", ("python3", "--version"), "run and package", "3.9",
                                "Install Python 3.9 or newer."),)

    def commands(self) -> tuple[CommandSpec, ...]:
        return (
            CommandSpec("build", ("compilation",), ("python3", "-m", "py_compile", "service/api_service.py"),
                        "byte-compile the service"),
            CommandSpec("build", ("artifact",), ("python3", "-m", "zipapp", "service", "-o", "dist/api.pyz",
                                                 "-m", "api_service:main"), "package the service"),
            CommandSpec("launch", ("launched", "features_loaded"),
                        ("python3", "tests/smoke_api.py", "--app", "dist/api.pyz"),
                        "start the packaged service and check /health and /items over HTTP",
                        expect="FEATURES OK", timeout_s=60),
            CommandSpec("test", ("integration_tests",),
                        ("python3", "tests/smoke_api.py", "--app", "dist/api.pyz", "--full"),
                        "create, list, validation and not-found over HTTP",
                        expect="INTEGRATION OK", timeout_s=60),
            CommandSpec("test", ("unit_tests",), ("python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."),
                        "handler validation unit tests"),
        )

    def not_applicable(self) -> frozenset[str]:
        return frozenset({"dependencies_configured", "end_to_end_tests", "regression_tests", "compatibility"})


class SqliteDatabaseAdapter(PlatformAdapter):
    """SQLite database project: migrations build the database file, then schema and unit checks run."""

    name = "sqlite-database"
    marker_files = ("migrations",)

    def profile(self, project: Path) -> ProjectProfile:
        return ProjectProfile(
            platform="SQLite database project", language="SQL + Python 3", framework="none (sqlite3 module)",
            build_system="scripts/migrate.py applies migrations/*.sql in order",
            install_method="none: standard library only",
            launch_method="not applicable: a database is opened by the application, so the schema check is used",
            test_method="unittest against migrated temporary databases",
            docs=("https://www.sqlite.org/lang.html", "https://docs.python.org/3/library/sqlite3.html"),
            limitations=("Migrations are applied in filename order and are not reversible.",
                         "Only a schema-table check is run against the built database."),
        )

    def tools(self) -> tuple[ToolRequirement, ...]:
        return (ToolRequirement("python3", ("python3", "--version"), "run migrations and tests", "3.9",
                                "Install Python 3.9 or newer."),)

    def commands(self) -> tuple[CommandSpec, ...]:
        return (
            CommandSpec("build", ("compilation",), ("python3", "-m", "py_compile", "scripts/migrate.py",
                                                    "scripts/check_schema.py"), "byte-compile the scripts"),
            CommandSpec("build", ("artifact",), ("python3", "scripts/migrate.py", "build/app.db"),
                        "create the database file from migrations"),
            CommandSpec("launch", ("features_loaded",), ("python3", "scripts/check_schema.py", "build/app.db"),
                        "verify the required tables exist in the built database", expect="SCHEMA OK"),
            CommandSpec("test", ("unit_tests",), ("python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."),
                        "constraint and query tests on migrated databases"),
        )

    def not_applicable(self) -> frozenset[str]:
        return frozenset({"dependencies_configured", "launched", "integration_tests",
                          "end_to_end_tests", "regression_tests", "compatibility"})
