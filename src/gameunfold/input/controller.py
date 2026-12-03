"""Optional SDL2 controller reader. No grabbing, virtual devices or OS input injection."""
import ctypes

# SDL_INIT_GAMECONTROLLER (also initializes the joystick subsystem).
CONTROLLER_SUBSYSTEM = 0x00002000
BUTTONS = ("a", "b", "x", "dpup", "dpdown", "dpleft", "dpright", "leftshoulder", "rightshoulder")


class ControllerUnavailable(RuntimeError):
    pass


class SDLController:
    def __init__(self):
        try:
            self.lib = ctypes.CDLL("libSDL2-2.0.so.0")
            self._bind()
        except (OSError, AttributeError) as error:
            raise ControllerUnavailable("SDL2 controller support unavailable") from error
        self.handle = None
        self.ticks = 0
        if self.lib.SDL_InitSubSystem(CONTROLLER_SUBSYSTEM) != 0:
            raise ControllerUnavailable("SDL2 controller initialization failed")
        self.initialized = True
        self.lib.SDL_GameControllerEventState(0)
        self.buttons = {
            name: self.lib.SDL_GameControllerGetButtonFromString(name.encode("ascii"))
            for name in BUTTONS
        }

    def _bind(self):
        for name, args, result in (
            ("SDL_InitSubSystem", [ctypes.c_uint32], ctypes.c_int),
            ("SDL_QuitSubSystem", [ctypes.c_uint32], None),
            ("SDL_GameControllerEventState", [ctypes.c_int], ctypes.c_int),
            ("SDL_GameControllerUpdate", [], None),
            ("SDL_NumJoysticks", [], ctypes.c_int),
            ("SDL_IsGameController", [ctypes.c_int], ctypes.c_int),
            ("SDL_GameControllerOpen", [ctypes.c_int], ctypes.c_void_p),
            ("SDL_GameControllerClose", [ctypes.c_void_p], None),
            ("SDL_GameControllerGetAttached", [ctypes.c_void_p], ctypes.c_int),
            ("SDL_GameControllerGetButtonFromString", [ctypes.c_char_p], ctypes.c_int),
            ("SDL_GameControllerGetButton", [ctypes.c_void_p, ctypes.c_int], ctypes.c_uint8),
        ):
            func = getattr(self.lib, name)
            func.argtypes = args
            func.restype = result

    def read(self):
        self.lib.SDL_GameControllerUpdate()
        if self.handle and not self.lib.SDL_GameControllerGetAttached(self.handle):
            self.lib.SDL_GameControllerClose(self.handle)
            self.handle = None
            self.ticks = 0
        if not self.handle:
            # At most one enumeration per second (40 ms UI timer).
            if self.ticks == 0:
                for index in range(min(32, max(0, self.lib.SDL_NumJoysticks()))):
                    if self.lib.SDL_IsGameController(index):
                        self.handle = self.lib.SDL_GameControllerOpen(index)
                        if self.handle:
                            break
            self.ticks = (self.ticks + 1) % 25
            if not self.handle:
                return None
            # Force a neutral input sample after connecting.
            return None
        return frozenset(
            name for name, button in self.buttons.items()
            if button >= 0 and self.lib.SDL_GameControllerGetButton(self.handle, button)
        )

    def close(self):
        if self.handle:
            self.lib.SDL_GameControllerClose(self.handle)
            self.handle = None
        if self.initialized:
            self.lib.SDL_QuitSubSystem(CONTROLLER_SUBSYSTEM)
            self.initialized = False


class ButtonGate:
    """One action per neutral-to-single-button transition; ignore held buttons and chords."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.armed = False

    def update(self, buttons):
        if buttons is None:
            self.reset()
            return None
        if not buttons:
            self.armed = True
            return None
        if not self.armed:
            return None
        self.armed = False
        if len(buttons) == 1:
            return next(iter(buttons))
        return None
