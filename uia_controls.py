"""Windows UI Automation providers for Pip's Tk fields and command buttons."""
import ctypes as ct
from ctypes import wintypes as wt
import os

from comtypes import BSTR, COMMETHOD, COMObject, GUID, HRESULT, IUnknown, ReturnHRESULT
from comtypes.client import GetModule

uia = GetModule(os.path.join(os.environ["SystemRoot"], "System32", "UIAutomationCore.dll"))
raw = uia.IRawElementProviderSimple
dll = ct.WinDLL("UIAutomationCore")
dll.UiaReturnRawElementProvider.argtypes = (wt.HWND, wt.WPARAM, wt.LPARAM, ct.POINTER(raw))
dll.UiaReturnRawElementProvider.restype = ct.c_ssize_t
dll.UiaHostProviderFromHwnd.argtypes = (wt.HWND, ct.POINTER(ct.POINTER(raw)))
dll.UiaHostProviderFromHwnd.restype = HRESULT
dll.UiaRaiseAutomationEvent.argtypes = (ct.POINTER(raw), ct.c_int)
dll.UiaRaiseAutomationEvent.restype = HRESULT


class IInvokeProvider(IUnknown):
    _iid_ = GUID("{54FCB24B-E18E-47A2-B4D3-ECCBE77599A2}")
    _methods_ = [COMMETHOD([], HRESULT, "Invoke")]


class IValueProvider(IUnknown):
    _iid_ = GUID("{C7935180-6FB3-4201-B174-7DF73ADBF64A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "SetValue", (["in"], wt.LPCWSTR, "value")),
        COMMETHOD(["propget"], HRESULT, "Value", (["out", "retval"], ct.POINTER(BSTR), "value")),
        COMMETHOD(["propget"], HRESULT, "IsReadOnly", (["out", "retval"], ct.POINTER(wt.BOOL), "value")),
    ]


class Control(COMObject):
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.native = self.QueryInterface(raw)

    def current(self):
        if self.state.closed:
            raise ReturnHRESULT(-2147220991, "This control has closed.")  # UIA_E_ELEMENTNOTAVAILABLE
        return self.state

    def _get_ProviderOptions(self):
        # UIA dispatches calls to the Tk thread's single-threaded COM apartment.
        return uia.ProviderOptions_ServerSideProvider | uia.ProviderOptions_UseComThreading

    def _get_HostRawElementProvider(self, this, result):
        if self.state.closed:
            return -2147220991
        return dll.UiaHostProviderFromHwnd(self.state.hwnd, result)

    def GetPropertyValue(self, prop):
        state = self.current()
        if prop == uia.UIA_NamePropertyId:
            return state.name
        if prop == uia.UIA_ControlTypePropertyId:
            return self.control_type
        if prop == uia.UIA_HasKeyboardFocusPropertyId:
            return state.focused
        if prop == uia.UIA_IsKeyboardFocusablePropertyId:
            return state.focusable
        if prop == uia.UIA_IsEnabledPropertyId:
            return state.enabled
        if prop in (uia.UIA_IsControlElementPropertyId, uia.UIA_IsContentElementPropertyId):
            return True
        return None

    def GetPatternProvider(self, this, pattern, result):
        if self.state.closed:
            return -2147220991
        if pattern == self.pattern_id:
            return self.IUnknown_QueryInterface(this, ct.pointer(self.pattern_interface._iid_), result)
        return 0

    def expose(self, wparam, lparam):
        return dll.UiaReturnRawElementProvider(self.state.hwnd, wparam, lparam, self.native)

    def disconnect(self):
        dll.UiaReturnRawElementProvider(self.state.hwnd, 0, 0, None)
        self.native = None

    def focus_changed(self):
        dll.UiaRaiseAutomationEvent(self.native, uia.UIA_AutomationFocusChangedEventId)


class Button(Control):
    _com_interfaces_ = [raw, IInvokeProvider]
    pattern_interface = IInvokeProvider
    pattern_id = uia.UIA_InvokePatternId
    control_type = uia.UIA_ButtonControlTypeId

    def Invoke(self):
        state = self.current()
        if not state.enabled:
            raise ReturnHRESULT(-2147220992, "This button is disabled.")
        state.actions.put((state, None))


class Field(Control):
    _com_interfaces_ = [raw, IValueProvider]
    pattern_interface = IValueProvider
    pattern_id = uia.UIA_ValuePatternId
    control_type = uia.UIA_EditControlTypeId

    def _get_Value(self):
        return self.current().value

    def _get_IsReadOnly(self):
        return self.current().read_only

    def SetValue(self, value):
        state = self.current()
        if self._get_IsReadOnly():
            raise ReturnHRESULT(-2146233079, "This field is read-only.")  # UIA_E_INVALIDOPERATION
        state.value = value
        state.actions.put((state, value))
