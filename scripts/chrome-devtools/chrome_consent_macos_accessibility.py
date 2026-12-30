import ctypes
import time


FRAMEWORKS = "/System/Library/Frameworks"
UTF8 = 0x08000100
TEXT_BYTES = 4096
REPLY_SECONDS = 5
REFERENCE = ctypes.c_void_p

services = ctypes.CDLL(
    f"{FRAMEWORKS}/ApplicationServices.framework/ApplicationServices"
)
foundation = ctypes.CDLL(f"{FRAMEWORKS}/CoreFoundation.framework/CoreFoundation")
ctypes.CDLL(f"{FRAMEWORKS}/AppKit.framework/AppKit")
runtime = ctypes.CDLL("/usr/lib/libobjc.dylib")


def declare(function, result, *arguments):
    function.restype = result
    function.argtypes = arguments


declare(services.AXIsProcessTrusted, ctypes.c_bool)
declare(services.AXUIElementCreateApplication, REFERENCE, ctypes.c_int)
declare(
    services.AXUIElementSetMessagingTimeout, ctypes.c_int, REFERENCE, ctypes.c_float
)
declare(
    services.AXUIElementCopyAttributeValue,
    ctypes.c_int,
    REFERENCE,
    REFERENCE,
    ctypes.POINTER(REFERENCE),
)
declare(
    services.AXUIElementSetAttributeValue,
    ctypes.c_int,
    REFERENCE,
    REFERENCE,
    REFERENCE,
)
declare(services.AXUIElementPerformAction, ctypes.c_int, REFERENCE, REFERENCE)
declare(
    foundation.CFStringCreateWithCString,
    REFERENCE,
    REFERENCE,
    ctypes.c_char_p,
    ctypes.c_uint32,
)
declare(
    foundation.CFStringGetCString,
    ctypes.c_bool,
    REFERENCE,
    ctypes.c_char_p,
    ctypes.c_long,
    ctypes.c_uint32,
)
declare(foundation.CFArrayGetCount, ctypes.c_long, REFERENCE)
declare(foundation.CFArrayGetValueAtIndex, REFERENCE, REFERENCE, ctypes.c_long)
declare(
    foundation.CFRunLoopRunInMode,
    ctypes.c_int32,
    REFERENCE,
    ctypes.c_double,
    ctypes.c_bool,
)
declare(runtime.objc_getClass, REFERENCE, ctypes.c_char_p)
declare(runtime.sel_registerName, REFERENCE, ctypes.c_char_p)
declare(foundation.CFGetTypeID, ctypes.c_ulong, REFERENCE)
declare(foundation.CFStringGetTypeID, ctypes.c_ulong)
declare(foundation.CFArrayGetTypeID, ctypes.c_ulong)

TRUE = REFERENCE.in_dll(foundation, "kCFBooleanTrue")
DEFAULT_MODE = REFERENCE.in_dll(foundation, "kCFRunLoopDefaultMode")
names = {}


def name_reference(name):
    if name not in names:
        names[name] = foundation.CFStringCreateWithCString(None, name.encode(), UTF8)
    return names[name]


def attribute(element, name):
    value = REFERENCE()
    failure = services.AXUIElementCopyAttributeValue(
        element, name_reference(name), ctypes.byref(value)
    )
    return None if failure else value.value


def text(element, name):
    value = attribute(element, name)
    if not value or foundation.CFGetTypeID(value) != foundation.CFStringGetTypeID():
        return ""
    buffer = ctypes.create_string_buffer(TEXT_BYTES)
    foundation.CFStringGetCString(value, buffer, TEXT_BYTES, UTF8)
    return buffer.value.decode(errors="replace")


def elements(element, name):
    value = attribute(element, name)
    if not value or foundation.CFGetTypeID(value) != foundation.CFArrayGetTypeID():
        return []
    return [
        foundation.CFArrayGetValueAtIndex(value, index)
        for index in range(foundation.CFArrayGetCount(value))
    ]


def role(element):
    return text(element, "AXRole")


def label(element):
    return text(element, "AXTitle") or text(element, "AXDescription")


def descendants(element):
    for child in elements(element, "AXChildren"):
        yield child
        if role(child) != "AXWebArea":
            yield from descendants(child)


def press(element):
    services.AXUIElementPerformAction(element, name_reference("AXPress"))


def application(process_identifier):
    if not services.AXIsProcessTrusted():
        raise RuntimeError(
            "This terminal may not control the computer; allow it under Accessibility"
        )
    element = services.AXUIElementCreateApplication(process_identifier)
    services.AXUIElementSetMessagingTimeout(element, REPLY_SECONDS)
    return element


def message(receiver, selector, result=REFERENCE):
    send = ctypes.CFUNCTYPE(result, REFERENCE, REFERENCE)(("objc_msgSend", runtime))
    return send(receiver, runtime.sel_registerName(selector))


def front_process():
    workspace = message(runtime.objc_getClass(b"NSWorkspace"), b"sharedWorkspace")
    front = message(workspace, b"frontmostApplication")
    return message(front, b"processIdentifier", ctypes.c_int) if front else None


def let_events_arrive(seconds):
    started = time.monotonic()
    foundation.CFRunLoopRunInMode(DEFAULT_MODE, seconds, False)
    time.sleep(max(0, seconds - (time.monotonic() - started)))


def bring_forward(process_identifier):
    services.AXUIElementSetAttributeValue(
        services.AXUIElementCreateApplication(process_identifier),
        name_reference("AXFrontmost"),
        TRUE,
    )
