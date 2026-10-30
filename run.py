from app import create_app
from waitress import serve
import logging
import os
import warnings

app = create_app()

_debug = os.environ.get("FLASK_DEBUG") == "1"

if __name__ == "__main__":
    port = int(os.environ.get("FLASK_PORT", 5000))

    if _debug:
        app.run(host="0.0.0.0", port=port, debug=True)
    else:
        # Silence warnings in production — they were already printed at import time
        warnings.filterwarnings("ignore", category=UserWarning, module="config")
        logging.getLogger("waitress").setLevel(logging.INFO)
        serve(app, host="0.0.0.0", port=port, threads=4)
