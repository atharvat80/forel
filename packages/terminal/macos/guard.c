// Runs the voice helper only while this Mac is unlocked. The microphone must
// close with the screen even when the interface is busy, so this process owns
// the helper and stops it itself. It then adds one last message, in the
// helper's own format, to say why: a length followed by JSON.
//     forel-guard PROGRAM [ARGUMENT...]
#include <CoreGraphics/CoreGraphics.h>
#include <errno.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/event.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum { OPEN, LOCKED, UNKNOWN };

// The flag is set as soon as the screen saver starts. The password is needed
// from the time beside it on, which is what counts as locked. Until then the
// screen can be opened without one. A flag without a usable time says nothing
// about which of the two it is, and that is not taken for open.
static int classify(CFDictionaryRef session, long long now) {
    if (!session) return UNKNOWN;
    CFTypeRef flag = CFDictionaryGetValue(session, CFSTR("CGSSessionScreenIsLocked"));
    // An unlocked session does not have the flag at all.
    if (!flag) return OPEN;
    if (CFGetTypeID(flag) != CFBooleanGetTypeID()) return UNKNOWN;
    if (!CFBooleanGetValue(flag)) return OPEN;
    CFTypeRef since = CFDictionaryGetValue(session, CFSTR("CGSSessionScreenLockedTime"));
    long long at = 0;
    if (!since || CFGetTypeID(since) != CFNumberGetTypeID() ||
        !CFNumberGetValue(since, kCFNumberLongLongType, &at) || at < 1) return UNKNOWN;
    return at <= now ? LOCKED : OPEN;
}

#ifdef LOCK_FILE
// Only for tests, which cannot lock the screen. A file says what macOS would.
#include <stdio.h>
static CFDictionaryRef current_session(void) {
    char word[16] = "";
    FILE *f = fopen(getenv("LOCK_FILE"), "r");
    if (f) {
        if (!fgets(word, sizeof word, f)) word[0] = 0;
        fclose(f);
    }
    if (!strncmp(word, "unknown", 7)) return NULL;
    int locked = !strncmp(word, "locked", 6), grace = !strncmp(word, "grace", 5);
    long long at = (long long)time(NULL) + (grace ? 3600 : -1);
    CFNumberRef since = CFNumberCreate(NULL, kCFNumberLongLongType, &at);
    const void *keys[] = {CFSTR("CGSSessionScreenIsLocked"), CFSTR("CGSSessionScreenLockedTime")};
    const void *values[] = {kCFBooleanTrue, since};
    CFDictionaryRef session = CFDictionaryCreate(NULL, keys, values, locked || grace ? 2 : 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFRelease(since);
    return session;
}
#else
static CFDictionaryRef current_session(void) { return CGSessionCopyCurrentDictionary(); }
#endif

static int lock_state(void) {
    CFDictionaryRef session = current_session();
    int state = classify(session, (long long)time(NULL));
    if (session) CFRelease(session);
    return state;
}

static int stopped(int state) {
    const char *text = state == LOCKED ? "{\"type\":\"sessionLocked\"}" : "{\"type\":\"lockUnknown\"}";
    unsigned char message[64] = {0, 0, 0, (unsigned char)strlen(text)};
    memcpy(message + 4, text, message[3]);
    (void)!write(STDOUT_FILENO, message, 4 + message[3]);
    return 1;
}

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    int state = lock_state();
    if (state != OPEN) return stopped(state);
    int queue = kqueue();
    if (queue < 0) return stopped(UNKNOWN);
    pid_t child = fork();
    if (child < 0) return 1;
    if (child == 0) {
        execv(argv[1], argv + 1);
        _exit(127);
    }
    close(STDIN_FILENO);
    struct kevent event;
    EV_SET(&event, child, EVFILT_PROC, EV_ADD | EV_ONESHOT, NOTE_EXIT, 0, NULL);
    // Only shortens the wait for a helper that ends. Without it, the loop still
    // looks at the helper and at the lock every time.
    int watching = kevent(queue, &event, 1, NULL, 0, NULL) == 0;
    int status = 0;
    for (;;) {
        pid_t ended = waitpid(child, &status, WNOHANG);
        if (ended == child) break;
        if (ended < 0 && errno != EINTR) return 1;
        struct timespec pause = {0, 250 * 1000 * 1000};
        if (!watching) nanosleep(&pause, NULL);
        else if (kevent(queue, NULL, 0, &event, 1, &pause) < 0 && errno != EINTR) watching = 0;
        state = lock_state();
        if (state == OPEN) continue;
        kill(child, SIGKILL);
        while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
        return stopped(state);
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
