// The parts of forel-guard that a locked screen would be needed for otherwise.
// Built by regress_voice.py. With arguments it runs as the guard itself, with
// a kernel that refuses to watch the helper.
#include <errno.h>
#include <stdio.h>
#include <sys/event.h>
#define kevent(...) (errno = ENOMEM, -1)
#define main guard_main
#include "../packages/terminal/macos/guard.c"
#undef main

static CFNumberRef number(long long n) { return CFNumberCreate(NULL, kCFNumberLongLongType, &n); }

static int failed;
static void check(const char *name, CFTypeRef flag, CFTypeRef since, int want) {
    CFMutableDictionaryRef session = CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFDictionarySetValue(session, CFSTR("kCGSSessionUserNameKey"), CFSTR("someone"));
    if (flag) CFDictionarySetValue(session, CFSTR("CGSSessionScreenIsLocked"), flag);
    if (since) CFDictionarySetValue(session, CFSTR("CGSSessionScreenLockedTime"), since);
    int got = classify(session, 1000);
    if (got != want) { printf("%s: %d, not %d\n", name, got, want); failed = 1; }
    CFRelease(session);
}

int main(int argc, char **argv) {
    if (argc > 1) return guard_main(argc, argv);
    double broken = 12.5;
    check("no flag", NULL, NULL, OPEN);
    check("no flag, old time", NULL, number(900), OPEN);
    check("flag off", kCFBooleanFalse, number(900), OPEN);
    check("flag of another type", number(1), number(900), UNKNOWN);
    check("no time", kCFBooleanTrue, NULL, UNKNOWN);
    check("time zero", kCFBooleanTrue, number(0), UNKNOWN);
    check("time below zero", kCFBooleanTrue, number(-5), UNKNOWN);
    check("time as text", kCFBooleanTrue, CFSTR("900"), UNKNOWN);
    check("time that is no whole number", kCFBooleanTrue, CFNumberCreate(NULL, kCFNumberDoubleType, &broken), UNKNOWN);
    check("password needed", kCFBooleanTrue, number(999), LOCKED);
    check("password needed now", kCFBooleanTrue, number(1000), LOCKED);
    check("password needed soon", kCFBooleanTrue, number(1001), OPEN);
    if (classify(NULL, 1000) != UNKNOWN) { puts("no session"); failed = 1; }
    return failed;
}
