"""Python loads this file by itself when PYTHONPATH names this folder, so it is inside every server that
background_world.py starts, also in the Python that the Rust server starts. See inside_server.py."""
import os
import sys

if os.environ.get("THINKOS_TEST_HOOKS") and any("uvicorn" in word or "thinkos_bridge" in word for word in sys.orig_argv):
    import inside_server
    inside_server.install(os.environ["THINKOS_TEST_HOOKS"])
