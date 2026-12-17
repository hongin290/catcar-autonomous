#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char *argv[]) {
    char exe_path[PATH_MAX];
    uint32_t size = sizeof(exe_path);
    if (_NSGetExecutablePath(exe_path, &size) != 0) {
        return 1;
    }

    char real_exe[PATH_MAX];
    if (!realpath(exe_path, real_exe)) {
        return 1;
    }

    // real_exe: .../mac_esp_app/CatCar ESP32.app/Contents/MacOS/CatCarESP32
    char *dir_macos = dirname(real_exe);       // .../Contents/MacOS
    char *dir_contents = dirname(dir_macos);   // .../Contents
    char *dir_app = dirname(dir_contents);     // .../CatCar ESP32.app
    char *dir_root = dirname(dir_app);         // .../mac_esp_app

    char py_path[PATH_MAX];
    char script_path[PATH_MAX];
    snprintf(py_path, sizeof(py_path), "%s/../pc_controller/.venv/bin/python", dir_root);
    snprintf(script_path, sizeof(script_path), "%s/esp_cam_mac.py", dir_root);

    char *new_argv[4];
    new_argv[0] = py_path;
    new_argv[1] = script_path;
    new_argv[2] = NULL;

    execv(py_path, new_argv);
    perror("execv failed");
    return 1;
}
