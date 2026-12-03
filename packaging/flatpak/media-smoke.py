"""Real optional media component checks, with explicit unavailable states."""
import configparser
import ctypes as C
import os
import shutil
import subprocess
import sys
from pathlib import Path

assert Path("/.flatpak-info").is_file()
info = configparser.ConfigParser()
info.read("/.flatpak-info")
print("Runtime extensions:", info.get("Instance", "runtime-extensions", fallback=""), flush=True)
hud = shutil.which("mangohud")
assert hud and hud.startswith("/usr/lib/extensions/vulkan/MangoHud/"), hud
version = subprocess.check_output([hud, "--version"], text=True, timeout=10)
print("MangoHud:", version.strip(), flush=True)


class Layer(C.Structure):
    _fields_ = [
        ("name", C.c_char * 256), ("specVersion", C.c_uint32),
        ("implementationVersion", C.c_uint32), ("description", C.c_char * 256),
    ]


class InstanceInfo(C.Structure):
    _fields_ = [
        ("sType", C.c_uint32), ("pNext", C.c_void_p), ("flags", C.c_uint32),
        ("pApplicationInfo", C.c_void_p), ("enabledLayerCount", C.c_uint32),
        ("ppEnabledLayerNames", C.POINTER(C.c_char_p)),
        ("enabledExtensionCount", C.c_uint32), ("ppEnabledExtensionNames", C.c_void_p),
    ]


vk = C.CDLL("libvulkan.so.1")
vk.vkEnumerateInstanceLayerProperties.argtypes = [C.POINTER(C.c_uint32), C.POINTER(Layer)]
vk.vkEnumerateInstanceLayerProperties.restype = C.c_int32
count = C.c_uint32()
assert vk.vkEnumerateInstanceLayerProperties(C.byref(count), None) == 0
layers = (Layer * count.value)()
assert vk.vkEnumerateInstanceLayerProperties(C.byref(count), layers) == 0
names = [item.name for item in layers[:count.value]]
assert b"VK_LAYER_MANGOHUD_overlay_x86_64" in names, names
# Match the production launcher: enable via MANGOHUD=1 and loader discovery,
# rather than bypassing discovery with VK_LAYER_PATH or an explicit layer.
assert os.environ.get("MANGOHUD") == "1"
vk.vkCreateInstance.argtypes = [C.POINTER(InstanceInfo), C.c_void_p, C.POINTER(C.c_void_p)]
vk.vkCreateInstance.restype = C.c_int32
vk.vkDestroyInstance.argtypes = [C.c_void_p, C.c_void_p]
vk.vkDestroyInstance.restype = None
instance = C.c_void_p()
assert vk.vkCreateInstance(C.byref(InstanceInfo(sType=1)), None, C.byref(instance)) == 0
try:
    assert "libMangoHud.so" in Path("/proc/self/maps").read_text()
    print("PASS: implicit MangoHud Vulkan layer actually loaded", flush=True)
finally:
    vk.vkDestroyInstance(instance, None)

# Optional service checks are bounded subprocesses: CI may have neither
# a desktop portal GameMode backend nor a running sound server.
gamemode_query = """
import ctypes as C
lib = C.CDLL('libgamemode.so.0')
lib.real_gamemode_query_status.restype = C.c_int
lib.real_gamemode_error_string.restype = C.c_char_p
status = lib.real_gamemode_query_status()
print('GameMode status:', status, lib.real_gamemode_error_string())
raise SystemExit(0 if status in (0, 1, 2) else 2)
"""
audio_query = """
import ctypes as C
class SampleSpec(C.Structure):
    _fields_ = [('format', C.c_int), ('rate', C.c_uint32), ('channels', C.c_uint8)]
lib = C.CDLL('libpulse-simple.so.0')
lib.pa_simple_new.argtypes = [C.c_char_p, C.c_char_p, C.c_int, C.c_char_p, C.c_char_p,
                             C.POINTER(SampleSpec), C.c_void_p, C.c_void_p, C.POINTER(C.c_int)]
lib.pa_simple_new.restype = C.c_void_p
lib.pa_simple_write.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_int)]
lib.pa_simple_drain.argtypes = [C.c_void_p, C.POINTER(C.c_int)]
lib.pa_simple_free.argtypes = [C.c_void_p]
lib.pa_simple_free.restype = None
error = C.c_int()
spec = SampleSpec(3, 48000, 1)
stream = lib.pa_simple_new(None, b'GameUnfold CI', 1, None, b'Silent probe',
                           C.byref(spec), None, None, C.byref(error))
if not stream:
    print('PulseAudio connection error:', error.value)
    raise SystemExit(2)
try:
    silence = C.create_string_buffer(4800 * 2)
    assert lib.pa_simple_write(stream, silence, len(silence), C.byref(error)) == 0
    assert lib.pa_simple_drain(stream, C.byref(error)) == 0
finally:
    lib.pa_simple_free(stream)
print('Silent audio stream written and drained')
"""


def optional(label, code):
    try:
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, timeout=15, check=False,
        )
    except subprocess.TimeoutExpired:
        print(f"UNVERIFIED: {label} timed out", flush=True)
        return
    print(result.stdout, result.stderr, sep="", flush=True)
    if result.returncode == 0:
        print(f"PASS: {label}", flush=True)
    else:
        print(f"UNVERIFIED: {label} exit={result.returncode}", flush=True)


optional("GameMode service query", gamemode_query)
optional("PulseAudio silent playback stream", audio_query)
