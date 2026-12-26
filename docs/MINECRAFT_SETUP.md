# Minecraft Java mods: setup and verification steps

**Status: NOT VERIFIED.** This sandbox has no Java compiler, so the steps below have not been run here.
They describe how to verify a mod on a machine that has the tools. Check every version against the
official loader documentation before you rely on it.

## 1. Choose the target

Decide the Minecraft Java Edition version and the loader: Fabric, NeoForge or Forge. Mods built for one
loader or Minecraft version do not work with another. Look up the required Java version for your
Minecraft version in the loader's documentation:

- Fabric: https://docs.fabricmc.net/
- NeoForge: https://docs.neoforged.net/
- Forge: https://docs.minecraftforge.net/

## 2. Install the tools

- A JDK (not just a JRE) matching the required version. Check with `javac -version`.
- Gradle, or use the Gradle wrapper that ships with the loader's official template.

## 3. Create or obtain the project

Use the loader's official project template, then add your mod code. The adapter in this repository
expects a Gradle build file (`build.gradle` or `build.gradle.kts`) in the project root.

## 4. Build and verify with this laboratory

```
python3 -m labsandbox platforms                 # shows the Minecraft adapter and its markers
python3 -m labsandbox pipeline path/to/mod      # environment check, then ./gradlew build equivalent
```

The pipeline reports `compilation` and `artifact` only when Gradle exits 0 and creates a new file.
Gameplay tests, client launch and crash detection are NOT implemented. Do not treat a successful
build as proof that the mod works in the game.
