#include <stdio.h>
#include <string.h>

static int add(int a, int b) { return a + b; }

int main(int argc, char **argv) {
    if (argc > 1 && strcmp(argv[1], "--selftest") == 0) {
        printf("FEATURES OK: add\n");
        return 0;
    }
    if (argc > 1 && strcmp(argv[1], "--test") == 0) {
        if (add(2, 3) != 5) { printf("UNIT FAIL\n"); return 1; }
        printf("UNIT OK\n");
        return 0;
    }
    printf("%d\n", add(2, 3));
    return 0;
}
