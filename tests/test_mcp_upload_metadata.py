import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mcp_server


class UploadAttachmentMetadataTests(unittest.TestCase):
    def test_upload_attachment_forwards_execution_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "poc.py"
            path.write_text("print('ok')", encoding="utf-8")

            with patch.object(mcp_server, "api_post", return_value={"id": 1}) as post:
                result = mcp_server.dispatch(
                    "bb_upload_attachment",
                    {
                        "id": 31,
                        "file_path": str(path),
                        "metadata": {"kind": "executable_poc", "executed": True},
                        "description": "clean PoC execution",
                        "source_tool": "poc-validator",
                    },
                )

        self.assertEqual(result, {"id": 1})
        payload = post.call_args.args[1]
        self.assertEqual(payload["metadata"], {"kind": "executable_poc", "executed": True})
        self.assertEqual(payload["description"], "clean PoC execution")
        self.assertEqual(payload["source_tool"], "poc-validator")
        self.assertEqual(base64.b64decode(payload["content"]), b"print('ok')")


if __name__ == "__main__":
    unittest.main()
