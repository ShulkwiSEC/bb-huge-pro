"""Smoke and regression tests for the reviewed document graph."""

import fcntl
import hashlib
import io
from importlib.util import find_spec
import json
import os
import re
import sqlite3
import subprocess
import sys
from threading import Thread
import runpy
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, text
from werkzeug.serving import make_server

import mcp_server
from app import create_app, db
from app.services import graphrag_builder as builder, graphrag_falkor
from app.migrations import _migration_graphrag_provider_credentials, _migration_graphrag_scheduled_retention


class GraphRAGBuilderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app(SimpleNamespace(**{
            "TESTING": True,
            "SECRET_KEY": "temporary-key-for-isolated-graphrag-tests",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{temp.name}/test.db",
            "UPLOAD_FOLDER": temp.name,
            "PROGRAMS_ROOT": temp.name,
            "WORKSPACE_SYNC_ASYNC": False,
            "DEV_KEY": "isolated",
        }))
        self.client = self.app.test_client()
        self.url = "/settings/knowledge/graphrag-builder"
        self.settings_url = "/settings/knowledge/graphrag-settings"

    def sign_in(self):
        self.client.post("/login", data={"dev_key": "isolated"})
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"no-store", response.headers["Cache-Control"].encode())
        with self.client.session_transaction() as session:
            return session["graphrag_csrf"]

    def test_watch_policy_uses_database_overrides_and_preserves_retention(self):
        from app.services.knowledge_corpus import watch_policy

        csrf = self.sign_in()
        database = Path(self.app.config["SQLALCHEMY_DATABASE_URI"].removeprefix("sqlite:///"))
        settings = {"csrf": csrf, "section": "storage"}
        self.assertEqual(watch_policy(database), (None, None))
        response = self.client.post(self.settings_url, data={
            **settings, "retention_days": "30", "scheduled_purge": "1",
        })
        self.assertEqual(response.status_code, 303)
        response = self.client.post(self.settings_url, data={
            **settings, "watch_poll_seconds": "10", "watch_quiet_seconds": "60",
        })
        self.assertEqual(response.status_code, 303)
        self.assertEqual(watch_policy(database), (10, 60))
        with self.app.app_context():
            self.assertTrue(builder.settings().scheduled_purge)
        self.client.post(self.settings_url, data={**settings, "watch_poll_seconds": "1"})
        self.assertEqual(watch_policy(database), (10, 60))
        self.client.post(self.settings_url, data={
            **settings, "watch_poll_seconds": "", "watch_quiet_seconds": "",
        })
        self.assertEqual(watch_policy(database), (None, None))

    def test_neutral_document_search_carries_identity_across_cli_and_portal(self):
        from app.services.graphrag_canonical import approved_documents

        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(
                name="Archive Policy", kind="text", content="Keep the archive index.",
                state="approved", graph={
                    "nodes": [{"id": "archive", "type": "Policy", "label": "Archive retention"}],
                    "edges": [],
                },
            ))
            db.session.commit()
            database = Path(db.engine.url.database)
        csrf = self.sign_in()
        chat = self.client.post("/settings/knowledge/graphrag-chat", json={"question": "archive"},
                                headers={"X-CSRF-Token": csrf})
        page = self.client.get(self.url)
        server = make_server("127.0.0.1", 0, self.app)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        root = Path(__file__).resolve().parents[1]
        try:
            response = subprocess.check_output(
                [sys.executable, root / ".opencode/skills/bb-huge/scripts/bb.py",
                 "knowledge", "search", "archive", "--json"],
                env={**os.environ, "BB_HUGE_URL": f"http://127.0.0.1:{server.server_port}",
                     "DEV_KEY": "isolated", "NO_PROXY": "127.0.0.1"},
                text=True, timeout=10,
            )
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()
        evidence, = json.loads(response)["data"]["evidence"]
        canonical, = approved_documents(database, root)
        self.assertEqual(evidence["document_id"], canonical["id"])
        self.assertEqual(evidence["name"], "Archive Policy")
        self.assertEqual(evidence["revision"], 1)
        hit, = chat.json["evidence"]
        self.assertEqual(hit["document_id"], evidence["document_id"])
        self.assertIn("?source=1", hit["url"])
        self.assertIn(b"gr-1", page.data)
        self.assertIn(b"Archive Policy", page.data)

    def test_neutral_citation_parity_and_live_revocation(self):
        from app.services.reference_cards import skill_card

        root = Path(__file__).resolve().parents[1]
        state = Path(self.app.config["UPLOAD_FOLDER"])
        card = skill_card(root, "obsidian-markdown")
        manifest = json.dumps([{"id": "gr-1", "attribution": card["attribution"]}]).encode()
        (state / "approved-manifest.json").write_bytes(manifest)
        (state / "approved-snapshot.json").write_text(json.dumps({
            "manifest": hashlib.sha256(manifest).hexdigest(),
            "documents": {"gr-1": {**card, "revision": hashlib.sha256(card["text"].encode()).hexdigest()}},
        }))
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(
                name="skill:obsidian-markdown", kind="text", content="Reviewed",
                state="approved", graph={"nodes": [], "edges": []},
            ))
            db.session.commit()
        question = "How do I format an Obsidian callout?"
        api = "/api/v1/knowledge/builder/neutral-reference"
        portal = "/settings/knowledge/graphrag-neutral-reference"
        key = {"X-Dev-Key": "isolated"}
        query = {"query": question}
        with patch.dict(os.environ, {"BB_BROWSER_STATE_DIR": str(state)}):
            self.assertEqual(self.client.get(api, query_string=query).status_code, 401)
            self.sign_in()
            expected = self.client.get(portal, query_string=query).json
            self.assertEqual(self.client.get(api, query_string=query, headers=key).json, expected)
            self.assertEqual((expected["document_id"], expected["locator"], expected["source_revision"]), ("gr-1", "L59", 1))

            server = make_server("127.0.0.1", 0, self.app)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                env = {**os.environ, "BB_HUGE_URL": f"http://127.0.0.1:{server.server_port}", "DEV_KEY": "isolated"}
                env.pop("BB_KNOWLEDGE_TOKEN", None)
                cli = subprocess.check_output(
                    [sys.executable, root / ".opencode/skills/bb-huge/scripts/bb.py", "knowledge",
                     "locate-neutral", question, "--json"], env=env, text=True, timeout=10,
                )
                self.assertEqual(json.loads(cli)["data"], expected)
                rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                    "name": "bb_knowledge", "arguments": {"action": "locate-neutral", **query},
                }}
                def mcp():
                    response = subprocess.check_output([sys.executable, root / "mcp_server.py"], env=env,
                                                       input=json.dumps(rpc) + "\n", text=True, timeout=10)
                    return json.loads(response)["result"]

                self.assertEqual(json.loads(mcp()["content"][0]["text"]), expected)
                with self.app.app_context():
                    db.session.get(builder.GraphRAGSource, 1).state = "rejected"
                    db.session.commit()
                self.assertEqual(self.client.get(portal, query_string=query).status_code, 404)
                result = mcp()
                self.assertTrue(result["isError"])
                self.assertEqual(json.loads(result["content"][0]["text"])["status_code"], 404)
            finally:
                server.shutdown()
                thread.join(timeout=5)
                server.server_close()

    def test_review_flow(self):
        token = self.sign_in()
        graph = {
            "nodes": [
                {"id": "ada", "type": "Person", "label": "Ada"},
                {"id": "lab", "type": "Place", "label": "Research Lab"},
            ],
            "edges": [{"source": "ada", "target": "lab", "type": "WORKS_AT"}],
        }
        result = self.client.post(self.url, data={
            "csrf": token, "action": "add",
            "file": (io.BytesIO(json.dumps(graph).encode()), "team.json"),
        })
        self.assertEqual(result.status_code, 303)
        detail = result.headers["Location"]
        generated = self.client.post(detail, data={
            "csrf": token, "action": "generate", "source_id": "1", "revision": "1",
        }, follow_redirects=True)
        self.assertIn(b"Graph preview", generated.data)
        self.assertIn(b"WORKS_AT", generated.data)

        def ask():
            return self.client.post(self.url, data={"csrf": token, "action": "chat", "question": "Where is Ada?"}).data

        self.assertIn(b"No reviewed graph evidence", ask())
        export = "/settings/knowledge/sources/1/graphify"
        self.assertEqual(self.client.get(export).status_code, 404)
        approval = {"csrf": token, "action": "approve", "source_id": "1", "revision": "2"}
        self.assertEqual(self.client.post(detail, data=approval).status_code, 303)
        self.assertIn(b"Research Lab", ask())
        self.assertEqual(self.client.get(export).json["links"][0]["relation"], "WORKS_AT")
        self.assertIn(b"This source changed", self.client.post(detail, data=approval).data)
        self.assertEqual(self.client.post(detail, data={
            **approval, "action": "unpublish", "revision": "3",
        }).status_code, 303)
        self.assertIn(b"No reviewed graph evidence", ask())
        self.assertEqual(self.client.get(export).status_code, 404)

    def test_replacement_keeps_identity_and_restarts_review(self):
        csrf = self.sign_in()
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(name="Team", kind="text", content="Old document",
                state="approved", graph={"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []}))
            db.session.commit()
        detail = self.url + "?source=1"
        action = {"csrf": csrf, "source_id": "1", "revision": "1"}
        replacement = {"action": "replace_source", "kind": "text", "content": "New document"}
        self.assertIn(b"That action is unavailable", self.client.post(detail, data={**action, **replacement}).data)
        self.assertEqual(self.client.post(detail, data={**action, "action": "unpublish"}).status_code, 303)
        self.assertIn(b"This source changed", self.client.post(detail, data={**action, **replacement}).data)
        result = self.client.post(detail, data={**action, **replacement, "revision": "2"}, follow_redirects=True)
        self.assertIn(b"Replaced source", result.data)
        self.assertIn(b"Returned to review", result.data)
        with self.app.app_context():
            source = db.session.get(builder.GraphRAGSource, 1)
            self.assertEqual((source.name, source.content, source.state, source.graph, source.revision),
                             ("Team", "New document", "new", None, 3))

    def test_relationship_patterns_enforce_direction_on_review(self):
        csrf = self.sign_in()
        rule = {"entities": ["Person", "Organization"], "relationships": ["WORKS_AT"],
                "relationship_patterns": {"WORKS_AT": [["Person", "Organization"]]}}
        graph = {"nodes": [{"id": "a", "label": "Ada", "type": "Person"},
                           {"id": "b", "label": "Lab", "type": "Organization"}],
                 "edges": [{"source": "b", "target": "a", "type": "WORKS_AT"}]}
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(name="Team", kind="text", content="Document",
                                                 state="review", graph=graph))
            db.session.commit()
        saved = self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "local", "ontology": json.dumps(rule),
        })
        self.assertEqual(saved.status_code, 303)
        action = {"csrf": csrf, "source_id": "1", "revision": "1"}
        detail = self.url + "?source=1"
        result = self.client.post(detail, data={**action, "action": "approve"})
        self.assertIn(b"incompatible entity types", result.data)
        graph["edges"][0].update(source="a", target="b")
        result = self.client.post(detail, data={**action, "action": "edit_graph", "graph_json": json.dumps(graph)})
        self.assertEqual(result.status_code, 303)
        self.assertEqual(self.client.post(detail, data={
            **action, "revision": "2", "action": "approve",
        }).status_code, 303)

    def test_review_corrections_require_valid_graph_and_current_revision(self):
        csrf = self.sign_in()
        original = {"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []}
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(name="Team", kind="text", content="Document",
                                                  state="review", graph=original))
            db.session.commit()
        url = self.url + "?source=1"
        edit = {"csrf": csrf, "source_id": "1", "revision": "1", "action": "edit_graph"}
        invalid = self.client.post(url, data={**edit, "graph_json": "draft without valid JSON"})
        self.assertIn(b"Provide valid graph JSON", invalid.data)
        self.assertIn(b"draft without valid JSON", invalid.data)
        corrected = {"nodes": [{"id": "a", "label": "Ada Lovelace", "type": "Person"}], "edges": []}
        self.assertEqual(self.client.post(url, data={**edit, "graph_json": json.dumps(corrected)}).status_code, 303)
        self.assertIn(b"This source changed", self.client.post(url, data={**edit, "graph_json": json.dumps(original)}).data)
        approved = self.client.post(url, data={**edit, "action": "approve", "revision": "2"})
        self.assertEqual(approved.status_code, 303)
        export = self.client.get("/settings/knowledge/sources/1/graphify")
        self.assertEqual(export.json["nodes"][0]["label"], "Ada Lovelace")
        rejected = self.client.post(url, data={**edit, "revision": "3", "graph_json": json.dumps(original)})
        self.assertIn(b"That action is unavailable", rejected.data)

    def test_chat_preserves_reviewed_evidence_when_generation_fails(self):
        csrf = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "openai", "model": "fixture",
        }).status_code, 303)
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(name="Team", kind="text", content="Document", state="approved", graph={
                "nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": [],
            }))
            db.session.commit()
        with patch.object(builder, "provider_request", side_effect=ValueError("The provider reports exhausted API credits.")):
            result = self.client.post(self.url, data={"csrf": csrf, "action": "chat", "question": "Ada"})
        self.assertIn(b"exhausted API credits", result.data)
        self.assertIn(b"Ada (Person)", result.data)
        with self.app.app_context():
            turn = db.session.scalar(db.select(builder.GraphRAGChatTurn))
            self.assertEqual(turn.evidence[0]["name"], "Team")

    def test_provider_sharing_pause_keeps_local_chat_and_model_discovery(self):
        csrf = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "openai", "model": "fixture", "provider_generation_enabled": "0",
        }).status_code, 303)
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(name="Team", kind="text", content="Document", state="approved", graph={
                "nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": [],
            }))
            db.session.commit()
        with patch.object(builder, "provider_request", return_value={"data": [{"id": "fixture"}]}) as provider:
            result = self.client.post(self.url, data={"csrf": csrf, "action": "chat", "question": "Ada"})
            self.assertIn(b"Ada (Person)", result.data)
            with self.app.app_context(), self.assertRaisesRegex(ValueError, "External generation is paused"):
                builder.extract(builder.settings(), SimpleNamespace(kind="text", content="Ada works at Lab."))
            provider.assert_not_called()
            discovery = self.client.post(self.settings_url, data={"csrf": csrf, "action": "discover"})
            self.assertIn(b"1 models available", discovery.data)
            self.assertEqual(provider.call_args.args[1], "models")

    def test_provider_reports_exhausted_credits_without_echoing_remote_text(self):
        csrf = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "openai", "credential": "fixture-key",
        }).status_code, 303)
        with self.app.app_context(), patch.object(builder.requests, "Session") as session_class:
            response = session_class.return_value.__enter__.return_value.request.return_value.__enter__.return_value
            response.status_code = 429
            response.iter_content.return_value = [b'{"error":{"code":"credit_balance_exhausted","message":"private"}}']
            with self.assertRaisesRegex(ValueError, "exhausted API credits"):
                builder.provider_request(builder.settings(), "chat/completions", {"model": "fixture"})

    def test_ollama_extraction_sends_schema_and_validates_result(self):
        csrf = self.sign_in()
        self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "ollama", "model": "fixture:latest", "ontology": '{"entities":["Person"]}',
        })
        graph = {"nodes": [{"id": "1", "type": "Person", "label": "Ada"}], "edges": []}
        source = SimpleNamespace(kind="text", content="Ada works at the laboratory.")
        response = {"message": {"content": json.dumps(graph)}}
        with self.app.app_context(), patch.object(builder, "provider_request", return_value=response) as request:
            self.assertEqual(builder.extract(builder.settings(), source), graph)
            payload = request.call_args.args[2]
            self.assertEqual(payload["options"]["temperature"], 0)
            self.assertEqual(payload["format"]["properties"]["nodes"]["items"]["properties"]["type"]["enum"], ["Person"])

    def test_ollama_provider_discovers_and_generates_without_api_key(self):
        csrf = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "ollama", "model": "fixture:latest",
        }).status_code, 303)
        with self.app.app_context(), patch.object(builder.requests, "Session") as session_class:
            request = session_class.return_value.__enter__.return_value.request
            response = request.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.side_effect = [
                [b'{"models":[{"name":"fixture:latest"}]}'],
                [b'{"message":{"content":"Answer [1]."}}'],
            ]
            config = builder.settings()
            self.assertEqual(builder.discover_models(config), ["fixture:latest"])
            self.assertEqual(builder.complete(config, "Use reviewed evidence", {"question": "Ada"}), "Answer [1].")
            self.assertEqual([call.args for call in request.call_args_list], [
                ("GET", "http://127.0.0.1:11434/api/tags"), ("POST", "http://127.0.0.1:11434/api/chat"),
            ])
            self.assertEqual(request.call_args.kwargs["headers"], {})
            self.assertFalse(request.call_args.kwargs["json"]["stream"])
            self.assertFalse(request.call_args.kwargs["allow_redirects"])

    def test_anthropic_discovery_messages_and_provider_key_isolation(self):
        csrf = self.sign_in()
        fields = {"csrf": csrf, "model": "claude-test"}
        self.assertEqual(self.client.post(self.settings_url, data={
            **fields, "provider": "openai", "credential": "openai-fixture-key",
        }).status_code, 303)
        self.assertEqual(self.client.post(self.settings_url, data={
            **fields, "provider": "anthropic",
        }).status_code, 303)
        with self.app.app_context():
            self.assertIsNone(builder.provider_credential("anthropic"))
            self.assertIsNotNone(builder.provider_credential("openai"))
        self.assertEqual(self.client.post(self.settings_url, data={
            **fields, "provider": "anthropic", "credential": "anthropic-fixture-key",
        }).status_code, 303)

        with self.app.app_context(), patch.object(builder.requests, "Session") as session_class:
            request = session_class.return_value.__enter__.return_value.request
            response = request.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.side_effect = [
                [b'{"data":[{"id":"first"}],"has_more":true,"last_id":"a&b"}'],
                [b'{"data":[{"id":"second"}],"has_more":false}'],
                [b'{"content":[{"type":"text","text":"Answer [1]."}]}'],
            ]
            config = builder.settings()
            self.assertEqual(builder.discover_models(config), ["first", "second"])
            self.assertEqual(builder.complete(config, "Use only the evidence", {"question": "Ada"}), "Answer [1].")
            self.assertEqual([call.args for call in request.call_args_list], [
                ("GET", "https://api.anthropic.com/v1/models"),
                ("GET", "https://api.anthropic.com/v1/models?after_id=a%26b"),
                ("POST", "https://api.anthropic.com/v1/messages"),
            ])
            kwargs = request.call_args.kwargs
            self.assertEqual(kwargs["headers"], {"x-api-key": "anthropic-fixture-key", "anthropic-version": "2023-06-01"})
            self.assertEqual(kwargs["json"]["system"], "Use only the evidence")
            self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(self.client.post(self.settings_url, data={
            **fields, "provider": "openai", "clear_credential": "1",
        }).status_code, 303)
        with self.app.app_context():
            self.assertIsNone(builder.provider_credential("openai"))
            self.assertIsNotNone(builder.provider_credential("anthropic"))


    def test_extraction_retains_only_verbatim_source_excerpts(self):
        source = SimpleNamespace(kind="text", content="Ada joined Lab in May.")
        returned = {"nodes": [{"id": "a", "type": "Person", "label": "Ada", "excerpt": "Ada joined Lab"},
                              {"id": "b", "type": "Place", "label": "Lab", "excerpt": "invented text"}],
                    "edges": [{"source": "a", "target": "b", "type": "JOINED", "excerpt": "joined Lab in May"}]}
        with self.app.app_context(), patch.object(builder, "complete", return_value=json.dumps(returned)):
            graph = builder.extract(builder.settings(), source)
            self.assertEqual(graph["nodes"][0]["excerpt"], "Ada joined Lab")
            self.assertNotIn("excerpt", graph["nodes"][1])
            self.assertEqual(graph["edges"][0]["excerpt"], "joined Lab in May")
            row = builder.GraphRAGSource(name="Team", kind="text", content=source.content,
                                        graph=graph, state="approved")
            db.session.add(row)
            db.session.flush()
            self.assertNotIn("excerpt", str(builder.graphify_export(row)))
            self.assertNotIn("excerpt", str(builder.retrieve("Ada", [row], 5)))

    @unittest.skipUnless(find_spec("graphrag_sdk"), "Optional FalkorDB GraphRAG SDK is not installed")
    def test_sdk_chunking_feeds_reviewable_extraction(self):
        csrf = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "local", "chunking_mode": "falkor-sdk",
        }).status_code, 303)
        source = SimpleNamespace(kind="text", content="a" * 15_500 + "b" * 1_000)
        result = {"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []}
        with self.app.app_context(), patch.object(builder, "complete", return_value=json.dumps(result)) as provider:
            graph = builder.extract(builder.settings(), source)
        self.assertEqual([node["label"] for node in graph["nodes"]], ["Ada"])
        passages = [call.args[2]["document"] for call in provider.call_args_list]
        self.assertEqual(passages, [source.content[:16_000], source.content[15_500:]])

    def test_long_document_extraction_merges_chunk_local_ids(self):
        first = {"nodes": [{"id": "a", "label": "Ada", "type": "Person"},
                           {"id": "b", "label": "Lab", "type": "Place"}],
                 "edges": [{"source": "a", "target": "b", "type": "WORKS_AT"}]}
        second = {"nodes": [{"id": "b", "label": "ada", "type": "Person"},
                            {"id": "a", "label": "Paris", "type": "Place"}],
                  "edges": [{"source": "b", "target": "a", "type": "VISITS"}]}
        text = "a" * 15_000 + "\n" + "b" * 2_000
        source = SimpleNamespace(kind="text", content=text)
        with self.app.app_context(), patch.object(builder, "complete", side_effect=[
            json.dumps(first), json.dumps(second),
        ]) as provider:
            graph = builder.extract(builder.settings(), source)
        self.assertEqual(provider.call_count, 2)
        self.assertTrue(provider.call_args_list[0].args[2]["document"].endswith("\n"))
        self.assertTrue(provider.call_args_list[1].args[2]["document"].endswith("b" * 2_000))
        labels = {node["id"]: node["label"] for node in graph["nodes"]}
        self.assertEqual(len(labels), 3)
        self.assertEqual([(labels[e["source"]], e["type"], labels[e["target"]]) for e in graph["edges"]],
                         [("Ada", "WORKS_AT", "Lab"), ("Ada", "VISITS", "Paris")])

    def test_switching_provider_restores_its_saved_model_selection(self):
        csrf = self.sign_in()

        def save(provider, form_provider, model, extraction, chat):
            response = self.client.post(self.settings_url, data={
                "csrf": csrf, "provider": provider, "model_provider": form_provider,
                "model": model, "extraction_model": extraction, "chat_model": chat,
            })
            self.assertEqual(response.status_code, 303)

        save("openai", "openai", "o-default", "o-extract", "o-chat")
        save("anthropic", "openai", "o-default", "o-extract", "o-chat")
        with self.app.app_context():
            self.assertEqual(builder.settings().model, "")
        save("anthropic", "anthropic", "a-default", "", "a-chat")
        save("openai", "anthropic", "a-default", "", "a-chat")
        with self.app.app_context():
            config = builder.settings()
            self.assertEqual((config.model, config.extraction_model, config.chat_model),
                             ("o-default", "o-extract", "o-chat"))
        save("anthropic", "openai", "o-default", "o-extract", "o-chat")
        with self.app.app_context():
            config = builder.settings()
            self.assertEqual((config.model, config.extraction_model, config.chat_model),
                             ("a-default", None, "a-chat"))

    def test_distinct_models_and_legacy_default_are_used_for_provider_calls(self):
        csrf = self.sign_in()
        settings = {"csrf": csrf, "provider": "openai", "model": "legacy-model",
                    "extraction_model": "extract-model", "chat_model": "answer-model"}
        self.assertEqual(self.client.post(self.settings_url, data=settings).status_code, 303)
        self.client.post(self.url, data={
            "csrf": csrf, "action": "add", "name": "Study", "kind": "text", "content": "Ada studies materials.",
        })
        graph = {"nodes": [{"id": "a", "type": "Person", "label": "Ada"}], "edges": []}
        with patch.object(builder, "provider_request") as provider:
            provider.return_value = {"choices": [{"message": {"content": json.dumps(graph)}}]}
            generate = {"csrf": csrf, "source_id": "1", "revision": "1", "action": "generate"}
            self.assertEqual(self.client.post(self.url, data=generate).status_code, 303)
            self.assertEqual(provider.call_args.args[2]["model"], "extract-model")
            self.assertEqual(self.client.post(self.url, data={
                **generate, "revision": "2", "action": "approve",
            }).status_code, 303)
            provider.return_value = {"choices": [{"message": {"content": "Ada appears in the study [1]."}}]}
            ask = {"csrf": csrf, "action": "chat", "question": "Ada"}
            self.assertIn(b"Ada appears in the study", self.client.post(self.url, data=ask).data)
            self.assertEqual(provider.call_args.args[2]["model"], "answer-model")
            self.assertEqual(self.client.post(self.settings_url, data={**settings, "chat_model": ""}).status_code, 303)
            self.client.post(self.url, data=ask)
            self.assertEqual(provider.call_args.args[2]["model"], "legacy-model")

    def test_retrieval_settings_change_chat_results_without_restart(self):
        csrf = self.sign_in()
        with self.app.app_context():
            for name, left, right, relation in (
                ("Team", ("Ada", "Person"), ("Lab", "Organization"), "WORKS_AT"),
                ("Locations", ("Lab", "Organization"), ("Paris", "Place"), "LOCATED_IN"),
            ):
                db.session.add(builder.GraphRAGSource(
                    name=name, kind="text", content=name, state="approved",
                    graph={"nodes": [{"id": "a", "label": left[0], "type": left[1]},
                                     {"id": "b", "label": right[0], "type": right[1]}],
                           "edges": [{"source": "a", "target": "b", "type": relation}]},
                ))
            db.session.commit()

        def ask(mode, cap):
            self.client.post(self.url, data={"csrf": csrf, "action": "clear_chat"})
            response = self.client.post(self.settings_url, data={
                "csrf": csrf, "provider": "local", "retrieval_mode": mode, "search_source_limit": str(cap),
            })
            self.assertEqual(response.status_code, 303)
            return self.client.post(self.url, data={
                "csrf": csrf, "action": "chat", "question": "Ada",
            }).data

        self.assertIn(b"LOCATED_IN", ask("neighbors", 2))
        self.assertNotIn(b"LOCATED_IN", ask("direct", 2))
        self.assertIn(b"No reviewed graph evidence", ask("neighbors", 1))

    def test_followup_only_uses_context_with_current_approved_evidence(self):
        csrf = self.sign_in()
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(
                name="Team", kind="text", content="Document", state="approved",
                graph={"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []},
            ))
            db.session.commit()
        ask = {"csrf": csrf, "action": "chat"}
        first = self.client.post(self.url, data={**ask, "question": "Ada"})
        self.assertIn(b"Use my previous question as context", first.data)
        followup = {**ask, "question": "Tell me more", "use_previous_question": "1"}
        result = self.client.post(self.url, data=followup)
        self.assertEqual(result.data.count(b"Ada (Person)"), 2)
        self.client.post(self.url, data={
            "csrf": csrf, "source_id": "1", "revision": "1", "action": "unpublish",
        })
        result = self.client.post(self.url, data=followup)
        self.assertIn(b"Ask a new question when no previous question has current evidence", result.data)
        self.assertNotIn(b"Ada (Person)", result.data)

    def test_chat_history_is_session_bound_and_rechecks_approval(self):
        token = self.sign_in()
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(
                name="Team", kind="text", content="Document", state="approved",
                graph={"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []},
            ))
            db.session.commit()
        request = {"csrf": token, "action": "chat", "question": "Who is Ada?", "chat_redirect": "1"}
        self.assertEqual(self.client.post(self.url, data=request).status_code, 303)
        self.assertIn(b"Who is Ada?", self.client.get(self.url).data)
        other = self.app.test_client()
        other.post("/login", data={"dev_key": "isolated"})
        self.assertNotIn(b"Who is Ada?", other.get(self.url).data)
        self.assertEqual(self.client.post(self.url, data={
            "csrf": token, "action": "unpublish", "source_id": "1", "revision": "1",
        }).status_code, 303)
        self.assertNotIn(b"Who is Ada?", self.client.get(self.url).data)
        self.assertEqual(self.client.post(self.url, data={"csrf": token, "action": "clear_chat"}).status_code, 303)
        with self.app.app_context():
            self.assertEqual(db.session.scalars(db.select(builder.GraphRAGChatTurn)).all(), [])

    def test_source_filters_are_literal_and_retained_in_detail_links(self):
        self.sign_in()
        with self.app.app_context():
            for name, state in (("Lab 10%", "review"), ("Lab 100", "review"), ("Approved 20%", "approved")):
                db.session.add(builder.GraphRAGSource(name=name, kind="text", content="Draft", state=state))
            db.session.commit()
        response = self.client.get(self.url, query_string={"source_search": "%", "source_status": "review"})
        self.assertIn(b"Lab 10%", response.data)
        self.assertNotIn(b"Lab 100", response.data)
        self.assertNotIn(b"Approved 20%", response.data)
        self.assertIn(b"source_status=review", response.data)
        self.assertIn(b"source_search=%25", response.data)
        empty = self.client.get(self.url, query_string={"source_search": "missing"})
        self.assertIn(b"No sources match these filters", empty.data)

    def test_workspace_graphify_export_scopes_ids_and_excludes_unapproved_sources(self):
        url = "/settings/knowledge/graphify"
        self.assertEqual(self.client.get(url).status_code, 302)
        csrf = self.sign_in()
        graph = {"nodes": [{"id": "a", "label": "Ada", "type": "Person", "excerpt": "private excerpt"},
                           {"id": "b", "label": "Lab", "type": "Place"}],
                 "edges": [{"source": "a", "target": "b", "type": "WORKS_AT"}]}
        with self.app.app_context():
            for name, state in (("First", "approved"), ("Second", "approved"), ("Draft", "review")):
                db.session.add(builder.GraphRAGSource(name=name, kind="text", content="raw source",
                                                      state=state, graph=graph))
            db.session.commit()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        bundle = response.json
        self.assertEqual({source["source"] for source in bundle["graph"]["sources"]}, {"First", "Second"})
        nodes = {node["id"]: node for node in bundle["nodes"]}
        self.assertEqual(len(nodes), 4)
        self.assertEqual(len(bundle["links"]), 2)
        for edge in bundle["links"]:
            self.assertEqual(nodes[edge["source"]]["source_id"], edge["source_id"])
            self.assertEqual(nodes[edge["target"]]["source_id"], edge["source_id"])
        self.assertNotIn(b"private excerpt", response.data)
        self.assertNotIn(b"raw source", response.data)

        def upload(bundle_bytes):
            return self.client.post(url, data={
                "csrf": csrf, "bundle": (io.BytesIO(bundle_bytes), "workspace.json"),
            }, follow_redirects=True)

        first, second = bundle["links"]
        first["target"] = second["target"]
        self.assertIn(b"Relationships must connect nodes from the same source revision",
                      upload(json.dumps(bundle).encode()).data)
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(builder.GraphRAGSource)), 3)
        self.assertIn(b"Imported 2 sources for review", upload(response.data).data)
        with self.app.app_context():
            imports = db.session.scalars(db.select(builder.GraphRAGSource)
                                         .where(builder.GraphRAGSource.id > 3)).all()
            self.assertEqual({(item.name, item.state) for item in imports}, {("First", "review"), ("Second", "review")})
            self.assertTrue(all(item.graph["edges"] == graph["edges"] for item in imports))


    def test_source_grant_only_reads_one_approved_revision(self):
        csrf = self.sign_in()
        with self.app.app_context():
            for name in ("Shared source", "Private second source"):
                db.session.add(builder.GraphRAGSource(
                    name=name, kind="text", content="Original document content",
                    state="approved", graph={"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []},
                ))
            db.session.commit()

        grants = "/settings/knowledge/sources/1/read-grants"
        form = {"csrf": csrf, "revision": "1", "label": "Test client", "action": "issue"}
        issued = self.client.post(grants, data=form)
        self.assertEqual(issued.status_code, 200)
        self.assertEqual(issued.headers["Cache-Control"], "no-store")
        token = re.search(rb'readonly value="([A-Za-z0-9_-]{43})"', issued.data)[1].decode()
        self.assertNotIn(token.encode(), self.client.get(self.url + "?source=1").data)
        with self.app.app_context():
            grant = db.session.get(builder.GraphRAGReadGrant, 1)
            self.assertNotEqual(grant.digest, token)

        client = self.app.test_client()
        api = "/api/v1/knowledge/builder-search"
        headers = {"Authorization": "Bearer " + token}
        payload = {"query": "Ada", "scope": "builder"}
        result = client.post(api, headers=headers, json=payload)
        self.assertEqual(result.status_code, 200)
        self.assertEqual([fact["source_id"] for fact in result.json["evidence"]], [1])
        self.assertNotIn(b"Original document content", result.data)
        with self.app.app_context():
            grant = db.session.get(builder.GraphRAGReadGrant, 1)
            self.assertIsNotNone(grant.expires_at)
            grant.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.session.commit()
        self.assertEqual(client.post(api, headers=headers, json=payload).status_code, 403)
        with self.app.app_context():
            db.session.get(builder.GraphRAGReadGrant, 1).expires_at = None
            db.session.commit()
        self.assertEqual(client.post(api, headers=headers, json=payload).status_code, 200)

        self.assertEqual(client.post(api, headers=headers, json={**payload, "scope": "shared"}).status_code, 400)
        self.assertEqual(client.post(api, json=payload).status_code, 403)
        self.assertEqual(self.client.post(api, json=payload).status_code, 403)
        self.assertEqual(self.client.post(grants, data={**form, "action": "revoke", "grant_id": "1"}).status_code, 303)
        self.assertEqual(client.post(api, headers=headers, json=payload).status_code, 403)

        issued = self.client.post(grants, data=form)
        token = re.search(rb'readonly value="([A-Za-z0-9_-]{43})"', issued.data)[1].decode()
        headers["Authorization"] = "Bearer " + token
        self.assertEqual(self.client.post(self.url, data={
            "csrf": csrf, "source_id": "1", "revision": "1", "action": "unpublish",
        }).status_code, 303)
        self.assertEqual(client.post(api, headers=headers, json=payload).status_code, 403)

    def test_suspending_builder_mcp_blocks_reads_and_issuance_until_reenabled(self):
        csrf = self.sign_in()
        with self.app.app_context():
            source = builder.GraphRAGSource(name="Team", kind="text", content="Document", state="approved", graph={
                "nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": [],
            })
            db.session.add(source)
            db.session.flush()
            token = builder.issue_read_grant(source, "Existing reader")
            db.session.commit()

        def set_access(value):
            self.assertEqual(self.client.post(self.settings_url, data={
                "csrf": csrf, "provider": "local", "mcp_read_enabled": value,
            }).status_code, 303)

        def search():
            return self.app.test_client().post("/api/v1/knowledge/builder-search",
                headers={"Authorization": f"Bearer {token}"}, json={"scope": "builder", "query": "Ada"})

        self.assertEqual(search().status_code, 200)
        set_access("0")
        self.assertEqual(search().status_code, 403)
        create = self.client.post("/settings/knowledge/sources/1/read-grants", data={
            "csrf": csrf, "revision": "1", "action": "issue", "label": "Another reader",
        }, follow_redirects=True)
        self.assertIn(b"Builder MCP access is suspended", create.data)
        set_access("1")
        self.assertEqual(search().status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(builder.GraphRAGReadGrant)), 1)

    def test_stdio_mcp_reads_approved_facts_with_private_token_file(self):
        with self.app.app_context():
            source = builder.GraphRAGSource(name="Team", kind="text", content="Private source text",
                                            state="approved", graph={
                "nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": [],
            })
            db.session.add(source)
            db.session.flush()
            token = builder.issue_read_grant(source, "Test client")
            db.session.commit()
        token_path = Path(self.app.config["UPLOAD_FOLDER"]) / "token"
        token_path.touch(mode=0o600)
        token_path.write_text(token + "\n")
        server = make_server("127.0.0.1", 0, self.app)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            command = [sys.executable, str(Path(__file__).resolve().parents[1] / "mcp_server.py"),
                       "--portal-url", f"http://127.0.0.1:{server.server_port}",
                       "--knowledge-token-file", str(token_path)]
            calls = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "bb_knowledge_search", "arguments": {"query": "Ada", "scope": "builder"},
                }},
            ]
            outcome = subprocess.run(command, text=True, input="\n".join(map(json.dumps, calls)) + "\n",
                                     capture_output=True, check=True, timeout=15)
            responses = {item["id"]: item["result"] for item in map(json.loads, outcome.stdout.splitlines())}
            self.assertEqual([tool["name"] for tool in responses[1]["tools"]], ["bb_knowledge_search"])
            result = json.loads(responses[2]["content"][0]["text"])
            self.assertEqual(result["evidence"][0]["fact"], "Ada (Person)")
            self.assertEqual(result["evidence"][0]["document_id"], "gr-1")
            self.assertNotIn("Private source text", outcome.stdout)
            self.assertNotIn(token, outcome.stdout)

            token_path.chmod(0o644)
            denied = subprocess.run(command, text=True, input="", capture_output=True, timeout=5)
            self.assertEqual(denied.returncode, 2)
            self.assertIn("private file", denied.stderr)
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()

    def test_mcp_uses_separate_builder_endpoint(self):
        with patch.multiple(mcp_server, KNOWLEDGE_TOKEN="test-token", BASE_URL="http://127.0.0.1:5000"), \
             patch.object(mcp_server, "_req") as request:
            for scope, path in (("builder", "/knowledge/builder-search"), ("shared", "/knowledge/search")):
                args = {"query": "Ada", "scope": scope}
                mcp_server.dispatch("bb_knowledge_search", args)
                request.assert_called_with("POST", path, args, headers={
                    "Content-Type": "application/json", "Authorization": "Bearer test-token",
                })

    def test_sync_waits_for_missing_builder_tables_before_writing(self):
        from config import Config

        sync = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "knowledge-sync"))
        with self.app.app_context(), db.engine.begin() as connection:
            builder.GraphRAGChatTurn.__table__.drop(connection)
        with patch.object(Config, "SQLALCHEMY_DATABASE_URI", self.app.config["SQLALCHEMY_DATABASE_URI"]):
            report = {}
            self.assertEqual(sync["builder_retention"](True, report), {"state": "awaiting-schema"})
            self.assertEqual(report, {})

    def test_sync_reads_live_retention_and_removes_expired_grants(self):
        from config import Config

        sync = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "knowledge-sync"))
        tick = sync["builder_retention"]
        token = self.sign_in()
        with self.app.app_context():
            for age in (0, 3):
                source = builder.GraphRAGSource(
                    name=f"Source {age}", kind="text", content="Document", state="approved",
                    created_at=datetime.now(timezone.utc) - timedelta(days=age),
                    graph={"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []},
                )
                db.session.add(source)
                db.session.flush()
                builder.issue_read_grant(source, f"Client {age}")
            db.session.commit()
        database = self.app.config["SQLALCHEMY_DATABASE_URI"]
        with patch.object(Config, "SQLALCHEMY_DATABASE_URI", database):
            self.assertEqual(tick(True), {"state": "disabled"})
            response = self.client.post(self.settings_url, data={
                "csrf": token, "provider": "local", "retention_days": "1", "scheduled_purge": "1",
            })
            self.assertEqual(response.status_code, 303)
            self.assertEqual(tick(False), {"state": "report-only", "expired": 1})
            self.assertEqual(tick(True), {"state": "applied", "deleted": 1})
            self.assertEqual(tick(True), {"state": "applied", "deleted": 0})
        with self.app.app_context():
            self.assertEqual(db.session.scalars(db.select(builder.GraphRAGSource.id)).all(), [1])
            self.assertEqual(db.session.scalars(db.select(builder.GraphRAGReadGrant.source_id)).all(), [1])

    def test_falkor_projection_only_copies_current_approved_graphs(self):
        csrf = self.sign_in()
        response = self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "local", "retention_days": "1", "falkor_projection": "publish",
            "falkor_username": "builder-writer", "falkor_password": "test-password",
        })
        self.assertEqual(response.status_code, 303)
        self.assertNotIn(b"test-password", self.client.get(self.settings_url).data)
        graph = {"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []}
        with self.app.app_context():
            credential = db.session.get(graphrag_falkor.GraphRAGProjectionCredential, 1)
            self.assertNotEqual(credential.ciphertext, "test-password")
            for name, state, age in (("Approved", "approved", 0), ("Draft", "review", 0), ("Expired", "approved", 4)):
                db.session.add(builder.GraphRAGSource(
                    name=name, kind="text", content="Raw document", state=state, graph=graph,
                    created_at=datetime.now(timezone.utc) - timedelta(days=age),
                ))
            db.session.commit()
            writer = Mock()
            writer.query.return_value.result_set = []
            with patch.object(graphrag_falkor, "projection_writer", return_value=writer):
                self.assertEqual(graphrag_falkor.sync_projection(False), {"state": "report-only", "sources": 1})
                writer.query.assert_not_called()
                self.assertEqual(graphrag_falkor.sync_projection(True), {"state": "published", "sources": 1})
                payload = writer.query.call_args.args[1]
                self.assertEqual([row["name"] for row in payload["sources"]], ["Approved"])
                self.assertNotIn("Raw document", str(payload))
                builder.settings().falkor_projection = "clear"
                db.session.commit()
                self.assertEqual(graphrag_falkor.sync_projection(True), {"state": "cleared", "sources": 0})
                self.assertEqual(writer.query.call_args.args[1]["sources"], [])

    def test_settings_shows_sanitized_sync_outcomes(self):
        self.sign_in()
        path = Path(self.app.config["UPLOAD_FOLDER"]) / "sync-status.json"
        self.app.config["KNOWLEDGE_SYNC_STATUS"] = str(path)
        path.write_text(json.dumps({
            "builder_projection": {"state": "published", "sources": 2, "error": "internal detail"},
            "builder_retention": {"state": "applied", "deleted": 1},
        }))
        response = self.client.get(self.settings_url + "?section=storage")
        self.assertIn(b"Last sync published 2 approved graphs to FalkorDB", response.data)
        self.assertIn(b"Last sync deleted 1 expired sources", response.data)
        self.assertNotIn(b"internal detail", response.data)
        with self.app.app_context():
            builder.record_sync_outcome("builder_projection", {"state": "cleared", "error": "raw credential detail"})
            db.session.commit()
        response = self.client.get(self.settings_url + "?section=storage")
        self.assertIn(b"Last sync cleared the FalkorDB projection", response.data)
        self.assertIn(b"Last sync deleted 1 expired sources", response.data)
        self.assertNotIn(b"raw credential detail", response.data)
        self.assertNotIn(b"Last sync published 2", response.data)

        path.write_text('{"builder_projection": {"state": []}, "builder_retention": null}')
        self.assertEqual(self.client.get(self.settings_url + "?section=storage").status_code, 200)

    def test_manual_sync_respects_the_shared_projection_lock(self):
        csrf = self.sign_in()
        with self.app.app_context():
            lock_path = Path(db.engine.url.database + ".graphrag-falkor.lock")
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.client.post(self.settings_url, data={
                "csrf": csrf, "action": "sync_projection",
            }, follow_redirects=True)
        self.assertIn(b"A FalkorDB projection is already running", result.data)

    def test_installation_socket_can_be_adopted_without_rotating_writer(self):
        csrf = self.sign_in()
        self.app.config["KNOWLEDGE_FALKOR_SOCKET"] = "/run/installation.sock"
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "local", "falkor_username": "builder", "falkor_password": "fixture-key",
        }).status_code, 303)
        with self.app.app_context():
            stored = db.session.get(graphrag_falkor.GraphRAGProjectionCredential, 1)
            self.assertIsNone(stored.socket_path)
            ciphertext = stored.ciphertext
        self.assertIn(b"Save installation socket", self.client.get(self.settings_url + "?section=storage").data)
        adopted = self.client.post(self.settings_url, data={"csrf": csrf, "action": "adopt_socket"})
        self.assertEqual(adopted.status_code, 303)
        self.app.config.pop("KNOWLEDGE_FALKOR_SOCKET")
        with self.app.app_context(), patch.object(Path, "is_socket", return_value=True), \
             patch.object(graphrag_falkor.knowledge_falkor, "_client") as client:
            stored = db.session.get(graphrag_falkor.GraphRAGProjectionCredential, 1)
            self.assertEqual((stored.socket_path, stored.ciphertext), ("/run/installation.sock", ciphertext))
            graphrag_falkor.projection_writer()
            client.assert_called_once_with("/run/installation.sock", "builder", "fixture-key", "builder")

    def test_falkor_socket_prefers_database_and_requires_credentials_to_change(self):
        csrf = self.sign_in()
        fields = {
            "csrf": csrf, "provider": "local", "falkor_projection": "publish",
            "falkor_username": "projector", "falkor_password": "test-password",
        }
        self.app.config["KNOWLEDGE_FALKOR_SOCKET"] = "/run/falkor-legacy.sock"
        self.assertEqual(self.client.post(self.settings_url, data=fields).status_code, 303)
        with self.app.app_context(), patch.object(Path, "is_socket", return_value=True), \
             patch.object(graphrag_falkor.knowledge_falkor, "_client") as client:
            graphrag_falkor.projection_writer()
            client.assert_called_once_with("/run/falkor-legacy.sock", "projector", "test-password", "builder")

        fields["falkor_socket"] = "/run/falkor-builder.sock"
        denied = self.client.post(self.settings_url, data={**fields, "falkor_password": ""})
        self.assertIn(b"Re-enter the writer password", denied.data)
        self.assertEqual(self.client.post(self.settings_url, data=fields).status_code, 303)
        with self.app.app_context(), patch.object(Path, "is_socket", return_value=True), \
             patch.object(graphrag_falkor.knowledge_falkor, "_client") as client:
            graphrag_falkor.projection_writer()
            client.assert_called_once_with("/run/falkor-builder.sock", "projector", "test-password", "builder")
            client.return_value.select_graph.assert_called_once_with(graphrag_falkor.GRAPH)

    def test_startup_upgrades_populated_legacy_builder_database(self):
        database = Path(self.app.config["UPLOAD_FOLDER"]) / "legacy.db"
        with self.app.app_context():
            sealed = builder.seal("legacy-provider-secret")
        legacy_token = "x" * 43

        def seed():
            with sqlite3.connect(database) as conn:
                conn.executescript("""
                    CREATE TABLE graph_rag_settings (
                        id INTEGER PRIMARY KEY, provider VARCHAR(32) NOT NULL, credential TEXT,
                        model VARCHAR(160) NOT NULL, ontology JSON NOT NULL,
                        retention_days INTEGER NOT NULL, result_limit INTEGER NOT NULL
                    );
                    CREATE TABLE graph_rag_source (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(160) NOT NULL, kind VARCHAR(16) NOT NULL,
                        content TEXT NOT NULL, state VARCHAR(16) NOT NULL, graph JSON, created_at DATETIME NOT NULL,
                        revision INTEGER NOT NULL
                    );
                    CREATE TABLE graph_rag_read_grant (
                        id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES graph_rag_source(id),
                        revision INTEGER NOT NULL, label VARCHAR(120) NOT NULL, digest VARCHAR(64) NOT NULL UNIQUE
                    );
                    CREATE TABLE graph_rag_projection_credential (
                        id INTEGER PRIMARY KEY, username VARCHAR(120) NOT NULL, ciphertext TEXT NOT NULL
                    );
                """)
                conn.execute("INSERT INTO graph_rag_settings VALUES (1, 'openai', ?, 'legacy-model', '{}', 14, 7)",
                             (sealed,))
                conn.execute("INSERT INTO graph_rag_source VALUES (8, 'Team', 'text', 'Document', 'approved', ?, ?, 3)",
                             (json.dumps({"nodes": [{"id": "a", "label": "Ada", "type": "Person"}], "edges": []}),
                              datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")))
                conn.execute("INSERT INTO graph_rag_read_grant VALUES (1, 8, 3, 'Existing client', ?)",
                             (hashlib.sha256(legacy_token.encode()).hexdigest(),))
                conn.execute("INSERT INTO graph_rag_projection_credential VALUES (1, 'existing-writer', ?)", (sealed,))

        seed()
        config = SimpleNamespace(**{
            key: self.app.config[key] for key in (
                "TESTING", "SECRET_KEY", "UPLOAD_FOLDER", "PROGRAMS_ROOT", "WORKSPACE_SYNC_ASYNC", "DEV_KEY",
            )
        })
        config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{database}"
        for _ in range(2):
            upgraded = create_app(config)
            with upgraded.app_context():
                settings = builder.settings()
                self.assertEqual((settings.model, settings.result_limit, settings.retention_days),
                                 ("legacy-model", 7, 14))
                self.assertEqual((settings.chunking_mode, settings.retrieval_mode, settings.falkor_projection),
                                 ("native", "neighbors", "off"))
                self.assertEqual(builder.provider_credential("openai").ciphertext, sealed)
                writer = db.session.get(graphrag_falkor.GraphRAGProjectionCredential, 1)
                self.assertIsNone(writer.socket_path)
                self.assertEqual(writer.username, "existing-writer")
            result = upgraded.test_client().post("/api/v1/knowledge/builder-search",
                json={"scope": "builder", "query": "Ada"}, headers={"Authorization": f"Bearer {legacy_token}"})
            self.assertEqual(result.status_code, 200)
            self.assertEqual((result.json["revision"], result.json["evidence"][0]["fact"]), (3, "Ada (Person)"))

    def test_provider_credential_migration_moves_existing_ciphertext_once(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE graph_rag_settings (id INTEGER PRIMARY KEY, provider TEXT, credential TEXT)"
            ))
            connection.execute(text(
                "CREATE TABLE graph_rag_provider_credential (provider TEXT PRIMARY KEY, ciphertext TEXT)"
            ))
            connection.execute(text("INSERT INTO graph_rag_settings VALUES (1, 'openai', 'sealed-legacy-key')"))
            _migration_graphrag_provider_credentials(connection)
            _migration_graphrag_provider_credentials(connection)
            row = connection.execute(text("SELECT provider, ciphertext FROM graph_rag_provider_credential")).one()
            self.assertEqual(tuple(row), ("openai", "sealed-legacy-key"))
            self.assertIsNone(connection.execute(text("SELECT credential FROM graph_rag_settings")).scalar_one())

    def test_retention_migration_preserves_existing_policy(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE graph_rag_settings (id INTEGER PRIMARY KEY, retention_days INTEGER)"))
            connection.execute(text("INSERT INTO graph_rag_settings VALUES (1, 30)"))
            _migration_graphrag_scheduled_retention(connection)
            _migration_graphrag_scheduled_retention(connection)
            row = connection.execute(text("SELECT retention_days, scheduled_purge FROM graph_rag_settings")).one()
            self.assertEqual(tuple(row), (30, 0))

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler is required for PDF import")
    def test_pdf_upload_stores_extracted_text_for_review(self):
        message = b"BT /F1 12 Tf 10 30 Td (Ada researches materials.) Tj ET"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Resources "
            b"<< /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(message), message),
        ]
        pdf = bytearray(b"%PDF-1.4\n")
        offsets = []
        for number, obj in enumerate(objects, 1):
            offsets.append(len(pdf))
            pdf.extend(b"%d 0 obj\n%s\nendobj\n" % (number, obj))
        xref = len(pdf)
        pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
        for offset in offsets:
            pdf.extend(b"%010d 00000 n \n" % offset)
        pdf.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
        csrf = self.sign_in()
        invalid = self.client.post(self.url, data={
            "csrf": csrf, "action": "add", "file": (io.BytesIO(b"Not a PDF"), "bad.pdf"),
        })
        self.assertIn(b"Provide a valid PDF", invalid.data)
        uploaded = self.client.post(self.url, data={
            "csrf": csrf, "action": "add", "file": (io.BytesIO(pdf), "research.pdf"),
        })
        self.assertEqual(uploaded.status_code, 303)
        with self.app.app_context():
            source = db.session.get(builder.GraphRAGSource, 1)
            self.assertEqual((source.kind, source.name, source.content),
                             ("pdf", "research.pdf", "Ada researches materials."))
            with patch.object(builder, "complete", return_value='{"nodes":[{"id":"a","type":"Person","label":"Ada"}],"edges":[]}') as complete:
                self.assertEqual(builder.extract(builder.settings(), source)["nodes"][0]["label"], "Ada")
                self.assertEqual(complete.call_args.args[2]["document"], source.content)

    def test_csv_relationships_convert_to_a_reviewable_graph(self):
        token = self.sign_in()
        result = self.client.post(self.url, data={
            "csrf": token, "action": "add", "kind": "csv", "name": "Research team",
            "content": 'source,source_type,relationship,target,target_type\nAda,Person,WORKS_AT,"Lab, Inc.",Place',
        })
        self.assertEqual(result.status_code, 303)
        detail = result.headers["Location"]
        result = self.client.post(detail, data={
            "csrf": token, "action": "generate", "source_id": "1", "revision": "1",
        }, follow_redirects=True)
        self.assertIn(b"2 entities", result.data)
        self.assertIn(b"Lab, Inc.", result.data)

    def test_session_and_csrf_required(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.sign_in()
        self.assertEqual(self.client.post(self.url, data={"action": "add"}).status_code, 403)
        self.assertEqual(self.client.post(self.settings_url).status_code, 403)

    def test_encrypted_credential_and_discovery(self):
        token = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": token, "provider": "openai", "credential": "test-provider-secret",
            "model": "chat-model", "ontology": '{"entities":["Person"]}', "result_limit": "3",
        }).status_code, 303)
        with self.app.app_context():
            record = db.session.get(builder.GraphRAGSettings, 1)
            ciphertext = builder.provider_credential("openai").ciphertext
            self.assertNotIn("test-provider-secret", ciphertext)
            self.assertEqual(builder._cipher().decrypt(ciphertext.encode()), b"test-provider-secret")
            self.assertEqual(record.result_limit, 3)
        with patch.object(builder, "provider_request", return_value={"data": [{"id": "new-model"}]}):
            result = self.client.post(self.settings_url, data={"csrf": token, "action": "discover"})
        self.assertIn(b"new-model", result.data)
        self.assertNotIn(b"test-provider-secret", result.data)


    def test_text_extraction_validates_ontology_and_retention(self):
        token = self.sign_in()
        self.client.post(self.settings_url, data={
            "csrf": token, "provider": "openai", "model": "test-model",
            "ontology": '{"entities":["Person"]}', "retention_days": "1",
        })
        result = self.client.post(self.url, data={
            "csrf": token, "action": "add", "kind": "text", "name": "Team",
            "content": "Ada is a researcher.",
        })
        detail = result.headers["Location"]
        generate = {"csrf": token, "action": "generate", "source_id": "1", "revision": "1"}
        with patch.object(builder, "complete", return_value='{"nodes":[{"id":"a","label":"Ada","type":"Place"}],"edges":[]}'):
            self.assertIn(b"allowed entity types", self.client.post(detail, data=generate).data)
        with patch.object(builder, "complete", return_value='{"nodes":[{"id":"a","label":"Ada","type":"Person"}],"edges":[]}'):
            self.assertEqual(self.client.post(detail, data=generate).status_code, 303)
        with self.app.app_context():
            row = db.session.get(builder.GraphRAGSource, 1)
            row.created_at = datetime.now(timezone.utc) - timedelta(days=2)
            db.session.commit()
        self.assertNotIn(b"Graph preview", self.client.get(detail).data)
        response = self.client.post(self.settings_url, data={"csrf": token, "action": "purge"}, follow_redirects=True)
        self.assertIn(b"Deleted 1 expired sources.", response.data)
        with self.app.app_context():
            self.assertIsNone(db.session.get(builder.GraphRAGSource, 1))

    def test_groq_provider_uses_openai_compatible_endpoints_and_its_own_key(self):
        csrf = self.sign_in()
        self.assertEqual(self.client.post(self.settings_url, data={
            "csrf": csrf, "provider": "groq", "model": "openai/gpt-oss-20b", "credential": "groq-fixture-key",
        }).status_code, 303)
        with self.app.app_context(), patch.object(builder.requests, "Session") as session_class:
            request = session_class.return_value.__enter__.return_value.request
            response = request.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.side_effect = [[b'{"data":[{"id":"openai/gpt-oss-20b"}]}'],
                                                 [b'{"choices":[{"message":{"content":"ok"}}]}']]
            config = builder.settings()
            self.assertEqual(builder.discover_models(config), ["openai/gpt-oss-20b"])
            self.assertEqual(builder.complete(config, "x", {"q": 1}), "ok")
            self.assertEqual([c.args for c in request.call_args_list], [
                ("GET", "https://api.groq.com/openai/v1/models"),
                ("POST", "https://api.groq.com/openai/v1/chat/completions")])
            self.assertEqual(request.call_args.kwargs["headers"], {"Authorization": "Bearer groq-fixture-key"})

    def test_agents_submit_dedupe_remember_queue_and_search_through_one_engine(self):
        key = {"X-Dev-Key": "isolated"}
        base = "/api/v1/knowledge/builder"
        self.assertEqual(self.client.post(base + "/search", json={"query": "ada"}).status_code, 401)
        body = {"name": "notes", "kind": "text", "content": "Ada works at the Lab.", "generate": True}
        first = self.client.post(base + "/sources", json=body, headers=key)
        again = self.client.post(base + "/sources", json=body, headers=key)
        self.assertEqual((first.status_code, again.status_code), (201, 200))
        self.assertEqual(first.json["source_id"], again.json["source_id"])
        job = first.json["job"]
        self.assertEqual(job["state"], "queued")
        graph = {"nodes": [{"id": "a", "type": "Person", "label": "Ada"}, {"id": "l", "type": "Place", "label": "Lab"}],
                 "edges": [{"source": "a", "target": "l", "type": "WORKS_AT"}]}
        with patch.object(builder, "complete", return_value=json.dumps(graph)):
            from app.services import knowledge_engine as engine
            engine.run_job(self.app, job["id"])
        self.assertEqual(self.client.get(f"{base}/jobs/{job['id']}", headers=key).json["state"], "done")
        # nothing is retrievable before human approval
        self.assertEqual(self.client.post(base + "/search", json={"query": "ada"}, headers=key).json["evidence"], [])
        memory = self.client.post(base + "/memory", headers=key, json={"title": "lessons", "facts": [
            {"subject": "Grace", "subject_type": "Person", "relationship": "WORKS_AT", "object": "Lab", "object_type": "Place"}]})
        self.assertEqual(memory.status_code, 201)
        self.assertEqual(memory.json["state"], "review")
        token = self.sign_in()
        for source_id in (first.json["source_id"], memory.json["source_id"]):
            with self.app.app_context():
                revision = db.session.get(builder.GraphRAGSource, source_id).revision
            self.client.post(self.url, data={"csrf": token, "action": "approve", "source_id": source_id, "revision": revision})
        facts = self.client.post(base + "/search", json={"query": "lab"}, headers=key).json["evidence"]
        self.assertEqual({fact["source_id"] for fact in facts}, {first.json["source_id"], memory.json["source_id"]})
        self.assertEqual(self.client.get("/settings/knowledge/graphrag-jobs").json["jobs"][0]["state"], "done")

    def test_external_provider_never_receives_agent_submitted_text_without_the_operator(self):
        csrf = self.sign_in()
        self.client.post(self.settings_url, data={"csrf": csrf, "provider": "groq", "model": "m", "credential": "k"})
        key = {"X-Dev-Key": "isolated"}
        job = self.client.post("/api/v1/knowledge/builder/sources", headers=key, json={
            "name": "n", "kind": "text", "content": "secret program notes", "generate": True}).json["job"]
        from app.services import knowledge_engine as engine
        with patch.object(builder, "complete") as complete:
            engine.run_job(self.app, job["id"])
        complete.assert_not_called()
        failed = self.client.get(f"/api/v1/knowledge/builder/jobs/{job['id']}", headers=key).json
        self.assertEqual(failed["state"], "failed")
        self.assertIn("Awaiting operator", failed["message"])

    def test_search_is_bounded_and_skill_reader_cannot_leave_the_skills_folder(self):
        from app.services import knowledge_engine as engine
        evidence = [{"source_id": 1, "revision": 1, "name": "n", "fact": "x" * 5000} for _ in range(50)]
        capped = engine.bounded(evidence)
        self.assertTrue(all(len(item["fact"]) <= 240 for item in capped))
        self.assertLessEqual(sum(len(item["fact"]) for item in capped), 3000)
        root = Path(self.app.root_path).parent
        key = {"X-Dev-Key": "isolated"}
        for bad in ("..", "../../etc/passwd", "bb-huge/../../AGENTS", "UPPER", "a" * 200):
            self.assertRaises(ValueError, engine.skill_section, root, bad)
        self.assertEqual(self.client.get("/api/v1/knowledge/builder/skills/%2e%2e%2f%2e%2e", headers=key).status_code, 404)
        part = engine.skill_section(root, "bb-huge", 1, 400)
        self.assertLessEqual(len(part["text"]), 700)
        self.assertEqual(part["from_line"], 1)

    def test_program_context_resolves_canonical_concepts_from_the_published_manifest(self):
        from app.models import Asset, Endpoint, Finding, Program
        from app.services import knowledge_engine as engine
        key = {"X-Dev-Key": "isolated"}
        manifest = Path(self.app.config["UPLOAD_FOLDER"]) / "manifest.json"
        manifest.write_text(json.dumps([
            {"id": "ref-1", "path": "reference/x/ref-1.md", "attribution": "collection x", "concepts": ["technology:cloudflare", "vulnerability:open-redirect"],
             "entities": {"technology:cloudflare": {"label": "Cloudflare", "type": "Technology"}}},
            {"id": "ref-3", "path": "reference/x/ref-3.md", "attribution": "collection z", "concepts": ["vulnerability:xss"]},
            {"id": "knowledge-taxonomy", "path": "taxonomy/t.md", "attribution": "taxonomy", "concepts": ["vulnerability:xss", "cwe:cwe-79", "technology:cloudflare"],
             "relations": [["vulnerability:xss", "CLASSIFIED_AS", "cwe:cwe-79"]]}]))
        with self.app.app_context():
            program = Program(name="Acme", workspace_slug="acme")
            db.session.add(program)
            db.session.flush()
            asset = Asset(program_id=program.id, kind="domain", identifier="acme.test", technologies_json=json.dumps(["Cloudflare", "Nginx"]))
            db.session.add(asset)
            db.session.flush()
            db.session.add(Endpoint(asset_id=asset.id, path="/login?redirect=/home&id=7"))
            db.session.add(Finding(program_id=program.id, title="Reflected XSS", target="acme.test", cwe="CWE-79"))
            db.session.commit()
            program_id = program.id
        with patch.object(engine, "_manifest_path", return_value=manifest):
            links = self.client.get(f"/api/v1/knowledge/builder/context/{program_id}", headers=key).json["links"]
        by_relation = {(l["link"]["relation"], l["knowledge"]["concept"]): l for l in links}
        tech = by_relation[("REFERENCES_SHARED", "technology:cloudflare")]
        self.assertEqual((tech["link"]["assertion"], tech["link"]["review"]), ("inferred", "needs_review"))
        self.assertEqual(tech["knowledge"]["label"], "Cloudflare")
        self.assertEqual(tech["knowledge"]["documents"][0]["path"], "reference/x/ref-1.md")
        suggest = by_relation[("SUGGESTS_TESTING", "vulnerability:open-redirect")]
        self.assertEqual((suggest["program_entity"]["label"], suggest["link"]["assertion"]), ("redirect", "inferred"))
        cwe = by_relation[("REFERENCES_SHARED", "cwe:cwe-79")]
        self.assertEqual((cwe["program_entity"]["assertion"], cwe["link"]["review"]), ("human", "supported"))
        self.assertEqual([d["id"] for d in cwe["knowledge"]["documents"]], ["ref-3"])  # reached through the class; the taxonomy never counts
        self.assertNotIn("knowledge-taxonomy", [d["id"] for l in links for d in l["knowledge"]["documents"]])
        self.assertNotIn(("REFERENCES_SHARED", "technology:nginx"), by_relation)   # no approved knowledge: no invented link
        self.assertTrue(all("MATCH (c:KnowledgeConcept" in l["link"]["browse"] for l in links))
        with patch.object(engine, "_manifest_path", return_value=manifest.with_name("missing.json")):
            self.assertEqual(self.client.get(f"/api/v1/knowledge/builder/context/{program_id}", headers=key).json["links"], [])

    def post_json(self, url, token, payload):
        return self.client.post(url, json=payload, headers={"X-CSRF-Token": token})

    def test_upload_detects_formats_bulk_actions_jobs_cancel_and_retry(self):
        token = self.sign_in()
        graph = json.dumps({"nodes": [{"id": "a", "type": "Person", "label": "Ada"}], "edges": []})
        csv_text = "source,source_type,relationship,target,target_type\nAda,Person,WORKS_AT,Lab,Place\n"
        upload = self.client.post("/settings/knowledge/graphrag-upload", headers={"X-CSRF-Token": token}, data={
            "queue": "0", "files": [(io.BytesIO(graph.encode()), "g.json"), (io.BytesIO(csv_text.encode()), "r.csv"),
                                    (io.BytesIO(b"Ada works at the Lab."), "n.md"), (io.BytesIO(b"{not json"), "bad.json")]})
        kinds = {r["name"]: r.get("kind") for r in upload.json["results"]}
        self.assertEqual(kinds, {"g.json": "json", "r.csv": "csv", "n.md": "text", "bad.json": "text"})
        self.assertEqual(self.client.post("/settings/knowledge/graphrag-upload", data={}).status_code, 403)
        ids = [r["id"] for r in upload.json["results"]]
        bulk = "/settings/knowledge/graphrag-sources/bulk"
        generated = self.post_json(bulk, token, {"action": "generate", "ids": ids[:3]}).json
        self.assertEqual(len(generated["jobs"]), 3)
        from app.services import knowledge_engine as engine
        job = generated["jobs"][0]
        self.assertTrue(self.post_json(f"/settings/knowledge/graphrag-jobs/{job}/cancel", token, {}).json["ok"])
        with self.app.app_context():
            engine.run_job(self.app, job)  # a cancelled job must not run
            self.assertEqual(db.session.get(engine.GraphRAGJob, job).state, "cancelled")
        self.assertEqual(self.post_json(f"/settings/knowledge/graphrag-jobs/{job}/retry", token, {}).status_code, 200)
        self.assertEqual(self.post_json(f"/settings/knowledge/graphrag-jobs/{generated['jobs'][1]}/retry", token, {}).status_code, 400)
        done = self.post_json(bulk, token, {"action": "approve", "ids": ids}).json
        self.assertEqual((done["done"], sorted(done["skipped"])), ([], sorted(ids)))  # nothing awaits review yet
        listing = self.client.get("/settings/knowledge/graphrag-sources.json?status=new").json["sources"]
        self.assertTrue(all(row["state"] == "new" for row in listing))
        self.assertEqual(self.post_json(bulk, token, {"action": "delete", "ids": ids}).json["done"], ids)
        self.assertEqual(self.client.get("/settings/knowledge/graphrag-sources.json").json["sources"], [])

    def test_graph_json_merges_entities_and_url_connector_rejects_private_hosts(self):
        token = self.sign_in()
        for name, fact in (("one", "Okta"), ("two", "okta")):
            facts = [{"subject": fact, "subject_type": "Technology", "relationship": "USES", "object": name, "object_type": "Concept"}]
            memory = self.client.post("/api/v1/knowledge/builder/memory", headers={"X-Dev-Key": "isolated"}, json={"title": name, "facts": facts}).json
            with self.app.app_context():
                revision = db.session.get(builder.GraphRAGSource, memory["source_id"]).revision
            self.client.post(self.url, data={"csrf": token, "action": "approve", "source_id": memory["source_id"], "revision": revision})
        graph = self.client.get("/settings/knowledge/graphrag-graph.json").json
        okta = [n for n in graph["nodes"] if n["label"].lower() == "okta"]
        self.assertEqual((len(okta), len(okta[0]["sources"])), (1, 2))
        for url in ("http://127.0.0.1/", "http://localhost:5000/", "file:///etc/passwd", "http://169.254.169.254/latest/"):
            self.assertEqual(self.post_json("/settings/knowledge/graphrag-connect", token, {"type": "url", "url": url}).status_code, 400)

    def test_section_saves_change_only_their_fields_and_every_section_renders(self):
        token = self.sign_in()
        self.client.post(self.settings_url, data={"csrf": token, "provider": "groq", "model": "m1", "credential": "groq-fixture-key",
                                                  "retention_days": "9", "result_limit": "7", "search_source_limit": "800"})
        self.client.post(self.settings_url, data={"csrf": token, "section": "ontology", "ontology": '{"entities":["Person"]}'})
        with self.app.app_context():
            config = builder.settings()
            self.assertEqual((config.provider, config.model, config.retention_days, config.result_limit, config.search_source_limit),
                             ("groq", "m1", 9, 7, 800))
            self.assertEqual(config.ontology, {"entities": ["Person"]})
        self.client.post(self.settings_url, data={"csrf": token, "section": "providers", "action": "save_key", "provider": "openai",
                                                  "credential": "openai-fixture-key"})
        with self.app.app_context():
            self.assertEqual(builder.settings().provider, "groq")
            self.assertIsNotNone(builder.provider_credential("openai"))
        switched = self.client.post(self.settings_url, data={"csrf": token, "section": "providers", "provider": "openai"})
        self.assertEqual(switched.status_code, 303)
        with self.app.app_context():
            self.assertEqual(builder.settings().provider, "openai")
        for section in ("providers", "ingestion", "ontology", "enrichment", "retrieval", "storage", "access", "usage"):
            page = self.client.get(f"{self.settings_url}?section={section}")
            self.assertEqual(page.status_code, 200, section)
            self.assertIn(b"Providers", page.data)
        with patch.object(builder.requests, "Session") as session_class:
            request = session_class.return_value.__enter__.return_value.request
            response = request.return_value.__enter__.return_value
            response.status_code = 200
            response.iter_content.side_effect = [[b'{"data":[{"id":"gpt-x"}]}']]
            tested = self.post_json("/settings/knowledge/graphrag-provider/test", token, {"provider": "openai"}).json
        self.assertTrue(tested["ok"])
        self.assertEqual(self.client.get("/settings/knowledge/graphrag-models.json?provider=openai").json["models"], ["gpt-x"])

    def approve_memory(self, token, title, facts):
        memory = self.client.post("/api/v1/knowledge/builder/memory", headers={"X-Dev-Key": "isolated"},
                                  json={"title": title, "facts": facts}).json
        with self.app.app_context():
            revision = db.session.get(builder.GraphRAGSource, memory["source_id"]).revision
        self.client.post(self.url, data={"csrf": token, "action": "approve", "source_id": memory["source_id"], "revision": revision})
        return memory["source_id"]

    def test_canonical_identity_and_documents_for_approved_knowledge(self):
        from app.services import graphrag_canonical, knowledge_identity as identity
        self.assertEqual(identity.concept_id("Technology", "Okta SSO"), "technology:okta-sso")
        self.assertEqual(identity.concept_id("CWE", "CWE-79"), "cwe:cwe-79")
        self.assertIsNone(identity.concept_id("Person", "???"))
        self.assertIsNone(identity.concept_id("1bad", "x"))
        self.assertEqual(identity.relation_kind("is used by"), "IS_USED_BY")
        token = self.sign_in()
        facts = [{"subject": "Okta", "subject_type": "Technology", "relationship": "supports", "object": "SAML", "object_type": "Protocol"}]
        source_id = self.approve_memory(token, "sso", facts)
        pending = self.client.post("/api/v1/knowledge/builder/memory", headers={"X-Dev-Key": "isolated"}, json={
            "title": "unreviewed", "facts": [{"subject": "Secret", "relationship": "IS", "object": "Thing"}]}).json
        root = Path(self.app.root_path).parent
        database = Path(self.app.config["SQLALCHEMY_DATABASE_URI"].removeprefix("sqlite:///"))
        docs = graphrag_canonical.approved_documents(database, root)
        self.assertEqual([d["id"] for d in docs], [f"gr-{source_id}"])  # unreviewed knowledge is never published
        doc = docs[0]
        self.assertEqual(doc["concepts"], ["protocol:saml", "technology:okta"])
        self.assertEqual(doc["relations"], [["technology:okta", "SUPPORTS", "protocol:saml"]])
        self.assertEqual(doc["entities"]["technology:okta"], {"label": "Okta", "type": "Technology"})
        self.assertIn("Okta — supports → SAML", doc["text"])
        before = graphrag_canonical.fingerprint(docs)
        self.assertEqual(before, graphrag_canonical.fingerprint(graphrag_canonical.approved_documents(database, root)))
        with self.app.app_context():
            source = db.session.get(builder.GraphRAGSource, pending["source_id"])
            source.state = "approved"
            db.session.commit()
        self.assertNotEqual(before, graphrag_canonical.fingerprint(graphrag_canonical.approved_documents(database, root)))

    def test_skill_sources_publish_a_card_that_points_at_the_original_skill(self):
        from app.services import graphrag_canonical
        root = Path(self.app.root_path).parent
        graph = {"nodes": [{"id": "skill", "type": "Skill", "label": "bb-huge"}, {"id": "c1", "type": "Concept", "label": "workspace"}],
                 "edges": [{"source": "skill", "target": "c1", "type": "COVERS"}]}
        with self.app.app_context():
            db.session.add(builder.GraphRAGSource(name="skill:bb-huge", kind="json", content=json.dumps(graph), state="approved", graph=graph))
            db.session.add(builder.GraphRAGSource(name="skill:../../etc/passwd", kind="json", content=json.dumps(graph), state="approved", graph=graph))
            db.session.commit()
        database = Path(self.app.config["SQLALCHEMY_DATABASE_URI"].removeprefix("sqlite:///"))
        docs = graphrag_canonical.approved_documents(database, root)
        self.assertEqual(len(docs), 1)  # a name that is not a real skill file is never published
        doc = docs[0]
        self.assertIn("skill:bb-huge", doc["concepts"])
        self.assertFalse([c for c in doc["concepts"] if c.startswith("topic:")])  # no free-text topic words
        self.assertIn("Original: .opencode/skills/bb-huge/SKILL.md", doc["text"])
        original = (root / ".opencode/skills/bb-huge/SKILL.md").read_text()
        self.assertLess(len(doc["text"]), len(original) // 4)  # a pointer, not a second copy of the library
        self.assertIn("sha256:", doc["attribution"])

    def test_reference_cards_resolve_canonical_classes_and_stay_small(self):
        from app.services import knowledge_taxonomy as taxonomy, reference_cards
        self.assertEqual(taxonomy.resolve("classes", "SSRF"), "server-side-request-forgery")
        self.assertEqual(taxonomy.resolve("classes", "xss-injection"), "xss")
        self.assertEqual(taxonomy.resolve("technologies", "wordpress:7.1.5"), "wordpress")
        self.assertEqual(taxonomy.resolve("technologies", "Node.js"), "nodejs")
        self.assertEqual(taxonomy.cwe_concept("79"), "cwe:cwe-79")
        self.assertEqual(reference_cards.concepts_for("ssrf", "x"), ["vulnerability:server-side-request-forgery"])
        self.assertEqual(reference_cards.concepts_for(None, "Java RMI notes"), ["technology:java"])
        self.assertEqual(reference_cards.concepts_for("web-appsec", "General notes"), [])  # coarse buckets are not classes
        for tag, name, expected in (("identifier", "useragent", []), ("identifier", "catid", ["insecure-direct-object-references"]),
                                    ("search-input", "lang", []), ("search-input", "q", ["xss"]), ("file-path", "page", []),
                                    ("file-path", "filename", ["path-traversal"]), ("redirect", "return_url", ["open-redirect", "server-side-request-forgery"])):
            self.assertEqual(taxonomy.classes_for_parameter(tag, name), expected, (tag, name))  # loose heuristics do not become suggestions
        document = taxonomy.taxonomy_document()
        self.assertIn(["vulnerability:server-side-request-forgery", "CLASSIFIED_AS", "cwe:cwe-918"], document["relations"])
        self.assertEqual(document["entities"]["cwe:cwe-918"]["type"], "Weakness")

    def test_shared_snapshot_carries_validated_relations_and_entities(self):
        from app.services import knowledge
        base = Path(self.app.config["UPLOAD_FOLDER"])
        root, programs = base / "approved", base / "programs-x"
        (root / "builder").mkdir(parents=True)
        programs.mkdir()
        (root / "builder/gr-1.md").write_text("# Okta\nOkta supports SAML\n")
        entry = {"id": "gr-1", "path": "builder/gr-1.md", "concepts": ["protocol:saml", "technology:okta"], "attribution": "x",
                 "relations": [["technology:okta", "SUPPORTS", "protocol:saml"]],
                 "entities": {"technology:okta": {"label": "Okta", "type": "Technology"}}}
        manifest = base / "manifest.json"
        self.app.config.update(KNOWLEDGE_SHARED_ROOT=str(root), KNOWLEDGE_SHARED_MANIFEST=str(manifest),
                               KNOWLEDGE_SHARED_SNAPSHOT=str(base / "snapshot.json"), PROGRAMS_ROOT=str(programs))
        with self.app.app_context():
            manifest.write_text(json.dumps([entry]))
            knowledge.publish_shared()
            document = json.loads((base / "snapshot.json").read_text())["documents"]["gr-1"]
            self.assertEqual(document["relations"], [["technology:okta", "SUPPORTS", "protocol:saml"]])
            self.assertEqual(document["entities"]["technology:okta"]["label"], "Okta")
            for bad in ({"relations": [["technology:okta", "supports", "protocol:saml"]]},
                        {"relations": [["technology:okta", "SUPPORTS", "x:outside"]]},
                        {"entities": {"x:outside": {"label": "a", "type": "b"}}}):
                manifest.write_text(json.dumps([{**entry, **bad}]))
                self.assertRaises(ValueError, knowledge.publish_shared)
            manifest.write_text(json.dumps([{k: v for k, v in entry.items() if k not in {"relations", "entities"}}]))
            knowledge.publish_shared()
            plain = json.loads((base / "snapshot.json").read_text())["documents"]["gr-1"]
            self.assertNotIn("relations", plain)  # documents without them keep a byte-identical snapshot


if __name__ == "__main__":
    unittest.main()
