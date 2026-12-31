import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kitchen import Handler  # noqa: E402


class handler(Handler):  # Vercel looks for a class with this name
    pass
