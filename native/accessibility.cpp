// Win32 UI Automation for Tk child windows. No COM or window callback enters Python.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <commctrl.h>
#include <uiautomation.h>
#include <new>

namespace {
constexpr UINT_PTR subclass_id = 0x5049;
UINT focus_message = 0;
enum Flags : unsigned { enabled=1, readonly_field=2, focusable=4, focused=8, button=16 };

struct Lock {
    SRWLOCK& lock;
    explicit Lock(SRWLOCK& target) : lock(target) { AcquireSRWLockExclusive(&lock); }
    ~Lock() { ReleaseSRWLockExclusive(&lock); }
    Lock(const Lock&) = delete;
};

struct String {
    BSTR value = nullptr;
    String() = default;
    explicit String(const wchar_t* text) : value(SysAllocString(text)) {}
    ~String() { SysFreeString(value); }
    String(const String&) = delete;
    void swap(String& other) { BSTR v=value; value=other.value; other.value=v; }
    BSTR take() { BSTR v=value; value=nullptr; return v; }
};

struct Action {
    UINT_PTR id;
    String value; // Null denotes a button invocation. An empty BSTR is a valid edit.
    Action* next = nullptr;
    Action(UINT_PTR id, const wchar_t* text) : id(id), value(text) {}
};

class Queue {
    LONG refs = 1;
    SRWLOCK lock = SRWLOCK_INIT;
    Action* first = nullptr;
    Action* last = nullptr;
    bool closed = false;
public:
    void retain() { InterlockedIncrement(&refs); }
    void release() { if (!InterlockedDecrement(&refs)) delete this; }

    HRESULT push(UINT_PTR id, const wchar_t* text) {
        Lock guard(lock);
        if (closed) return UIA_E_ELEMENTNOTAVAILABLE;
        Action* action = new(std::nothrow) Action(id, text);
        if (!action) return E_OUTOFMEMORY;
        if (text && !action->value.value) { delete action; return E_OUTOFMEMORY; }
        if (last) last->next = action;
        else first = action;
        last = action;
        return S_OK;
    }

    bool pop(UINT_PTR* id, BSTR* value) {
        Lock guard(lock);
        if (!first) return false;
        Action* action = first;
        first = first->next;
        if (!first) last = nullptr;
        *id = action->id;
        *value = action->value.take();
        delete action;
        return true;
    }

    void close() {
        Lock guard(lock);
        closed = true;
        while (first) {
            Action* next = first->next;
            delete first;
            first = next;
        }
        last = nullptr;
    }
};

class Control final : public IRawElementProviderSimple, public IInvokeProvider, public IValueProvider {
    LONG refs = 1;
    SRWLOCK lock = SRWLOCK_INIT;
    Queue* queue;
    const UINT_PTR id;
    const bool is_button;
    HWND hwnd;
    String name, value;
    unsigned flags = 0;
    bool observed = false;

    static LRESULT CALLBACK wndproc(HWND window, UINT msg, WPARAM wp, LPARAM lp, UINT_PTR, DWORD_PTR data) {
        auto* self = reinterpret_cast<Control*>(data);
        if (msg == WM_GETOBJECT && static_cast<LONG>(lp) == UiaRootObjectId) {
            { Lock guard(self->lock); self->observed = true; }
            return UiaReturnRawElementProvider(window, wp, lp, self);
        }
        if (msg == WM_NCDESTROY) self->detach();
        if (msg == focus_message && self->has_focus()) {
            // Tk can move focus between child controls while Win32 focus stays on the same window.
            NotifyWinEvent(EVENT_OBJECT_FOCUS, window, OBJID_CLIENT, CHILDID_SELF);
            if (UiaClientsAreListening()) UiaRaiseAutomationEvent(self, UIA_AutomationFocusChangedEventId);
            return 0;
        }
        return DefSubclassProc(window, msg, wp, lp);
    }

public:
    Control(Queue* owner, UINT_PTR token, HWND window, unsigned state)
        : queue(owner), id(token), is_button((state & button) != 0), hwnd(window) { queue->retain(); }
    ~Control() { queue->release(); }

    bool attach() {
        if (!SetWindowSubclass(hwnd, wndproc, subclass_id, reinterpret_cast<DWORD_PTR>(this))) return false;
        AddRef(); // Owned by the native window until detach.
        return true;
    }

    void detach() {
        HWND window;
        {
            Lock guard(lock);
            window = hwnd;
            if (!window) return;
            hwnd = nullptr;
            String empty_name, empty_value;
            name.swap(empty_name); value.swap(empty_value);
        }
        RemoveWindowSubclass(window, wndproc, subclass_id);
        UiaReturnRawElementProvider(window, 0, 0, nullptr);
        Release();
    }

    bool has_focus() { Lock guard(lock); return hwnd && (flags & focused); }
    bool is_observed() { Lock guard(lock); return hwnd && observed; }

