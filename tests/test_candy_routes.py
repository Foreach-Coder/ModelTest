import tempfile
import unittest
from unittest.mock import patch
from app import create_app
from common.connections.errors import (
    StructuredCompletionError,
    CompletionFailureDetails,
)


class CandyRoutesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(self.temp.name)
        self.client = self.app.test_client()
        self.connections = self.app.extensions["connections"]
        self.connection = self.connections.create(
            {
                "name": "test",
                "type": "api",
                "config": {
                    "base_url": "https://example.invalid",
                    "protocol": "chat_completions",
                    "api_key": "21",
                },
                "defaults": {"model": "test-model"},
            }
        )

        self.question = self.client.post("/modules/abilities/api/questions", json={"factory_id":"candy", "params":{}}).json

    def prepare(self, **kwargs):
        return self.client.post(
            "/modules/abilities/api/contexts",
            json={
                **({"connection_id": self.connection["id"]} if kwargs.get("mode","api")=="api" else {}),
                "question_id": self.question["question_id"],
                **kwargs,
            },
        )

    def probe(self, context_id, **kwargs):
        return self.client.post(
            "/modules/abilities/api/probe",
            json={
                "context_id": context_id,
                "question_id": self.question["question_id"],
                "round": 1,
                **kwargs,
            },
        )

    def test_registered_question_and_page(self):
        self.assertEqual(self.client.get("/modules/abilities/").status_code, 200)
        data = self.client.post("/modules/abilities/api/questions", json={"factory_id":"candy", "params":{}}).json
        self.assertEqual(set(data), {"question_id", "factory_id", "version", "title", "prompt", "parameters"})
        self.assertNotIn("21", data["prompt"])

    def test_snapshot_grades_before_redaction_and_uses_one_call(self):
        prepared = self.prepare()
        self.assertEqual(prepared.status_code, 200)
        self.assertNotIn("api_key", str(prepared.json))
        key = prepared.json["context_id"]
        self.connections.delete(self.connection["id"])
        seen = []

        def complete(snapshot, prompt, **kwargs):
            seen.append((snapshot, prompt, kwargs))
            return {
                "text": "过程\n<final-answer>21</final-answer>",
                "usage": {"output_tokens": 0},
            }

        with patch.object(self.connections, "complete", side_effect=complete):
            result = self.probe(key).json
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0].config["api_key"], "21")
        self.assertEqual(seen[0][2]["timeout"], 600)
        self.assertNotIn("cancel_event", seen[0][2])
        self.assertEqual(result["status"], "correct")
        self.assertNotIn("21", result["answer"])
        self.assertIn("\n", result["answer"])
        self.assertEqual(result["tps"], 0)

    def test_failed_partial_answer_is_not_graded(self):
        key = self.prepare().json["context_id"]
        failure = StructuredCompletionError(
            "failed 21",
            details=CompletionFailureDetails(
                text="<final-answer>21</final-answer>", usage={"output_tokens": 3}
            ),
        )
        with patch.object(self.connections, "complete", side_effect=failure):
            result = self.probe(key)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["status"], "error")
        self.assertIsNone(result.json["final_answer"])
        self.assertIsNone(result.json["tps"])
        self.assertEqual(result.json["usage"]["output_tokens"], 3)
        self.assertNotIn("21", result.json["error"])

    def test_invalid_parameters_and_question_never_call(self):
        for values in [
            {"rounds": 0},
            {"rounds": 51},
            {"rounds": True},
            {"timeout": 29},
            {"temperature": float("inf")},
            {"prompt": "custom"},
            {"mode": "invalid"},
            {"model": ""},
        ]:
            with self.subTest(values=values):
                self.assertEqual(self.prepare(**values).status_code, 400)
        self.assertEqual(self.prepare(question_id="old").status_code, 410)
        key = self.prepare().json["context_id"]
        with patch.object(self.connections, "complete") as call:
            self.assertEqual(self.probe(key, question_id="old").status_code, 409)
            self.assertEqual(self.probe(key, round=0).status_code, 400)
            self.client.delete("/modules/abilities/api/contexts/" + key)
            self.assertEqual(self.probe(key).status_code, 410)
            call.assert_not_called()

    def test_protocol_and_messages_reasoning(self):
        self.connections.update(
            self.connection["id"], {"config": {"protocol": "responses"}}
        )
        self.assertEqual(self.prepare().status_code, 400)
        self.connections.update(
            self.connection["id"],
            {
                "config": {"protocol": "messages"},
                "defaults": {"reasoning_effort": "high"},
            },
        )
        key = self.prepare().json["context_id"]
        with patch.object(
            self.connections,
            "complete",
            return_value={"text": "无法回答", "usage": None},
        ) as call:
            self.assertEqual(self.probe(key).json["status"], "ungraded")
            self.assertEqual(call.call_args.kwargs["reasoning_effort"], "")

    def test_cli_options_and_dsh_does_not_require_credentials(self):
        for kind in ["codex", "dsh"]:
            connection={'id':'','defaults':{'model':'test'} if kind=='codex' else {}}
            from common.connections.service import ConnectionSnapshot, freeze

            snapshot = ConnectionSnapshot(
                connection["id"],
                kind,
                kind,
                freeze({"desktop_model": {"model": "desktop"}}),
                freeze(connection["defaults"]),
            )
            with (
                patch.object(self.connections, "resolve_local", return_value=snapshot),
                patch.object(
                    self.connections,
                    "inspect",
                    return_value={"available": True, "credentials_present": False},
                ),
            ):
                key = (
                    self.prepare(
                        mode=kind, path="",
                        use_user_config=True if kind == "codex" else False,
                    ).json["context_id"]
                    if kind == "codex"
                    else self.prepare(mode=kind,path="").json["context_id"]
                )
            with patch.object(
                self.connections,
                "complete",
                return_value={"text": "<final-answer>20</final-answer>", "usage": None},
            ) as call:
                self.assertEqual(self.probe(key).json["status"], "incorrect")
                options = call.call_args.kwargs["options"]
                self.assertNotIn("reject_tool_events", options)
                if kind == "codex":
                    self.assertFalse(options["ignore_user_config"])
                    self.assertTrue(options["ephemeral"])
                    self.assertEqual(call.call_args.kwargs["reasoning_effort"], "low")
                else:
                    self.assertNotIn("ignore_user_config", options)
                    self.assertTrue(options["disable_tools"])

    def test_preferences_corruption_preserved_and_no_secrets(self):
        path = self.app.extensions["config_store"].path("modules/abilities/config.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{broken", encoding="utf-8")
        self.assertEqual(
            self.client.get("/modules/abilities/api/preferences").status_code, 400
        )
        self.assertEqual(
            self.client.put(
                "/modules/abilities/api/preferences",
                json={"schema_version": 1, "selected_factory": "candy", "factory_options": {}, "selected_mode": "api", "modes": {}},
            ).status_code,
            400,
        )
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")

    def test_preferences_overrides_are_applied_without_copying_defaults(self):
        prefs = {
            "schema_version": 1, "selected_factory": "candy", "factory_options": {},
            "selected_mode": "api",
            "modes": {
                "api": {
                    "connection_id": self.connection["id"],
                    "rounds": 2,
                    "timeout": 60,
                    "temperature": 0,
                }
            },
        }
        self.assertEqual(
            self.client.put("/modules/abilities/api/preferences", json=prefs).status_code,
            200,
        )
        self.assertNotIn(
            "model",
            self.client.get("/modules/abilities/api/preferences").json["modes"]["api"],
        )
        key = self.prepare().json["context_id"]
        with patch.object(
            self.connections, "complete", return_value={"text": "ok", "usage": None}
        ) as call:
            self.probe(key)
            self.assertEqual(call.call_args.kwargs["timeout"], 60)
            self.assertEqual(call.call_args.kwargs["temperature"], 0)

    def test_expiration_and_active_release(self):
        key = self.prepare().json["context_id"]
        contexts = self.app.extensions["abilities"].contexts
        with contexts.use(key) as item:
            item["touched"] -= 2200
            contexts.clean()
            self.assertIn(key, contexts.items)
            contexts.release(key)
            self.assertEqual(item["snapshot"].id, self.connection["id"])
        self.assertEqual(self.probe(key).status_code, 410)
        key = self.prepare().json["context_id"]
        contexts.items[key]["touched"] -= 2200
        self.assertEqual(self.probe(key).status_code, 410)

    def test_preserves_answer_whitespace_while_masking_multiline_key(self):
        self.connections.update(
            self.connection["id"], {"config": {"api_key": "private\nkey"}}
        )
        key = self.prepare().json["context_id"]
        text = "  第一行\n\t第二行 private\nkey\n<final-answer>21</final-answer>\n"
        with patch.object(
            self.connections, "complete", return_value={"text": text, "usage": None}
        ):
            result = self.probe(key).json
        self.assertEqual(
            result["answer"],
            "  第一行\n\t第二行 [REDACTED]\n<final-answer>21</final-answer>\n",
        )
        self.assertEqual(result["status"], "correct")

    def test_bad_mode_and_repeated_round_are_rejected(self):
        self.assertEqual(self.prepare(mode=[]).status_code, 400)
        key = self.prepare().json["context_id"]
        with patch.object(
            self.connections, "complete", return_value={"text": "ok", "usage": None}
        ) as call:
            self.assertEqual(self.probe(key).status_code, 200)
            self.assertEqual(self.probe(key).status_code, 400)
            self.assertEqual(call.call_count, 1)

    def test_empty_completion_keeps_reported_usage(self):
        key = self.prepare().json["context_id"]
        with patch.object(
            self.connections,
            "complete",
            return_value={"text": "", "usage": {"output_tokens": 0}},
        ):
            result = self.probe(key).json
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["usage"], {"output_tokens": 0})
        self.assertIsNone(result["tps"])
