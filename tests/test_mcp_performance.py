"""Exercise the actual stdio bridge against a local HTTP fixture."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MCPPerformanceTests(unittest.TestCase):
    def test_slow_call_does_not_block_an_independent_tool(self):
        entered, release = threading.Event(), threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                if self.path.endswith('/stats'):
                    entered.set()
                    release.wait(5)
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, 'BB_HUGE_URL': f'http://127.0.0.1:{server.server_port}',
                   'DEV_KEY': 'fixture', 'BB_MCP_LOG': str(Path(tmp) / 'mcp.log')}
            process = subprocess.Popen([sys.executable, 'mcp_server.py'], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            output = queue.Queue()
            reader = threading.Thread(target=lambda: [output.put(json.loads(line)) for line in process.stdout], daemon=True)
            reader.start()
            try:
                for mid, tool in [(1, 'bb_get_stats'), (2, 'bb_get_config')]:
                    process.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': mid, 'method': 'tools/call',
                                                    'params': {'name': tool, 'arguments': {}}}) + '\n')
                    process.stdin.flush()
                    if mid == 1:
                        self.assertTrue(entered.wait(2))
                response = output.get(timeout=2)
                self.assertEqual(response['id'], 2)
                release.set()
                self.assertEqual(output.get(timeout=2)['id'], 1)
            finally:
                release.set()
                process.stdin.close()
                process.wait(timeout=5)
                process.stdout.close()
                process.stderr.close()
                reader.join(2)
                server.shutdown()
                server.server_close()
                server_thread.join(2)

    def test_http_error_keeps_status_and_json(self):
        from unittest.mock import patch
        import io
        import urllib.error
        import mcp_server
        error = urllib.error.HTTPError('http://fixture', 503, 'Busy', {}, io.BytesIO(b'{"error":"database_busy"}'))
        with patch('urllib.request.urlopen', side_effect=error):
            result = mcp_server.api_post('/observations', {'title': 'fixture'})
        self.assertEqual(result.get('status_code'), 503)
        self.assertEqual(result['error'], 'database_busy')