    bool update(const wchar_t* label, const wchar_t* text, unsigned state) {
        String new_name(label), new_value(text);
        if (!new_name.value || (text && !new_value.value)) return false;
        Lock guard(lock);
        if (!hwnd) return false;
        bool gained = !(flags & focused) && (state & focused);
        name.swap(new_name); value.swap(new_value); flags = state;
        // A UIA event can cause COM to pump messages. Raise it outside Tk's callback.
        if (gained) PostMessageW(hwnd, focus_message, 0, 0);
        return true;
    }

    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (iid == __uuidof(IUnknown) || iid == __uuidof(IRawElementProviderSimple)) {
            *out = static_cast<IRawElementProviderSimple*>(this);
        } else if (is_button && iid == __uuidof(IInvokeProvider)) {
            *out = static_cast<IInvokeProvider*>(this);
        } else if (!is_button && iid == __uuidof(IValueProvider)) {
            *out = static_cast<IValueProvider*>(this);
        } else return E_NOINTERFACE;
        AddRef();
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n = InterlockedDecrement(&refs);
        if (!n) delete this;
        return n;
    }
    HRESULT STDMETHODCALLTYPE get_ProviderOptions(ProviderOptions* out) override {
        if (!out) return E_POINTER;
        *out = ProviderOptions_ServerSideProvider;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE get_HostRawElementProvider(IRawElementProviderSimple** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        HWND window;
        { Lock guard(lock); window = hwnd; }
        return window ? UiaHostProviderFromHwnd(window, out) : UIA_E_ELEMENTNOTAVAILABLE;
    }
    HRESULT STDMETHODCALLTYPE GetPatternProvider(PATTERNID pattern, IUnknown** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        { Lock guard(lock); if (!hwnd) return UIA_E_ELEMENTNOTAVAILABLE; }
        if (is_button && pattern == UIA_InvokePatternId) *out = static_cast<IInvokeProvider*>(this);
        if (!is_button && pattern == UIA_ValuePatternId) *out = static_cast<IValueProvider*>(this);
        if (*out) AddRef();
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE GetPropertyValue(PROPERTYID prop, VARIANT* out) override {
        if (!out) return E_POINTER;
        VariantInit(out);
        Lock guard(lock);
        if (!hwnd) return UIA_E_ELEMENTNOTAVAILABLE;
        bool flag;
        switch (prop) {
            case UIA_NamePropertyId:
                out->vt=VT_BSTR; out->bstrVal=SysAllocString(name.value);
                return out->bstrVal ? S_OK : E_OUTOFMEMORY;
            case UIA_ControlTypePropertyId:
                out->vt=VT_I4; out->lVal=is_button ? UIA_ButtonControlTypeId : UIA_EditControlTypeId;
                return S_OK;
            case UIA_IsEnabledPropertyId: flag=flags & enabled; break;
            case UIA_HasKeyboardFocusPropertyId: flag=flags & focused; break;
            case UIA_IsKeyboardFocusablePropertyId: flag=flags & focusable; break;
            case UIA_IsControlElementPropertyId:
            case UIA_IsContentElementPropertyId: flag=true; break;
            default: return S_OK;
        }
        out->vt=VT_BOOL; out->boolVal=flag ? VARIANT_TRUE : VARIANT_FALSE;
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE Invoke() override {
        Lock guard(lock);
        if (!hwnd) return UIA_E_ELEMENTNOTAVAILABLE;
        if (!(flags & enabled)) return UIA_E_ELEMENTNOTENABLED;
        return queue->push(id, nullptr);
    }
    HRESULT STDMETHODCALLTYPE SetValue(LPCWSTR text) override {
        if (!text) return E_INVALIDARG;
        String new_value(text);
        if (!new_value.value) return E_OUTOFMEMORY;
        Lock guard(lock);
        if (!hwnd) return UIA_E_ELEMENTNOTAVAILABLE;
        if (flags & readonly_field) return UIA_E_INVALIDOPERATION;
        HRESULT hr = queue->push(id, text);
        if (SUCCEEDED(hr)) value.swap(new_value);
        return hr;
    }
    HRESULT STDMETHODCALLTYPE get_Value(BSTR* out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock guard(lock);
        if (!hwnd) return UIA_E_ELEMENTNOTAVAILABLE;
        *out = SysAllocString(value.value);
        return *out ? S_OK : E_OUTOFMEMORY;
    }
    HRESULT STDMETHODCALLTYPE get_IsReadOnly(BOOL* out) override {
        if (!out) return E_POINTER;
        Lock guard(lock);
        if (!hwnd) return UIA_E_ELEMENTNOTAVAILABLE;
        *out = (flags & readonly_field) != 0;
        return S_OK;
    }
};
}  // namespace

#define API extern "C" __declspec(dllexport)
API Queue* pip_queue() {
    if (!focus_message) focus_message = RegisterWindowMessageW(L"Pip.Accessibility.FocusChanged");
    return focus_message ? new(std::nothrow) Queue : nullptr;
}
API void pip_close(Queue* queue) { queue->close(); queue->release(); }
API BOOL pip_next(Queue* queue, UINT_PTR* id, BSTR* value) { return queue->pop(id, value); }
API Control* pip_attach(Queue* queue, HWND hwnd, UINT_PTR id, LPCWSTR name, LPCWSTR text, unsigned flags) {
    auto* control = new(std::nothrow) Control(queue, id, hwnd, flags);
    if (!control) return nullptr;
    if (!control->update(name,text,flags) || !control->attach()) { control->Release(); return nullptr; }
    return control;
}
API BOOL pip_update(Control* c, LPCWSTR name, LPCWSTR text, unsigned flags) { return c->update(name,text,flags); }
API BOOL pip_observed(Control* c) { return c->is_observed(); }
API void pip_detach(Control* c) { c->detach(); c->Release(); }
