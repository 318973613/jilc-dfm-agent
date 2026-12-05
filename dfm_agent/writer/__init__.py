"""Safe offline write-back for EasyEDA Pro project formats."""

from pathlib import Path

from .eprj2 import write_applied_actions as _write_other


def write_applied_actions(source, output, board_results, **options):
    """Dispatch write-back by project format while keeping one public API."""
    source_path = Path(source).expanduser()
    if source_path.is_dir() or source_path.suffix.lower() == ".eprj3":
        from .eprj3 import write_applied_actions as write_eprj3

        return write_eprj3(source, output, board_results, **options)
    if source_path.suffix.lower() == ".epro":
        from .epro import write_applied_actions as write_epro

        return write_epro(source, output, board_results, **options)
    return _write_other(source, output, board_results, **options)


__all__ = ["write_applied_actions"]
