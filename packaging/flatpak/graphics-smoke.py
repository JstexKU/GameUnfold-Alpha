"""Software OpenGL rendering and Vulkan loader probe in the real sandbox."""
import configparser
import ctypes as C
import shutil
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext

from gameunfold.hardware.diagnostics import graphics_library_roots, libraries_32
from gameunfold.hardware.readiness import controller_library

assert Path("/.flatpak-info").is_file()
info = configparser.ConfigParser()
info.read("/.flatpak-info")
extensions = info.get("Instance", "app-extensions", fallback="")
print("App extensions:", extensions, flush=True)
assert "org.freedesktop.Platform.GL32.default=" in extensions, extensions
assert set(libraries_32(graphics_library_roots())) == {
    "libvulkan.so.1", "libGL.so.1", "libGLX.so.0", "libEGL.so.1",
}
print("PASS: mounted GL32 and production ELF32 diagnostics", flush=True)
app = QGuiApplication([])
context = QOpenGLContext()
assert context.create()
surface = QOffscreenSurface()
surface.setFormat(context.format())
surface.create()
assert surface.isValid() and context.makeCurrent(surface)
gl = C.CDLL("libGL.so.1")
gl.glGetString.argtypes = [C.c_uint]
gl.glGetString.restype = C.c_char_p
renderer = gl.glGetString(0x1F01)
assert renderer, renderer
gl.glClearColor.argtypes = [C.c_float] * 4
gl.glClear.argtypes = [C.c_uint]
gl.glGetError.restype = C.c_uint
gl.glClearColor(0.25, 0.5, 0.75, 1.0)
gl.glClear(0x4000)
assert gl.glGetError() == 0
print("PASS: OpenGL context and clear:", renderer.decode(), flush=True)
context.doneCurrent()

# Vulkan: create an actual instance and enumerate physical devices.
# This is a loader/ICD execution check, not a Vulkan rendering benchmark.
class InstanceInfo(C.Structure):
    _fields_ = [
        ("sType", C.c_uint32), ("pNext", C.c_void_p), ("flags", C.c_uint32),
        ("pApplicationInfo", C.c_void_p), ("enabledLayerCount", C.c_uint32),
        ("ppEnabledLayerNames", C.c_void_p), ("enabledExtensionCount", C.c_uint32),
        ("ppEnabledExtensionNames", C.c_void_p),
    ]


vk = C.CDLL("libvulkan.so.1")
vk.vkCreateInstance.argtypes = [C.POINTER(InstanceInfo), C.c_void_p, C.POINTER(C.c_void_p)]
vk.vkCreateInstance.restype = C.c_int32
vk.vkEnumeratePhysicalDevices.argtypes = [C.c_void_p, C.POINTER(C.c_uint32), C.c_void_p]
vk.vkEnumeratePhysicalDevices.restype = C.c_int32
vk.vkDestroyInstance.argtypes = [C.c_void_p, C.c_void_p]
vk.vkDestroyInstance.restype = None
instance = C.c_void_p()
assert vk.vkCreateInstance(C.byref(InstanceInfo(sType=1)), None, C.byref(instance)) == 0
try:
    count = C.c_uint32()
    assert vk.vkEnumeratePhysicalDevices(instance, C.byref(count), None) == 0
    assert count.value > 0
    print("PASS: Vulkan instance and device enumeration:", count.value, flush=True)
finally:
    vk.vkDestroyInstance(instance, None)
assert controller_library() == "SDL2"
C.CDLL("libpulse.so.0")
print("PASS: SDL2 and PulseAudio client library; no physical device test", flush=True)
for name in ("mangohud", "gamemoderun"):
    print(f"Optional tool {name}: {shutil.which(name) or 'not installed'}", flush=True)
