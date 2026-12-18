// Keep Concorde's own app bundle, Dock identity and menu bar while running Tk.
#import <Foundation/Foundation.h>
#include <Python.h>

int main(int argc, char **argv) {
    @autoreleasepool {
        NSBundle *bundle = [NSBundle mainBundle];
        NSString *python = [bundle objectForInfoDictionaryKey:@"ConcordePython"];
        NSString *nodeDir = [bundle objectForInfoDictionaryKey:@"ConcordeNodeDir"];
        NSString *path = [nodeDir stringByAppendingString:@":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"];
        NSString *entry = [bundle.resourcePath stringByAppendingPathComponent:@"start.py"];
        setenv("PATH", path.fileSystemRepresentation, 1);
        char *exe = (char *)python.fileSystemRepresentation;
        char *args[] = {exe, "-I", "-B", (char *)entry.fileSystemRepresentation, exe,
                        argc > 1 ? argv[1] : "", NULL};
        return Py_BytesMain(6, args);
    }
}
