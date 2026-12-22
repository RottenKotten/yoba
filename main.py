"""Application entry point; importing this module does not create windows."""


def main():
    import sys
    if sys.platform != 'win32':
        from borderless.strings import text
        raise SystemExit(text('main.windows_only'))
    from borderless.native import enable_dpi_awareness
    enable_dpi_awareness()
    from borderless.ui import run
    run()


if __name__ == '__main__':
    try:
        main()
    except Exception:
        # A windowed EXE has no console. Keep the full traceback beside it;
        # the bootloader's error dialog can truncate long Tcl/Tk errors.
        import sys
        if getattr(sys, 'frozen', False):
            from pathlib import Path
            import traceback
            try:
                Path(sys.executable).with_suffix('.log').write_text(traceback.format_exc(), encoding='utf-8')
            except OSError:
                pass  # Preserve the original exception if the directory is read-only.
        raise
