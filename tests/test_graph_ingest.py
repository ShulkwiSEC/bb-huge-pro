"""Pure tests (no DB) for the HTTP-pair parser, field resolution, path templating and endpoint canonicalisation."""

import json
import unittest

from app.models import Program
from app.services import graph_ontology as ont
from app.services.graph_ingest import (MAX_PAIR_BYTES, canonical_endpoint, endpoint_index, field_node, parse_http_pair,
                                       template_path)
from app.services.recon_graph import _Graph
from tests.kg_fixture import ACME_UUID, BEARER, OTP_CODE, confirm_pair, lookup_pair, pair_text


class FieldKeyTests(unittest.TestCase):
    def test_spellings_of_one_identifier_collapse_to_one_key(self):
        for name in ("userUuid", "user_uuid", "uuid", "GUID", "userUUID", "profile_uuid"):
            self.assertEqual(ont.field_key(name), ("uuid", "uuid"), name)

    def test_near_match_is_not_merged(self):
        self.assertEqual(ont.field_key("order_uuid"), ("order_uuid", "uuid"))
        self.assertEqual(ont.field_key("order_id"), ("order_id", "object_id"))

    def test_aliases_and_regex_classes(self):
        expected = {"user_name": ("username", "username"), "username": ("username", "username"),
                    "login": ("username", "username"), "e-mail": ("email", "email"), "user_email": ("email", "email"),
                    "accountId": ("account_id", "account_id"), "userId": ("user_id", "user_id"),
                    "code": ("code", "token"), "reset_token": ("reset_token", "token"),
                    "tenant_id": ("account_id", "account_id"), "msisdn": ("phone", "phone"),
                    "mobile_phone": ("mobile_phone", "phone")}
        for name, want in expected.items():
            self.assertEqual(ont.field_key(name), want, name)

    def test_unclassifiable_names_have_no_class(self):
        for name in ("id", "page", "q", "display_name", "new_password", "password", "", None, 5):
            self.assertIsNone(ont.field_key(name)[1], repr(name))

    def test_a_pasted_value_can_never_become_a_key(self):
        for name in ("uuid=3f2b8c1e", "x" * 65, "a/b", "token:abc"):
            self.assertIsNone(ont.field_key(name)[1], name)

    def test_value_shapes(self):
        shapes = [(ACME_UUID, "uuid"), ("a@b.co", "email"), ("eyJabc.def.ghi", "jwt"), ("42", "numeric"), (3, "numeric"),
                  ("deadbeefdeadbeef", "hex"), ("alice", "string")]
        for value, shape in shapes:
            self.assertEqual(ont.value_shape(value), shape, value)


class TemplatePathTests(unittest.TestCase):
    def test_identifier_segments_become_id(self):
        self.assertEqual(template_path(f"/users/123/orders/{ACME_UUID}"), "/users/{id}/orders/{id}")
        self.assertEqual(template_path("/f/deadbeefdeadbeef0123"), "/f/{id}")
        self.assertEqual(template_path("/reset/Ab12Cd34Ef56Gh78Ij90Kl12"), "/reset/{id}")

    def test_plain_paths_query_and_idempotence(self):
        self.assertEqual(template_path("/v2/profile/lookup?username=alice"), "/v2/profile/lookup")
        self.assertEqual(template_path(""), "/")
        self.assertEqual(template_path("/a/{id}/b/"), "/a/{id}/b/")
        self.assertEqual(template_path("/api/account-recover-confirm"), "/api/account-recover-confirm")


