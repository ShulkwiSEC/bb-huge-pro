"""Disposable browser fixture; prints its URL and serves until interrupted."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from werkzeug.serving import make_server
from tests.test_ui_fragments import UIFragmentTests

if __name__ == '__main__':
    case = UIFragmentTests()
    case.setUp()
    server = make_server('127.0.0.1', 0, case.app, threaded=True)
    print(f'http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        case.tearDown()
