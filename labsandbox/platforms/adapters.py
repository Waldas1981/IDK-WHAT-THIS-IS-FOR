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
