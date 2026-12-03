# KuroCat coding-session hooks

Reviewed upstream revision `8aaf8d45ccbfd3127971415a0691b4a7666cebec`. The hook module describes client-specific configurations and decodes hook-event names. It illustrates how a coding tool can explicitly publish activity. [Hook adapters](https://github.com/qianyiai/kurocat/blob/8aaf8d45ccbfd3127971415a0691b4a7666cebec/src-tauri/src/companion_hooks.rs) · [MIT licence](https://github.com/qianyiai/kurocat/blob/8aaf8d45ccbfd3127971415a0691b4a7666cebec/LICENSE)

In Sprint 2, the owner links a session and reviews its adapter. Pip will accept declared events or outputs for that session and store their source, objective, last action and next step. A finished assistant turn and a finished project need distinct evidence. Keep the existing distinction from [Pip's session reader](../../session_status.py). Terminal scraping and keystroke forwarding are outside the interface. No upstream hook has been installed.
