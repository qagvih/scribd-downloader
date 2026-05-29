
"""
Module cấu hình logging với màu sắc sử dụng thư viện rich.
"""

import logging
from rich.logging import RichHandler
from rich.console import Console
from rich.theme import Theme

# ── Tùy chỉnh theme màu sắc ─────────────────────────────────────────
custom_theme = Theme({
    "info":     "cyan",
    "warning":  "yellow bold",
    "error":    "red bold",
    "success":  "green bold",
    "progress": "magenta",
})

console = Console(theme=custom_theme)

def get_logger(name: str) -> logging.Logger:
    """
    Tạo và trả về một logger instance có định dạng đẹp.

    Args:
        name: Tên module (thường dùng __name__)

    Returns:
        logging.Logger đã được cấu hình
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[
            RichHandler(
                console=Console(theme=custom_theme),
                rich_tracebacks=True,
                markup=True,
                show_path=False,
            )
        ],
        force=True,  # Override bất kỳ handler nào đã có
    )
    logger = logging.getLogger(name)
    return logger