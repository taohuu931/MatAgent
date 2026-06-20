# MatAgent — LLM Client 测试
#

import base64
import json
import os
import tempfile
import pytest
from unittest import mock

from matagent.services.llm_client import LLMClient


class TestLLMClientInit:
    def test_strips_trailing_slash_from_url(self):
        client = LLMClient("https://api.openai.com/v1/", "key", "gpt-4o")
        assert client.base_url == "https://api.openai.com/v1"

    def test_preserves_url_without_slash(self):
        client = LLMClient("https://api.openai.com/v1", "key", "gpt-4o")
        assert client.base_url == "https://api.openai.com/v1"


class TestEncodeImage:
    def test_returns_base64_string(self):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(b"\x89PNG\x0d\x0a\x1a\x0a" + b"\x00" * 100)
            tmp = f.name
        try:
            result = LLMClient._encode_image(tmp)
            assert isinstance(result, str)
            # Verify it's valid base64
            decoded = base64.b64decode(result)
            assert len(decoded) > 0
        finally:
            os.unlink(tmp)

    def test_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            LLMClient._encode_image("/nonexistent/path.png")


class TestAnalyzeImage:
    def test_constructs_correct_url(self):
        client = LLMClient("https://api.openai.com/v1", "sk-test", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"result": "ok"}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="fakeb64"):
                client.analyze_image("fake.png", "You are an analyst")

            # Check URL
            called_url = mock_post.call_args[0][0]
            assert called_url == "https://api.openai.com/v1/chat/completions"

    def test_includes_authorization_header(self):
        client = LLMClient("https://api.example.com/v1", "sk-my-key", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"x": 1}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="b64data"):
                client.analyze_image("img.png", "system prompt")

            kwargs = mock_post.call_args[1]
            headers = kwargs["headers"]
            assert headers["Authorization"] == "Bearer sk-my-key"
            assert headers["Content-Type"] == "application/json"

    def test_payload_contains_system_message(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"result": "ok"}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="imgdata"):
                client.analyze_image("img.png", "Analyze this material")

            payload = mock_post.call_args[1]["json"]
            messages = payload["messages"]
            assert messages[0]["role"] == "system"
            assert messages[0]["content"] == "Analyze this material"
            assert messages[1]["role"] == "user"
            assert messages[1]["content"][0]["type"] == "image_url"

    def test_payload_includes_image_in_base64_data_uri(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"ok": true}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="QWERTY123"):
                client.analyze_image("img.png", "prompt")

            payload = mock_post.call_args[1]["json"]
            image_url = payload["messages"][1]["content"][0]["image_url"]
            assert image_url["url"].startswith("data:image/png;base64,")
            assert "QWERTY123" in image_url["url"]
            assert image_url["detail"] == "high"

    def test_includes_model_in_payload(self):
        client = LLMClient("https://api.example.com/v1", "key", "custom-model-v2")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"x": 1}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="d"):
                client.analyze_image("img.png", "p")

            payload = mock_post.call_args[1]["json"]
            assert payload["model"] == "custom-model-v2"

    def test_includes_response_schema_when_provided(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")
        schema = {"name": "test", "strict": True, "schema": {"type": "object"}}

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"x": 1}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="d"):
                client.analyze_image("img.png", "p", response_schema=schema)

            payload = mock_post.call_args[1]["json"]
            assert "response_format" in payload
            assert payload["response_format"]["type"] == "json_schema"

    def test_no_response_schema_when_none(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"x": 1}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="d"):
                client.analyze_image("img.png", "p")

            payload = mock_post.call_args[1]["json"]
            assert "response_format" not in payload

    def test_max_tokens_default(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"x": 1}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="d"):
                client.analyze_image("img.png", "p")

            payload = mock_post.call_args[1]["json"]
            assert payload["max_tokens"] == 2048

    def test_parses_json_response(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_resp = mock.Mock()
            mock_resp.json.return_value = {
                "choices": [{"message": {"content": '{"material_type": "metal", "score": 42}'}}]
            }
            mock_resp.raise_for_status.return_value = None
            mock_post.return_value = mock_resp

            with mock.patch.object(client, "_encode_image", return_value="d"):
                result = client.analyze_image("img.png", "p")

            assert result == {"material_type": "metal", "score": 42}

    def test_http_error_propagates(self):
        client = LLMClient("https://api.example.com/v1", "key", "gpt-4o")
        import requests

        with mock.patch("matagent.services.llm_client.requests.post") as mock_post:
            mock_post.side_effect = requests.exceptions.HTTPError("401 Unauthorized")

            with mock.patch.object(client, "_encode_image", return_value="d"):
                with pytest.raises(requests.exceptions.HTTPError, match="401"):
                    client.analyze_image("img.png", "p")
