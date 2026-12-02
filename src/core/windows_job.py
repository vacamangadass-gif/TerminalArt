"""Launch a Windows process whose lifetime is tied to its playback owner."""

import ctypes
from ctypes import wintypes
import os
import subprocess

import _winapi
import msvcrt


_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
_PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x0002000D
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000


class _JobBasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JobExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JobBasicLimits),
        ("IoInfo", ctypes.c_ulonglong * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", wintypes.LPBYTE),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _StartupInfoEx(ctypes.Structure):
    _fields_ = [
        ("StartupInfo", _StartupInfo),
        ("lpAttributeList", ctypes.c_void_p),
    ]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.SetInformationJobObject.argtypes = (
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
)
_kernel32.SetInformationJobObject.restype = wintypes.BOOL
_kernel32.InitializeProcThreadAttributeList.argtypes = (
    ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t),
)
_kernel32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
_kernel32.UpdateProcThreadAttribute.argtypes = (
    ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
    ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
)
_kernel32.UpdateProcThreadAttribute.restype = wintypes.BOOL
_kernel32.DeleteProcThreadAttributeList.argtypes = (ctypes.c_void_p,)
_kernel32.DeleteProcThreadAttributeList.restype = None
_kernel32.CreateProcessW.argtypes = (
    wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
    wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(_StartupInfoEx),
    ctypes.POINTER(_ProcessInformation),
)
_kernel32.CreateProcessW.restype = wintypes.BOOL


def _check(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _create_process(command, job, process):
    size = ctypes.c_size_t()
    # The first call reports the required buffer size.
    _kernel32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    _check(size.value)
    attributes = ctypes.create_string_buffer(size.value)

    with open(os.devnull, "r+b", buffering=0) as stream:
        null_handle = msvcrt.get_osfhandle(stream.fileno())
        os.set_handle_inheritable(null_handle, True)
        handles = (wintypes.HANDLE * 1)(null_handle)
        jobs = (wintypes.HANDLE * 1)(job)

        _check(_kernel32.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)))
        try:
            _check(_kernel32.UpdateProcThreadAttribute(
                attributes, 0, _PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                handles, ctypes.sizeof(handles), None, None,
            ))
            # Windows assigns the job during process creation, before it can play audio.
            _check(_kernel32.UpdateProcThreadAttribute(
                attributes, 0, _PROC_THREAD_ATTRIBUTE_JOB_LIST,
                jobs, ctypes.sizeof(jobs), None, None,
            ))
            startup = _StartupInfoEx()
            startup.StartupInfo.cb = ctypes.sizeof(startup)
            startup.StartupInfo.dwFlags = _winapi.STARTF_USESTDHANDLES
            startup.StartupInfo.hStdInput = null_handle
            startup.StartupInfo.hStdOutput = null_handle
            startup.StartupInfo.hStdError = null_handle
            startup.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
            command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
            _check(_kernel32.CreateProcessW(
                command[0], command_line, None, None, True,
                _winapi.CREATE_NO_WINDOW | _EXTENDED_STARTUPINFO_PRESENT,
                None, None, ctypes.byref(startup), ctypes.byref(process),
            ))
        finally:
            _kernel32.DeleteProcThreadAttributeList(attributes)


class JobProcess:
    """A process created inside a kill-on-close job on Windows 10 or later."""

    def __init__(self, command):
        process = _ProcessInformation()
        # An unnamed, non-inheritable job leaves its only handle with the owner.
        job = _check(_kernel32.CreateJobObjectW(None, None))
        try:
            limits = _JobExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            _check(_kernel32.SetInformationJobObject(
                job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits),
                ctypes.sizeof(limits),
            ))
            _create_process(command, job, process)
        except BaseException:
            _winapi.CloseHandle(job)
            if process.hProcess:
                _winapi.CloseHandle(process.hProcess)
            raise
        finally:
            if process.hThread:
                _winapi.CloseHandle(process.hThread)
        self._job = job
        self._process = process.hProcess
        self.pid = process.dwProcessId

    def stop(self):
        if self._job is None:
            return
        job, self._job = self._job, None
        try:
            _winapi.CloseHandle(job)
            _winapi.WaitForSingleObject(self._process, _winapi.INFINITE)
        finally:
            _winapi.CloseHandle(self._process)
