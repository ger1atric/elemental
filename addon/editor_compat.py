"""Anki 26.08's experimental new editor (aqt.editor.NewEditor) keeps only the note's id, while
add-ons written for the old editor (AnkiHub, Image Occlusion Enhanced, …) read `editor.note` and
crash. This gives the new editor a `note` that reads the current note. Anki's own code checks
which editor it has before using `note`, so this changes nothing for Anki itself, and nothing at
all while the old editor is in use."""


def install() -> None:
    try:
        import aqt.editor as E
    except Exception:
        return
    NE = getattr(E, "NewEditor", None)
    if NE is None or hasattr(NE, "note"):
        return

    def _get(self):
        nid = getattr(self, "nid", None)
        if nid:
            try:
                return self.mw.col.get_note(nid)     # fresh each time, so edits are never stale
            except Exception:
                return None
        return self.__dict__.get("_compat_note")    # adding a new note: nothing saved yet

    def _set(self, value):
        self.__dict__["_compat_note"] = value

    try:
        NE.note = property(_get, _set)
    except Exception:
        pass
