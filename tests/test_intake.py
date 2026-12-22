"""python -m unittest tests.test_intake（不调用外部模型）"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import first_llm_app
import first_llm_call
import structured_output_demo as intake


class TestIntake(unittest.TestCase):
    transcript = "用户：家里断网了\n坐席：光猫亮红灯吗？\n用户：没看过。"

    def test_first_call_has_no_future_turns(self):
        client = MagicMock()
        with redirect_stdout(io.StringIO()):
            first_llm_call.first_reply(self.transcript, client, "fake")
        complete = client.chat.completions.create
        complete.assert_called_once()
        self.assertEqual(complete.call_args.kwargs["messages"][1:],
                         [{"role": "user", "content": "家里断网了"}])

    def test_replay_uses_only_history_and_skips_empty_chunks(self):
        client = MagicMock()
        calls = []

        def stream(*, messages, **kwargs):
            calls.append(messages.copy())
            token = SimpleNamespace(delta=SimpleNamespace(content="草稿"))
            return [SimpleNamespace(choices=[]), SimpleNamespace(choices=[token])]

        client.chat.completions.create.side_effect = stream
        with redirect_stdout(io.StringIO()) as output:
            first_llm_app.replay(self.transcript, client, "fake")
        self.assertEqual(output.getvalue().count("草稿"), 2)
        self.assertEqual([len(messages) for messages in calls], [2, 4])
        self.assertEqual(calls[1][-2], {"role": "assistant", "content": "光猫亮红灯吗？"})

    def test_model_fields_require_declared_types_and_no_metadata(self):
        client = MagicMock()
        message = SimpleNamespace()
        client.chat.completions.create.return_value = [SimpleNamespace(choices=[SimpleNamespace(delta=message)])]
        data = dict(symptom="断网", red_light=None, wired_ok=None, evidence="家里断网了")
        message.content = json.dumps(data)
        self.assertEqual(intake.extract(self.transcript, client, "fake").model_dump(), data)
        for change in ({"source": "reference"}, {"red_light": "未知"}, {"symptom": "片区故障"}):
            message.content = json.dumps({**data, **change})
            with self.assertRaises(ValueError):
                intake.extract(self.transcript, client, "fake")

    def test_format_fallback_passes_schema_and_still_validates(self):
        client = MagicMock()
        complete = client.chat.completions.create
        error = intake.BadRequestError("unsupported json_schema", response=MagicMock(), body=None)
        invalid = [SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="{}"))])]
        complete.side_effect = [error, invalid]
        with self.assertRaises(ValueError), redirect_stdout(io.StringIO()):
            intake.extract(self.transcript, client, "fake")
        self.assertEqual(complete.call_args.kwargs["response_format"], {"type": "json_object"})
        self.assertIn("wired_ok", complete.call_args.kwargs["messages"][0]["content"])

    def test_offline_roundtrip_and_recheck_on_load(self):
        case_id = intake.DEFAULT_CASE
        with tempfile.TemporaryDirectory() as directory, patch.object(intake, "OUTPUT", Path(directory)):
            with (patch("sys.argv", ["intake", "--offline", "--save"]),
                  patch.object(intake, "OpenAI") as client, redirect_stdout(io.StringIO())):
                intake.main()
            client.assert_not_called()
            saved = intake.load_intake(case_id)
            self.assertEqual(saved, {**intake.reference_intake(case_id), "source": "reference"})

            path = Path(directory) / f"{case_id}.json"
            for change in ({"case_id": "OTHER"}, {"evidence": "虚构证据"}, {"evidence": ""}):
                path.write_text(json.dumps({**saved, **change}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    intake.load_intake(case_id)

    def test_agent_question_is_not_customer_evidence(self):
        case = {"case_id": "test", "transcript": self.transcript}
        record = intake.Intake(case_id="test", source="model", symptom="断网",
                               red_light=True, wired_ok=None, evidence="亮红灯")
        with self.assertRaises(ValueError):
            intake.validate(record, case)
