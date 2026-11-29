from app import create_app
from waitress import serve
import logging
import os
import shutil
import subprocess
import warnings
from pathlib import Path

app = create_app()

_debug = os.environ.get("FLASK_DEBUG") == "1"

def ensure_knowledge_stack():
    """Bring the FalkorDB knowledge stack up in the background (only where it was installed). Never blocks or fails the app.

    Set BB_KNOWLEDGE_AUTOSTART=0 to disable. Prefers the systemd service; falls back to the launcher script."""
    state = Path(os.environ.get("BB_BROWSER_STATE_DIR", str(Path.home() / ".local/share/bb-huge-knowledge-browser")))
    if os.environ.get("BB_KNOWLEDGE_AUTOSTART", "1") != "1" or not (state / "access/users.acl").is_file():
        return
    try:
        if shutil.which("systemctl") and subprocess.run(["systemctl", "--user", "cat", "knowledge-stack.service"],
                                                         capture_output=True).returncode == 0:
            subprocess.run(["systemctl", "--user", "start", "--no-block", "knowledge-stack.service"], capture_output=True)
        elif shutil.which("docker"):
            subprocess.Popen([str(Path(__file__).parent / "scripts/knowledge-browser"), "start"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


if __name__ == "__main__":
    ensure_knowledge_stack()
    port = int(os.environ.get("FLASK_PORT", 5000))

    if _debug:
        app.run(host="0.0.0.0", port=port, debug=True)
    else:
        # Silence warnings in production — they were already printed at import time
        warnings.filterwarnings("ignore", category=UserWarning, module="config")
        logging.getLogger("waitress").setLevel(logging.INFO)
        serve(app, host="0.0.0.0", port=port, threads=4)
