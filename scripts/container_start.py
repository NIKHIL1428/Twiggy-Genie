"""Initialize the mounted data directory, then launch Uvicorn unprivileged."""
import os
import sys


def main() -> None:
    if os.geteuid() == 0:
        os.chown("/data", 10001, 10001)
        os.setgroups([])
        os.setgid(10001)
        os.setuid(10001)
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "backend.asgi:app",
                             "--host", "0.0.0.0", "--port", os.environ.get("PORT", "8000"),
                             "--workers", "1"])


if __name__ == "__main__":
    main()
