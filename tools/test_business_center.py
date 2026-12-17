"""Run isolated Django checks/tests without .env, production DB or network."""
import sys

# Use an existing interpreter without writing into its source/venv worktree.
sys.dont_write_bytecode = True

import os
from pathlib import Path
import socket
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.business_center_test_settings"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

if __name__ == "__main__":
    from django.core.management import execute_from_command_line

    def blocked(*args, **kwargs):
        raise RuntimeError("Network disabled in isolated business center checks")

    args = sys.argv[1:] or ["test", "core.test_business_center", "--noinput"]
    with patch.object(socket.socket, "connect", blocked), patch.object(socket, "create_connection", blocked):
        execute_from_command_line([sys.argv[0], *args])
