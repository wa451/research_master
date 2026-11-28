from __future__ import annotations

import os
import socket
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from src.behavior_pattern_mining.config import get_config_value, load_config
from src.behavior_pattern_mining.llm import client as llm_client
from src.behavior_pattern_mining.llm.client import (
    bedrock_runtime_client_config,
    call_bedrock,
    call_llm,
    resolve_llm_runtime_config,
)


class LlmClientTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"BPM_ALLOW_EXTERNAL_API": "1", "BPM_GENERATION_RELEASE": "fixture"})
        env.start()
        self.addCleanup(env.stop)
        token = llm_client._recorded_bedrock_call.set(True)
        self.addCleanup(llm_client._recorded_bedrock_call.reset, token)
        for name in ("connect", "connect_ex", "sendto"):
            guard = patch.object(socket.socket, name, side_effect=AssertionError("network blocked"))
            guard.start()
            self.addCleanup(guard.stop)
        dns = patch.object(socket, "getaddrinfo", side_effect=AssertionError("network blocked"))
        dns.start()
        self.addCleanup(dns.stop)

    def test_external_clients_are_blocked_without_explicit_authorization(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "External API access is disabled"):
                llm_client.create_bedrock_runtime_client("us-east-2")
            with self.assertRaisesRegex(RuntimeError, "External API access is disabled"):
                llm_client.call_gemini("key", "model", "prompt", 0.2)

    def test_bedrock_runtime_client_config_defaults_are_long_and_bounded(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            config = bedrock_runtime_client_config()

        self.assertEqual(config.read_timeout, 600)
        self.assertEqual(config.connect_timeout, 60)
        self.assertEqual(config.retries, {"mode": "standard", "total_max_attempts": 1})

    def test_bedrock_runtime_client_config_allows_environment_overrides(self) -> None:
        with patch.dict(
            os.environ,
            {
                "BEDROCK_READ_TIMEOUT_SECONDS": "720",
                "BEDROCK_CONNECT_TIMEOUT_SECONDS": "45",
                "BEDROCK_RETRY_MODE": "standard",
                "BEDROCK_MAX_ATTEMPTS": "1",
            },
            clear=True,
        ):
            config = bedrock_runtime_client_config()

        self.assertEqual(config.read_timeout, 720)
        self.assertEqual(config.connect_timeout, 45)
        self.assertEqual(config.retries, {"mode": "standard", "total_max_attempts": 1})

    def test_bedrock_runtime_client_config_rejects_invalid_environment_values(self) -> None:
        for name, value in (
            ("BEDROCK_READ_TIMEOUT_SECONDS", "0"),
            ("BEDROCK_CONNECT_TIMEOUT_SECONDS", "many"),
            ("BEDROCK_MAX_ATTEMPTS", "-1"),
            ("BEDROCK_RETRY_MODE", "unbounded"),
        ):
            with self.subTest(name=name), patch.dict(os.environ, {name: value}, clear=True):
                with self.assertRaisesRegex(RuntimeError, name):
                    bedrock_runtime_client_config()

    def test_default_config_uses_bedrock_gpt_sol(self) -> None:
        config = load_config(Path(__file__).resolve().parents[1] / "configs" / "default.yaml")
        self.assertEqual(get_config_value(config, "llm.provider"), "bedrock")
        self.assertEqual(get_config_value(config, "llm.max_retries_per_run"), 2)
        self.assertEqual(
            get_config_value(config, "llm.bedrock.model_id"),
            "us.openai.gpt-5.6-sol",
        )

    def test_bedrock_settings_do_not_require_gemini_key(self) -> None:
        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "bedrock",
                "AWS_REGION": "us-east-2",
                "BEDROCK_MODEL_ID": "test.model-v1:0",
                "BEDROCK_MAX_TOKENS": "321",
                "BEDROCK_ESTIMATED_OUTPUT_TOKENS": "123",
            },
            clear=True,
        ):
            config = resolve_llm_runtime_config(
                default_provider="google_gemini",
                gemini_model_name="gemini-test",
                temperature=0.2,
                bedrock_region="us-west-2",
                bedrock_model_id="",
                bedrock_max_tokens=8192,
                bedrock_estimated_output_tokens=None,
            )

        self.assertEqual(config.provider, "bedrock")
        self.assertEqual(config.model_name, "test.model-v1:0")
        self.assertEqual(config.region_name, "us-east-2")
        self.assertEqual(config.max_tokens, 321)
        self.assertEqual(config.estimated_output_tokens, 123)
        self.assertIsNone(config.api_key)

    def test_gpt56_runtime_config_marks_temperature_as_not_sent(self) -> None:
        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "bedrock",
                "AWS_REGION": "us-east-2",
                "BEDROCK_MODEL_ID": "us.openai.gpt-5.6-sol",
            },
            clear=True,
        ):
            config = resolve_llm_runtime_config(
                default_provider="bedrock",
                gemini_model_name="gemini-test",
                temperature=0.2,
                bedrock_region="us-west-2",
                bedrock_model_id="",
                bedrock_max_tokens=8192,
                bedrock_estimated_output_tokens=None,
            )

        self.assertIsNone(config.temperature)

    def test_fable5_runtime_config_marks_temperature_as_not_sent(self) -> None:
        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "bedrock",
                "AWS_REGION": "us-east-2",
                "BEDROCK_MODEL_ID": "us.anthropic.claude-fable-5",
            },
            clear=True,
        ):
            config = resolve_llm_runtime_config(
                default_provider="bedrock",
                gemini_model_name="gemini-test",
                temperature=0.2,
                bedrock_region="us-west-2",
                bedrock_model_id="",
                bedrock_max_tokens=8192,
                bedrock_estimated_output_tokens=None,
            )

        self.assertIsNone(config.temperature)

    def test_existing_gemini_settings_remain_supported(self) -> None:
        with patch.dict(
            os.environ,
            {"LLM_PROVIDER": "google_gemini", "GEMINI_API_KEY": "test-key"},
            clear=True,
        ):
            config = resolve_llm_runtime_config(
                default_provider="google_gemini",
                gemini_model_name="gemini-test",
                temperature=0.2,
                bedrock_region="us-east-2",
                bedrock_model_id="",
                bedrock_max_tokens=8192,
                bedrock_estimated_output_tokens=None,
            )

        with patch(
            "src.behavior_pattern_mining.llm.client.call_gemini",
            return_value=("ok", "google-genai", {}, 0.1),
        ) as mocked:
            result = call_llm(config, "prompt")

        self.assertEqual(result[0], "ok")
        mocked.assert_called_once_with(
            api_key="test-key",
            model_name="gemini-test",
            user_message="prompt",
            temperature=0.2,
        )

    def test_bedrock_converse_response_uses_existing_text_and_usage_contract(self) -> None:
        bedrock_client = Mock()
        bedrock_client.converse.return_value = {
            "output": {
                "message": {
                    "content": [{"text": "first"}, {"text": "second"}],
                }
            },
            "usage": {
                "inputTokens": 10,
                "outputTokens": 4,
                "totalTokens": 14,
            },
        }
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client

        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            text, backend, usage, duration = call_bedrock(
                model_name="test.model-v1:0",
                user_message="prompt",
                temperature=0.2,
                region_name="us-east-2",
                max_tokens=512,
            )

        self.assertEqual(text, "first\nsecond")
        self.assertEqual(backend, "aws-bedrock-converse")
        self.assertEqual(
            {key: usage[key] for key in ("prompt_tokens", "response_tokens", "total_tokens")},
            {"prompt_tokens": 10, "response_tokens": 4, "total_tokens": 14},
        )
        self.assertEqual(usage["provider_usage"], {"inputTokens": 10, "outputTokens": 4, "totalTokens": 14})
        self.assertGreaterEqual(duration, 0.0)
        boto3_module.client.assert_called_once()
        client_args, client_kwargs = boto3_module.client.call_args
        self.assertEqual(client_args, ("bedrock-runtime",))
        self.assertEqual(client_kwargs["region_name"], "us-east-2")
        self.assertEqual(client_kwargs["config"].read_timeout, 600)
        self.assertEqual(client_kwargs["config"].connect_timeout, 60)
        self.assertEqual(
            client_kwargs["config"].retries,
            {"mode": "standard", "total_max_attempts": 1},
        )
        bedrock_client.converse.assert_called_once_with(
            modelId="test.model-v1:0",
            messages=[{"role": "user", "content": [{"text": "prompt"}]}],
            inferenceConfig={"maxTokens": 512, "temperature": 0.2},
        )

    def test_bedrock_gpt56_profile_omits_unsupported_temperature(self) -> None:
        bedrock_client = Mock()
        bedrock_client.converse.return_value = {
            "output": {"message": {"content": [{"text": "ok"}]}},
            "usage": {},
        }
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client

        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            call_bedrock(
                model_name="us.openai.gpt-5.6-sol",
                user_message="prompt",
                temperature=0.2,
                region_name="us-east-2",
                max_tokens=512,
            )

        bedrock_client.converse.assert_called_once_with(
            modelId="us.openai.gpt-5.6-sol",
            messages=[{"role": "user", "content": [{"text": "prompt"}]}],
            inferenceConfig={"maxTokens": 512},
        )

    def test_bedrock_fable5_profile_omits_unsupported_temperature(self) -> None:
        bedrock_client = Mock()
        bedrock_client.converse.return_value = {
            "output": {"message": {"content": [{"text": "ok"}]}},
            "usage": {},
        }
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client

        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            call_bedrock(
                model_name="us.anthropic.claude-fable-5",
                user_message="prompt",
                temperature=0.2,
                region_name="us-east-2",
                max_tokens=512,
            )

        bedrock_client.converse.assert_called_once_with(
            modelId="us.anthropic.claude-fable-5",
            messages=[{"role": "user", "content": [{"text": "prompt"}]}],
            inferenceConfig={"maxTokens": 512},
        )

    def test_bedrock_read_timeout_is_not_retried_above_the_sdk(self) -> None:
        timeout_error = type("ReadTimeoutError", (Exception,), {})("read timeout")
        bedrock_client = Mock()
        bedrock_client.converse.side_effect = timeout_error
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client
        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            with self.assertRaisesRegex(RuntimeError, "応答待ちがread timeout"):
                call_bedrock(
                    model_name="us.openai.gpt-5.6-sol",
                    user_message="prompt",
                    temperature=None,
                    region_name="us-east-2",
                    max_tokens=512,
                )

        # The configured standard Botocore retry owns transient transport
        # retries.  The adapter must not multiply it with another retry loop.
        self.assertEqual(bedrock_client.converse.call_count, 1)

    def test_fable_routing_error_is_exposed_for_persistent_retry(self) -> None:
        retention_error = type("ValidationException", (Exception,), {})(
            "data retention mode 'default' is not available for this model")
        retention_error.response = {"Error": {"Code": "ValidationException", "Message": str(retention_error)},
                                    "ResponseMetadata": {"HTTPStatusCode": 400}}
        bedrock_client = Mock()
        bedrock_client.converse.side_effect = retention_error
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client
        with patch("src.behavior_pattern_mining.llm.client.importlib.import_module", return_value=boto3_module):
            with self.assertRaises(llm_client.BedrockRequestError) as caught:
                call_bedrock(model_name="us.anthropic.claude-fable-5", user_message="prompt",
                             temperature=None, region_name="us-east-2", max_tokens=512)
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(bedrock_client.converse.call_count, 1)

    def test_non_fable_data_retention_rejection_is_not_retried(self) -> None:
        retention_error = type("ValidationException", (Exception,), {})(
            "data retention mode 'default' is not available for this model"
        )
        retention_error.response = {
            "Error": {"Code": "ValidationException", "Message": str(retention_error)}
        }
        bedrock_client = Mock()
        bedrock_client.converse.side_effect = retention_error
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client

        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            with self.assertRaisesRegex(RuntimeError, "data retention mode"):
                call_bedrock(
                    model_name="us.anthropic.claude-sonnet-4-6",
                    user_message="prompt",
                    temperature=0.2,
                    region_name="us-east-2",
                    max_tokens=512,
                )

        self.assertEqual(bedrock_client.converse.call_count, 1)

    def test_bedrock_missing_credentials_has_actionable_error(self) -> None:
        no_credentials_error = type("NoCredentialsError", (Exception,), {})
        bedrock_client = Mock()
        bedrock_client.converse.side_effect = no_credentials_error("missing")
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client

        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            with self.assertRaisesRegex(RuntimeError, "AWS認証情報"):
                call_bedrock(
                    model_name="test.model-v1:0",
                    user_message="prompt",
                    temperature=0.2,
                    region_name="us-east-2",
                    max_tokens=512,
                )

    def test_bedrock_rejects_unexpected_response_shape(self) -> None:
        bedrock_client = Mock()
        bedrock_client.converse.return_value = {"usage": {"totalTokens": 1}}
        boto3_module = Mock()
        boto3_module.client.return_value = bedrock_client

        with patch(
            "src.behavior_pattern_mining.llm.client.importlib.import_module",
            return_value=boto3_module,
        ):
            with self.assertRaisesRegex(RuntimeError, "output.message.content"):
                call_bedrock(
                    model_name="test.model-v1:0",
                    user_message="prompt",
                    temperature=0.2,
                    region_name="us-east-2",
                    max_tokens=512,
                )


if __name__ == "__main__":
    unittest.main()
