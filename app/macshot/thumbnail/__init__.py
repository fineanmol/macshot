"""Floating thumbnail (PLAN §1.5).

Pure modules (no gi): ``state`` (deferred-save state machine), ``geometry`` (sizes, gestures,
stacking), ``files`` (collision-safe commit). GTK modules: ``window`` and ``manager``; import them
explicitly so this package stays importable without GTK.
"""
