"""Exercise real botocore retry machinery with a network-blocked HTTP transport."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from botocore.awsrequest import AWSResponse
from botocore.exceptions import ReadTimeoutError

from src.behavior_pattern_mining.llm.client import (
    BedrockRequestError, LLMRuntimeConfig, bedrock_runtime_client_config, call_bedrock, call_llm,
)
from src.behavior_pattern_mining.llm.provenance import recorded_call


class Raw:
    def __init__(self, body):
        self.body = body
    def stream(self, *args, **kwargs):
        yield self.body
    def close(self):
        pass


def response(status, payload, code=None):
    headers = {"content-type": "application/json", "x-amzn-requestid": "fixture-request"}
    if code:
        headers["x-amzn-errortype"] = code
    return AWSResponse("https://fixture.invalid/", status, headers,
                       Raw(json.dumps(payload).encode()))


def ok():
    return response(200, {"output": {"message": {"role": "assistant", "content": [{"text": "[]"}]}},
                          "stopReason": "end_turn", "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}})


def error(status, code, message):
    return response(status, {"message": message, "__type": code}, code)


class BedrockSendBudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.release = {"payload": {"protocol": {"completion": {"application_attempt_limit": 2}}}}
        environment = {"BPM_ALLOW_EXTERNAL_API": "1", "BPM_GENERATION_RELEASE": "fixture-release",
                       "AWS_ACCESS_KEY_ID": "fake-key", "AWS_SECRET_ACCESS_KEY": "fake-secret",
                       "AWS_EC2_METADATA_DISABLED": "true", "AWS_CONFIG_FILE": "/dev/null",
                       "AWS_SHARED_CREDENTIALS_FILE": "/dev/null", "AWS_MAX_ATTEMPTS": "9",
                       "AWS_RETRY_MODE": "adaptive", "AWS_REGION": "us-east-2"}
        self.env = patch.dict(os.environ, environment, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        for name in ("connect", "connect_ex", "sendto"):
            guard = patch.object(socket.socket, name, side_effect=AssertionError("network blocked"))
            guard.start()
            self.addCleanup(guard.stop)
        dns = patch.object(socket, "getaddrinfo", side_effect=AssertionError("network blocked"))
        dns.start()
        self.addCleanup(dns.stop)
        release_patch = patch("src.behavior_pattern_mining.generation_release.active_release", return_value=self.release)
        release_patch.start()
        self.addCleanup(release_patch.stop)
        sleeper = patch("time.sleep", return_value=None)
        sleeper.start()
        self.addCleanup(sleeper.stop)

    def cfg(self, model="us.openai.gpt-5.6-sol"):
        return LLMRuntimeConfig(provider="bedrock", model_name=model, temperature=None,
                                region_name="us-east-2", max_tokens=8192)

    def run_request(self, config=None):
        return recorded_call(config or self.cfg(), "fixture prompt", self.root,
                             "run1_Morning_attempt1", call_llm)

    def records(self):
        folder = self.root / "requests"
        return [json.loads(p.read_text()) for p in sorted(folder.glob("*_response.json"))]

    def test_single_success_replay_and_durable_pending_recovery(self):
        with patch("botocore.httpsession.URLLib3Session.send", return_value=ok()) as send:
            self.assertEqual(self.run_request()[0], "[]")
            self.assertEqual(self.run_request()[0], "[]")
            self.assertEqual(send.call_count, 1)
            folder = self.root / "requests"
            request = json.loads((folder / "run1_Morning_attempt1.json").read_text())
            (folder / "run1_Morning.pending").write_text(json.dumps({"request": "run1_Morning_attempt1", "request_sha256": request["sha256"]}))
            self.assertEqual(self.run_request()[0], "[]")
            self.assertFalse((folder / "run1_Morning.pending").exists())
            self.assertEqual(send.call_count, 1)
        self.assertEqual([row["status"] for row in self.records()], ["response_received"])
        self.assertEqual(self.records()[0]["usage"]["provider_response"]["stopReason"], "end_turn")
        self.assertNotIn("ResponseMetadata", self.records()[0]["usage"]["provider_response"])

    def test_opus_reasoning_response_is_saved_and_replayed_without_resend(self):
        fixture = response(200, {"output": {"message": {"role": "assistant", "content": [
            {"reasoningContent": {"reasoningText": {"text": "fixture reasoning", "signature": "fixture"}}},
            {"text": "[]"}]}}, "stopReason": "end_turn",
            "usage": {"inputTokens": 3, "outputTokens": 5, "totalTokens": 8}})
        with patch("botocore.httpsession.URLLib3Session.send", return_value=fixture) as send:
            config = self.cfg("us.anthropic.claude-opus-5-5")
            self.assertEqual(self.run_request(config)[0], "[]")
            self.assertEqual(self.run_request(config)[0], "[]")
            self.assertEqual(send.call_count, 1)
            body = json.loads(send.call_args.args[0].body)
            self.assertEqual(body["inferenceConfig"], {"maxTokens": 8192})
            self.assertNotIn("additionalModelRequestFields", body)
        saved = self.records()[0]
        self.assertEqual(saved["raw_response"], "[]")
        self.assertIn("reasoningContent", saved["usage"]["provider_response"]["output"]["message"]["content"][0])
        self.assertEqual(saved["usage"]["provider_usage"]["outputTokens"], 5)

    def test_max_tokens_is_saved_but_never_replayed_as_complete_or_resent(self):
        from src.behavior_pattern_mining.llm.formal_generation import IncompleteGenerationResponse

        truncated = response(200, {"output": {"message": {"role": "assistant", "content": [{"text": "[]"}]}},
                                   "stopReason": "max_tokens",
                                   "usage": {"inputTokens": 1, "outputTokens": 8192, "totalTokens": 8193}})
        with patch("botocore.httpsession.URLLib3Session.send", return_value=truncated) as send:
            for _ in range(2):
                with self.assertRaisesRegex(IncompleteGenerationResponse, "output token limit"):
                    self.run_request()
            self.assertEqual(send.call_count, 1)
        saved = self.records()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["raw_response"], "[]")
        self.assertEqual(saved[0]["usage"]["stop_reason"], "max_tokens")
        self.assertFalse((self.root / "requests/run1_Morning.pending").exists())
        request = json.loads((self.root / "requests/run1_Morning_attempt1.json").read_text())
        pending = self.root / "requests/run1_Morning.pending"
        pending.write_text(json.dumps({"request": "run1_Morning_attempt1",
                                       "request_sha256": request["sha256"],
                                       "formal_release_sha256": self.release.get("sha256")}))
        with patch("botocore.httpsession.URLLib3Session.send") as send:
            with self.assertRaises(IncompleteGenerationResponse):
                self.run_request()
            send.assert_not_called()

    def test_non_text_response_is_persisted_without_resend(self):
        from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse

        fixture = response(200, {"output": {"message": {"role": "assistant", "content": [
            {"reasoningContent": {"reasoningText": {"text": "reasoning fixture"}}}]}},
            "stopReason": "end_turn", "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}})
        with patch("botocore.httpsession.URLLib3Session.send", return_value=fixture) as send:
            for _ in range(2):
                with self.assertRaises(InvalidGenerationResponse):
                    self.run_request()
            self.assertEqual(send.call_count, 1)
        saved = self.records()[0]
        self.assertEqual(saved["raw_response"], "")
        self.assertIn("reasoningContent", saved["usage"]["provider_response"]["output"]["message"]["content"][0])
        self.assertIn("validation_error", saved)
        self.assertEqual(saved["failure_class"], "no_text")

    def test_outer_fence_is_removed_without_changing_records_and_replayed(self):
        body = '  ```json\n[{"パターン名":"x","ADL系列ラベル":["Meal"],"解釈の根拠":"r","遷移のパターン":["状態1","状態2"]}]\n```  '
        fixture = response(200, {"output": {"message": {"role": "assistant", "content": [{"text": body}]}},
                               "stopReason": "end_turn", "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}})
        with patch("botocore.httpsession.URLLib3Session.send", return_value=fixture) as send:
            first = self.run_request()[0]
            second = self.run_request()[0]
            self.assertEqual(send.call_count, 1)
        self.assertEqual(json.loads(first), json.loads(second))
        saved = self.records()[0]
        self.assertEqual(saved["raw_response"], body)
        self.assertEqual(saved["processed_response"], first)
        self.assertEqual(saved["format_processing"]["operations"], ["trim_outer_whitespace", "remove_outer_markdown_fence"])

    def test_abnormal_stop_never_accepts_valid_empty_json(self):
        from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse
        for reason in ("guardrail_intervened", "content_filtered", "tool_use", "unknown_future_reason", None):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                payload = {"output": {"message": {"role": "assistant", "content": [{"text": "[]"}]}},
                           "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}}
                if reason is not None:
                    payload["stopReason"] = reason
                with patch("botocore.httpsession.URLLib3Session.send", return_value=response(200, payload)) as send:
                    with self.assertRaises(InvalidGenerationResponse):
                        self.run_request()
                    with self.assertRaises(InvalidGenerationResponse):
                        self.run_request()
                    self.assertEqual(send.call_count, 1)
                self.assertEqual(self.records()[0]["failure_class"], "provider_stop")

    def test_changed_saved_format_record_stops_without_resend(self):
        with patch("botocore.httpsession.URLLib3Session.send", return_value=ok()) as send:
            self.run_request()
            target = self.root / "requests/run1_Morning_attempt1_response.json"
            saved = json.loads(target.read_text())
            saved["format_processing"]["status"] = "rejected"
            target.write_text(json.dumps(saved))
            with self.assertRaisesRegex(ValueError, "processing record"):
                self.run_request()
            self.assertEqual(send.call_count, 1)

    def test_fable_routing_error_then_success_counts_both_http_sends(self):
        message = "data retention mode 'default' is not available for this model"
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=[error(400, "ValidationException", message), ok()]) as send:
            self.assertEqual(self.run_request(self.cfg("us.anthropic.claude-fable-5"))[0], "[]")
            self.assertEqual(send.call_count, 2)
        self.assertEqual([r["status"] for r in self.records()], ["service_error", "response_received"])

    def test_throttle_limit_persists_across_multiple_restarts(self):
        def throttle(*args, **kwargs):
            return error(429, "ThrottlingException", "rate exceeded")
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=throttle) as send:
            for _ in range(4):
                with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                    self.run_request()
            self.assertEqual(send.call_count, 2)
        self.assertEqual(len(self.records()), 2)
        self.assertTrue(all(r["retryable"] for r in self.records()))

    def test_restart_after_recorded_rejection_consumes_only_remaining_attempt(self):
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=[error(429, "ThrottlingException", "rate exceeded"), ok()]) as send:
            with patch("time.sleep", side_effect=KeyboardInterrupt()):
                with self.assertRaises(KeyboardInterrupt):
                    self.run_request()
            self.assertEqual(len(self.records()), 1)
            self.assertFalse((self.root / "requests/run1_Morning.pending").exists())
            self.assertEqual(self.run_request()[0], "[]")
            self.assertEqual(send.call_count, 2)
        self.assertEqual([row["attempt"] for row in self.records()], [1, 2])

    def test_timeout_leaves_pending_and_never_automatically_resends(self):
        timeout = ReadTimeoutError(endpoint_url="https://fixture.invalid", error="timeout")
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=timeout) as send:
            with self.assertRaises(BedrockRequestError):
                self.run_request()
            for _ in range(3):
                with self.assertRaisesRegex(RuntimeError, "unknown delivery"):
                    self.run_request()
            self.assertEqual(send.call_count, 1)
        self.assertTrue((self.root / "requests/run1_Morning.pending").exists())
        self.assertEqual(self.records(), [])

    def test_concurrent_requests_send_once(self):
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=lambda *a, **k: ok()) as send:
            with ThreadPoolExecutor(max_workers=4) as pool:
                self.assertEqual([item[0] for item in pool.map(lambda _: self.run_request(), range(4))], ["[]"] * 4)
            self.assertEqual(send.call_count, 1)
        self.assertEqual(len(self.records()), 1)

    def test_aws_environment_cannot_enable_sdk_retry(self):
        self.assertEqual(bedrock_runtime_client_config().retries, {"mode": "standard", "total_max_attempts": 1})
        with patch.dict(os.environ, {"BEDROCK_MAX_ATTEMPTS": "4"}):
            with self.assertRaisesRegex(RuntimeError, "must be 1"):
                bedrock_runtime_client_config()
        with patch("botocore.httpsession.URLLib3Session.send", side_effect=lambda *a, **k: error(503, "ServiceUnavailableException", "unavailable")) as send:
            with self.assertRaises(BedrockRequestError):
                self.run_request()
            self.assertEqual(send.call_count, 1)
        self.assertEqual(self.records()[0]["status"], "service_error")
        self.assertFalse(self.records()[0]["retryable"])

    def test_pre_send_interruption_before_pending_can_safely_restart(self):
        with patch("botocore.httpsession.URLLib3Session.send", return_value=ok()) as send:
            with patch("src.behavior_pattern_mining.llm.provenance.os.fsync", side_effect=OSError("before pending")):
                with self.assertRaisesRegex(OSError, "before pending"):
                    self.run_request()
            self.assertFalse((self.root / "requests/run1_Morning.pending").exists())
            send.assert_not_called()
            self.assertEqual(self.run_request()[0], "[]")
            self.assertEqual(send.call_count, 1)
        self.assertEqual(len(self.records()), 1)

    def test_invalid_sdk_configuration_is_recorded_as_pre_send(self):
        with patch.dict(os.environ, {"BEDROCK_MAX_ATTEMPTS": "3"}), \
             patch("botocore.httpsession.URLLib3Session.send") as send:
            with self.assertRaises(BedrockRequestError) as caught:
                self.run_request()
            self.assertEqual(caught.exception.delivery, "pre_send")
            send.assert_not_called()
        self.assertEqual(self.records()[0]["status"], "pre_send_failure")

    def test_interrupted_response_save_and_partial_response_fail_closed(self):
        with patch("botocore.httpsession.URLLib3Session.send", return_value=ok()) as send:
            with patch("src.behavior_pattern_mining.llm.provenance.os.replace", side_effect=OSError("disk interrupted")):
                with self.assertRaisesRegex(OSError, "disk interrupted"):
                    self.run_request()
            with self.assertRaisesRegex(RuntimeError, "unknown delivery"):
                self.run_request()
            self.assertEqual(send.call_count, 1)
        self.assertTrue((self.root / "requests/run1_Morning.pending").exists())

    def test_partial_persisted_response_never_causes_resend(self):
        with patch("botocore.httpsession.URLLib3Session.send", return_value=ok()) as send:
            self.run_request()
            (self.root / "requests/run1_Morning_attempt1_response.json").write_text('{"status":')
            with self.assertRaises(ValueError):
                self.run_request()
            self.assertEqual(send.call_count, 1)

    def test_processes_serialize_one_generation_contract(self):
        ctx = multiprocessing.get_context("fork")
        count_file = self.root / "http_attempts.txt"
        queue = ctx.Queue()
        def worker():
            def local_send(config, prompt):
                with count_file.open("a") as stream:
                    stream.write("sent\n")
                return "[]", "mock-http", {}, 0.1
            try:
                queue.put(recorded_call(self.cfg(), "fixture prompt", self.root,
                                        "run1_Morning_attempt1", local_send)[0])
            except BaseException as exc:
                queue.put(repr(exc))
        processes = [ctx.Process(target=worker) for _ in range(4)]
        for process in processes:
            process.start()
        for process in processes:
            process.join(15)
            self.assertEqual(process.exitcode, 0)
        self.assertEqual([queue.get(timeout=2) for _ in processes], ["[]"] * 4)
        self.assertEqual(count_file.read_text().splitlines(), ["sent"])
        self.assertEqual(len(self.records()), 1)

    def test_formal_release_refuses_gemini_before_sdk_import(self):
        from src.behavior_pattern_mining.llm.client import call_gemini
        with patch("src.behavior_pattern_mining.llm.client.importlib.import_module") as sdk:
            with self.assertRaisesRegex(RuntimeError, "only the configured Bedrock"):
                call_gemini("fake-key", "model", "prompt", 0.2)
            sdk.assert_not_called()

    def test_token_count_needs_separate_explicit_opt_in(self):
        from src.behavior_pattern_mining.llm.client import count_bedrock_input_tokens
        with patch("botocore.httpsession.URLLib3Session.send") as send:
            estimate = count_bedrock_input_tokens(model_name=self.cfg().model_name,
                                                  user_messages=["fixture"], region_name="us-east-2")
            self.assertFalse(estimate.exact)
            self.assertIn("disabled", estimate.warning)
            send.assert_not_called()

    def test_bedrock_without_formal_release_cannot_send(self):
        with patch.dict(os.environ, {"BPM_ALLOW_EXTERNAL_API": "1"}, clear=True), \
             patch("botocore.httpsession.URLLib3Session.send") as send:
            with self.assertRaisesRegex(BedrockRequestError, "formal release and persistent attempt recorder"):
                call_bedrock(model_name="us.openai.gpt-5.6-sol", user_message="fixture", temperature=None,
                             region_name="us-east-2", max_tokens=8192)
            send.assert_not_called()

    def test_disabled_permission_is_pre_send_and_direct_formal_call_is_blocked(self):
        with patch.dict(os.environ, {"BPM_ALLOW_EXTERNAL_API": "0"}):
            with patch("botocore.httpsession.URLLib3Session.send") as send:
                with self.assertRaises(BedrockRequestError):
                    self.run_request()
                send.assert_not_called()
        self.assertEqual(self.records()[0]["status"], "pre_send_failure")
        with self.assertRaisesRegex(RuntimeError, "non-retryable"):
            self.run_request()
        with self.assertRaisesRegex(BedrockRequestError, "persistent attempt recorder"):
            call_bedrock(model_name="us.openai.gpt-5.6-sol", user_message="fixture", temperature=None,
                         region_name="us-east-2", max_tokens=8192)


if __name__ == "__main__":
    unittest.main()