class ParserTests(unittest.TestCase):
    def test_lookup_exchange_fields(self):
        pair = parse_http_pair(lookup_pair())
        self.assertEqual((pair["method"], pair["host"], pair["path_template"], pair["query_names"], pair["status"]),
                         ("GET", "api.acme-demo.test", "/v2/profile/lookup", ["username"], 200))
        by_name = {f[1]: f for f in pair["response_fields"]}
        self.assertEqual(by_name["uuid"], ("$.uuid", "uuid", "uuid", False))
        self.assertTrue(by_name["username"][3])  # the response echoes the request's username
        self.assertEqual((pair["account"], pair["credentialed"], pair["occurred_at"]),
                         ("attacker", False, "2026-11-01T10:00:00Z"))
        self.assertNotIn(ACME_UUID, repr(pair))
        self.assertNotIn("alice", repr(pair))

    def test_deeply_nested_lists_do_not_overflow_the_walkers(self):
        # Regression: `[[[[...]]]]` (5000 deep) is valid JSON; the walkers did not count list-in-list
        # nesting as depth, raised RecursionError and aborted the whole rebuild. Now it parses to no fields.
        deep = "[" * 5000 + "]" * 5000
        for kwargs in ({"response_body_text": deep}, {"request_body_text": deep, "request_method": "POST"}):
            pair = parse_http_pair(pair_text(**{"request_method": "GET", "request_url": "https://api.acme-demo.test/deep",
                                                "response_status": 200, **kwargs}))
            self.assertEqual((pair["path_template"], pair["response_fields"]), ("/deep", []))

    def test_confirm_exchange_body_names_and_no_values(self):
        pair = parse_http_pair(confirm_pair())
        self.assertEqual((pair["method"], pair["body_kind"], pair["body_names"], pair["status"]),
                         ("POST", "json", ["uuid", "code", "new_password"], 400))
        self.assertEqual([f[3] for f in pair["response_fields"] if f[1] == "uuid"], [True])  # echoed body uuid
        for secret in (ACME_UUID, OTP_CODE, "Hunter2"):
            self.assertNotIn(secret, repr(pair))

    def test_no_response_section(self):
        pair = parse_http_pair(pair_text(request_method="GET", request_url="https://a.test/x?y=1"))
        self.assertEqual((pair["status"], pair["response_fields"], pair["query_names"]), (None, [], ["y"]))

    def test_html_response_has_no_fields(self):
        pair = parse_http_pair(pair_text(request_url="https://a.test/", response_status=200,
                                         response_body_text="<html><body>{\"uuid\": 1}</body></html>"))
        self.assertEqual((pair["status"], pair["response_fields"]), (200, []))

    def test_json_list_uses_first_element(self):
        body = json.dumps([{"uuid": ACME_UUID, "name": "a"}, {"other_field": "x"}])
        pair = parse_http_pair(pair_text(request_url="https://a.test/l", response_status=200, response_body_text=body))
        self.assertEqual([(f[0], f[1]) for f in pair["response_fields"]], [("$[0].uuid", "uuid"), ("$[0].name", "name")])

    def test_nested_paths_and_depth_limit(self):
        body = json.dumps({"data": {"user": {"profile": {"uuid": ACME_UUID, "deep": {"uuid2": "x"}}}}})
        pair = parse_http_pair(pair_text(request_url="https://a.test/n", response_status=200, response_body_text=body))
        self.assertEqual([f[0] for f in pair["response_fields"]], ["$.data.user.profile.uuid"])  # depth 4 kept, depth 5 dropped

    def test_data_keyed_map_never_reaches_the_stored_path(self):
        """A response map keyed by a username must render as `[*]`, not `$.users.bobsmith.uuid`."""
        body = json.dumps({"users": {"bobsmith": {"uuid": ACME_UUID}}, "by_id": {"12345": {"uuid": ACME_UUID}}})
        pair = parse_http_pair(pair_text(request_url="https://a.test/m", response_status=200, response_body_text=body))
        self.assertEqual([f[0] for f in pair["response_fields"]], ["$.users[*].uuid", "$.by_id[*].uuid"])
        self.assertNotIn("bobsmith", repr(pair))

    def test_small_numeric_code_is_not_a_leaked_token(self):
        """`{"code": 200}` is a status; a 6-digit `otp` is kept (that is a real leak candidate)."""
        body = json.dumps({"code": 200, "otp": 123456, "uuid": ACME_UUID})
        pair = parse_http_pair(pair_text(request_url="https://a.test/c", response_status=200, response_body_text=body))
        self.assertEqual([f[1] for f in pair["response_fields"]], ["otp", "uuid"])

    def test_oversized_text_is_rejected(self):
        self.assertIsNone(parse_http_pair(pair_text(request_url="https://a.test/", response_status=200,
                                                    response_body_text="x" * (MAX_PAIR_BYTES + 10))))

    def test_host_from_header_when_url_is_a_bare_path(self):
        pair = parse_http_pair(pair_text(request_url="/api/me?x=1", request_headers={"Host": "Api.Acme-Demo.test:8443"}))
        self.assertEqual((pair["host"], pair["path"]), ("api.acme-demo.test", "/api/me"))

    def test_no_host_at_all(self):
        self.assertIsNone(parse_http_pair(pair_text(request_url="/api/me"))["host"])

    def test_template_in_parsed_path(self):
        pair = parse_http_pair(pair_text(request_url=f"https://a.test/users/123/orders/{ACME_UUID}"))
        self.assertEqual(pair["path_template"], "/users/{id}/orders/{id}")

    def test_garbage_and_empty_do_not_raise(self):
        for junk in (None, "", "   \n", "\x00\x01\x02binary", "not an http message", b"bytes", "GET / HTTP/1.1\x00", 12):
            self.assertIsNone(parse_http_pair(junk), repr(junk))
        self.assertIsNone(parse_http_pair("�" * 50))

    def test_authorization_header_is_credentialed_and_never_echoed(self):
        pair = parse_http_pair(pair_text(request_url="https://a.test/me", request_headers={"Authorization": BEARER}))
        self.assertTrue(pair["credentialed"])
        for part in BEARER.split():
            self.assertNotIn(part, repr(pair))
        self.assertTrue(parse_http_pair(pair_text(request_url="https://a.test/me", request_headers={"Cookie": "a=b"}))["credentialed"])
        self.assertTrue(parse_http_pair(pair_text(request_url="https://a.test/me", auth_type="bearer"))["credentialed"])
        self.assertFalse(parse_http_pair(pair_text(request_url="https://a.test/me", auth_type="none"))["credentialed"])

    def test_form_body_is_named_as_form(self):
        pair = parse_http_pair(pair_text(request_method="POST", request_url="https://a.test/f",
                                         request_headers={"Content-Type": "application/x-www-form-urlencoded"},
                                         request_body_text="email=bob%40x.com&password=pw123"))
        self.assertEqual((pair["body_kind"], pair["body_names"]), ("form", ["email", "password"]))
        self.assertNotIn("pw123", repr(pair))

    def test_trailer_lookalike_inside_a_body_is_not_stripped_unless_blank_separated(self):
        pair = parse_http_pair(pair_text(request_method="POST", request_url="https://a.test/n", request_body_text='{"a":1}\nAccount: evil',
                                         account_label="real"))
        self.assertEqual(pair["account"], "real")

    def test_windows_line_endings(self):
        crlf = lookup_pair().replace("\n", "\r\n")
        self.assertEqual(parse_http_pair(crlf)["account"], "attacker")


