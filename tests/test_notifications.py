import unittest

from app.utils import _discord_body


class DiscordFindingNotificationTests(unittest.TestCase):
    def test_finding_embed_adapts_tone_and_keeps_full_schema(self):
        payload = {
            "title": "Cross-tenant invoice access",
            "message": "I swapped the tenant-scoped invoice ID and recovered another account's PDF.",
            "program": "Acme",
            "platform": "HackerOne",
            "severity": "critical",
            "status": "confirmed",
            "category": "Web",
            "target": "api.example.test",
            "agent": "opencode",
            "finding_id": 42,
            "created_at": "2026-09-13T12:00:00+00:00",
        }

        critical = _discord_body("finding.created", payload)["embeds"][0]
        low = _discord_body("finding.created", {**payload, "severity": "low"})["embeds"][0]

        self.assertIn("CRITICAL VICTORY", critical["description"])
        self.assertIn("Small win", low["description"])
        self.assertIn(payload["message"], critical["description"])
        self.assertEqual(critical["title"], "bb-huge · Acme")
        self.assertEqual(critical["timestamp"], payload["created_at"])
        self.assertEqual(
            {field["name"] for field in critical["fields"]},
            {"Severity", "Status", "Category", "Target", "Agent", "Finding Id"},
        )


if __name__ == "__main__":
    unittest.main()
