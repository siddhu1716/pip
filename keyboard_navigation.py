def tab_moves_focus(widget):
    def move(event):
        target = widget.tk_focusPrev() if event.state & 1 else widget.tk_focusNext()
        if target:
            target.focus_set()
        return "break"

    widget.bind("<Tab>", move)
    widget.bind("<Shift-Tab>", move)
    # A Tk Text control otherwise consumes Ctrl+Tab before the notebook sees it.
    for sequence in ("<Control-Tab>", "<Control-Shift-Tab>"):
        traversal = widget.winfo_toplevel().bind(sequence)
        if traversal:
            widget.bind(sequence, traversal)