def _graph(*db_endpoints):
    """In-memory graph with host nodes for the acme hosts and the given `(METHOD, host, path)` DB endpoint rows."""
    g = _Graph(Program(name="p", workspace_slug="p"))
    for host in ("api.acme-demo.test", "account.acme-demo.test"):
        g.host(host, "t")
    for method, host, path in db_endpoints:
        g.node(f"endpoint:{method} {host}{path}", "endpoint", f"{host}{path}", f"{method} {host}{path}", "observed", "portal")
    return g


class CanonicalEndpointTests(unittest.TestCase):
    def resolve(self, g, method, host, path):
        index = endpoint_index(g, {host})
        return canonical_endpoint(g, index, method, host, path, template_path(path))

    def test_exact_db_path_wins(self):
        g = _graph(("GET", "api.acme-demo.test", "/users/1"), ("GET", "api.acme-demo.test", "/users/2"))
        self.assertEqual(self.resolve(g, "GET", "api.acme-demo.test", "/users/2"), ("endpoint:GET api.acme-demo.test/users/2", False))

    def test_unique_template_match_reuses_the_db_row(self):
        g = _graph(("GET", "api.acme-demo.test", "/users/1"))
        self.assertEqual(self.resolve(g, "GET", "api.acme-demo.test", "/users/7"), ("endpoint:GET api.acme-demo.test/users/1", False))

    def test_ambiguous_template_creates_a_templated_node(self):
        g = _graph(("GET", "api.acme-demo.test", "/users/1"), ("GET", "api.acme-demo.test", "/users/2"))
        ref, created = self.resolve(g, "GET", "api.acme-demo.test", "/users/7")
        self.assertEqual((ref, created), ("endpoint:GET api.acme-demo.test/users/{id}", True))
        self.assertEqual(g.nodes[ref]["kind"], "endpoint")

    def test_other_method_or_host_never_matches(self):
        g = _graph(("GET", "api.acme-demo.test", "/users/1"))
        self.assertEqual(self.resolve(g, "POST", "api.acme-demo.test", "/users/1")[1], True)
        self.assertEqual(self.resolve(g, "GET", "account.acme-demo.test", "/users/1")[1], True)

    def test_second_pair_reuses_the_created_node(self):
        g = _graph()
        index = endpoint_index(g, {"api.acme-demo.test"})
        first = canonical_endpoint(g, index, "GET", "api.acme-demo.test", "/a/5", "/a/{id}")
        second = canonical_endpoint(g, index, "GET", "api.acme-demo.test", "/a/6", "/a/{id}")
        self.assertEqual((first[1], second), (True, (first[0], False)))

    def test_field_node_accumulates_raw_spellings_without_values(self):
        g = _graph()
        self.assertEqual(field_node(g, "userUuid", "t"), "data_field:uuid")
        field_node(g, "GUID", "t")
        field_node(g, "userUuid", "t")
        self.assertEqual(g.nodes["data_field:uuid"]["metadata"], {"semantic_class": "uuid", "names": ["userUuid", "GUID"]})
        self.assertIsNone(field_node(g, "display_name", "t"))
        self.assertNotIn("data_field:display_name", g.nodes)


if __name__ == "__main__":
    unittest.main()
