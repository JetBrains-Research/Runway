import json

from executor.models import ExecuteSnippetRequest, ExecuteSnippetResponse, ExecutionType


class TestExecuteSnippetRequest:
    def test_serialize_to_camel_case(self):
        request = ExecuteSnippetRequest(
            job_id="job-123",
            snippet="print('test')",
            timeout_ms=10000,
            stdin="input",
            execution_type=ExecutionType.UNSAFE,
            reply_to="test.reply",
        )

        json_data = request.model_dump_json(by_alias=True)
        parsed = json.loads(json_data)

        assert parsed["jobId"] == "job-123"
        assert parsed["snippet"] == "print('test')"
        assert parsed["timeoutMs"] == 10000
        assert parsed["stdin"] == "input"
        assert parsed["executionType"] == "unsafe"
        assert parsed["replyTo"] == "test.reply"

    def test_deserialize_from_camel_case(self):
        json_data = {
            "jobId": "job-456",
            "snippet": "print('hello')",
            "timeoutMs": 20000,
            "stdin": "test_input",
            "executionType": "safe",
            "replyTo": "reply.subject",
        }

        request = ExecuteSnippetRequest.model_validate(json_data)

        assert request.job_id == "job-456"
        assert request.snippet == "print('hello')"
        assert request.timeout_ms == 20000
        assert request.stdin == "test_input"
        assert request.execution_type == ExecutionType.SAFE
        assert request.reply_to == "reply.subject"

    def test_deserialize_from_snake_case(self):
        json_data = {
            "job_id": "job-789",
            "snippet": "x = 1",
            "timeout_ms": 5000,
            "stdin": None,
            "execution_type": "unsafe",
            "reply_to": None,
        }

        request = ExecuteSnippetRequest.model_validate(json_data)

        assert request.job_id == "job-789"
        assert request.snippet == "x = 1"
        assert request.timeout_ms == 5000
        assert request.stdin is None
        assert request.execution_type == ExecutionType.UNSAFE
        assert request.reply_to is None

    def test_default_values(self):
        request = ExecuteSnippetRequest(
            job_id="job-default",
            snippet="pass",
        )

        assert request.timeout_ms == 30000
        assert request.stdin is None
        assert request.execution_type == ExecutionType.SAFE
        assert request.reply_to is None

    def test_minimal_camel_case_json(self):
        json_data = {
            "jobId": "minimal-job",
            "snippet": "print(42)",
        }

        request = ExecuteSnippetRequest.model_validate(json_data)

        assert request.job_id == "minimal-job"
        assert request.snippet == "print(42)"
        assert request.timeout_ms == 30000
        assert request.stdin is None
        assert request.execution_type == ExecutionType.SAFE
        assert request.reply_to is None


class TestExecuteSnippetResponse:
    def test_serialize_to_camel_case(self):
        response = ExecuteSnippetResponse(
            exit_code=0,
            stdout="output text",
            stderr="error text",
        )

        json_data = response.model_dump_json(by_alias=True)
        parsed = json.loads(json_data)

        assert parsed["exitCode"] == 0
        assert parsed["stdout"] == "output text"
        assert parsed["stderr"] == "error text"

    def test_deserialize_from_camel_case(self):
        json_data = {
            "exitCode": 1,
            "stdout": "normal output",
            "stderr": "error output",
        }

        response = ExecuteSnippetResponse.model_validate(json_data)

        assert response.exit_code == 1
        assert response.stdout == "normal output"
        assert response.stderr == "error output"

    def test_deserialize_from_snake_case(self):
        json_data = {
            "exit_code": 127,
            "stdout": "stdout content",
            "stderr": "stderr content",
        }

        response = ExecuteSnippetResponse.model_validate(json_data)

        assert response.exit_code == 127
        assert response.stdout == "stdout content"
        assert response.stderr == "stderr content"

    def test_empty_output(self):
        response = ExecuteSnippetResponse(
            exit_code=0,
            stdout="",
            stderr="",
        )

        json_data = response.model_dump_json(by_alias=True)
        parsed = json.loads(json_data)

        assert parsed["exitCode"] == 0
        assert parsed["stdout"] == ""
        assert parsed["stderr"] == ""

    def test_multiline_output(self):
        response = ExecuteSnippetResponse(
            exit_code=0,
            stdout="line1\nline2\nline3\n",
            stderr="error1\nerror2\n",
        )

        json_data = response.model_dump_json(by_alias=True)
        parsed = json.loads(json_data)

        assert parsed["stdout"] == "line1\nline2\nline3\n"
        assert parsed["stderr"] == "error1\nerror2\n"

        response2 = ExecuteSnippetResponse.model_validate(parsed)
        assert response2.stdout == response.stdout
        assert response2.stderr == response.stderr


class TestCamelCaseConversion:
    def test_single_word(self):
        from executor.models import to_camel

        assert to_camel("word") == "word"

    def test_two_words(self):
        from executor.models import to_camel

        assert to_camel("job_id") == "jobId"

    def test_multiple_words(self):
        from executor.models import to_camel

        assert to_camel("timeout_ms") == "timeoutMs"
        assert to_camel("execution_type") == "executionType"
        assert to_camel("reply_to") == "replyTo"

    def test_consecutive_underscores(self):
        from executor.models import to_camel

        assert to_camel("exit__code") == "exitCode"

    def test_trailing_underscore(self):
        from executor.models import to_camel

        assert to_camel("field_") == "field"


class TestExecutionTypeEnum:
    def test_execution_type_valid_values(self):
        json_data = {
            "jobId": "test-job",
            "snippet": "print('test')",
            "executionType": "safe",
        }
        request = ExecuteSnippetRequest.model_validate(json_data)
        assert request.execution_type == ExecutionType.SAFE

        json_data["executionType"] = "unsafe"
        request = ExecuteSnippetRequest.model_validate(json_data)
        assert request.execution_type == ExecutionType.UNSAFE

    def test_execution_type_case_sensitive(self):
        """Test that execution type values are case-sensitive (must be lowercase)."""
        import pytest
        from pydantic import ValidationError

        json_data = {
            "jobId": "test-job",
            "snippet": "print('test')",
            "executionType": "SAFE",
        }
        with pytest.raises(ValidationError):
            ExecuteSnippetRequest.model_validate(json_data)

        json_data["executionType"] = "Unsafe"
        with pytest.raises(ValidationError):
            ExecuteSnippetRequest.model_validate(json_data)

    def test_execution_type_serialization(self):
        request = ExecuteSnippetRequest(
            job_id="test-job",
            snippet="print('test')",
            execution_type=ExecutionType.SAFE,
        )
        json_data = request.model_dump_json(by_alias=True)
        assert '"executionType":"safe"' in json_data

        request = ExecuteSnippetRequest(
            job_id="test-job",
            snippet="print('test')",
            execution_type=ExecutionType.UNSAFE,
        )
        json_data = request.model_dump_json(by_alias=True)
        assert '"executionType":"unsafe"' in json_data
