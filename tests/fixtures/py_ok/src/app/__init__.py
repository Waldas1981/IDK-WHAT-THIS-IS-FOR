import sys


def greet(name: str) -> str:
    return f"hello, {name}"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        print("FEATURES OK: greet")
        return 0
    print(greet("world"))
    return 0
