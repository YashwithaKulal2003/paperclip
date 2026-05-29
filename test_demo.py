"""
test_demo.py — pytest suite for the IT Onboarding demo
=======================================================
Covers:
  • Unit tests for ticket parsing, tool determination, and email generation
  • Integration smoke test against a live (or mocked) Paperclip server
  • SonarQube-friendly: no code smells, explicit error handling, no magic numbers

Run with:
    pytest test_demo.py -v
    pytest test_demo.py -v --cov=run_demo --cov-report=term-missing
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# Ensure project root is on sys.path so run_demo can be imported
PROJECT_ROOT = Path(__file__).parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import run_demo  # noqa: E402  (import after sys.path tweak)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SAMPLE_TICKET = (PROJECT_ROOT / "new_hire_ticket.txt").read_text(encoding="utf-8")

SAMPLE_INFO: dict[str, Any] = {
    "name": "John Doe",
    "department": "Engineering",
    "role": "Senior Software Engineer",
    "start_date": "2026-06-02",
    "manager": "Jane Smith (jane.smith@acmecorp.com)",
    "location": "Remote – US East",
}


# ---------------------------------------------------------------------------
# 1. Ticket parsing
# ---------------------------------------------------------------------------

class TestParseTicket:
    """Verify that parse_ticket extracts all required fields."""

    def test_parses_name(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert info["name"] == "John Doe", "Name should be 'John Doe'"

    def test_parses_department(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert info["department"] == "Engineering"

    def test_parses_role(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert info["role"] == "Senior Software Engineer"

    def test_parses_start_date(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert info["start_date"] == "2026-06-02"

    def test_parses_manager(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert "Jane Smith" in info["manager"]

    def test_parses_location(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert "Remote" in info["location"]

    def test_unknown_field_returns_unknown(self) -> None:
        info = run_demo.parse_ticket("No relevant content here")
        assert info["name"] == "Unknown"

    def test_returns_dict(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        assert isinstance(info, dict)

    def test_all_keys_present(self) -> None:
        info = run_demo.parse_ticket(SAMPLE_TICKET)
        expected_keys = {"name", "department", "role", "start_date", "manager", "location"}
        assert expected_keys.issubset(info.keys())


# ---------------------------------------------------------------------------
# 2. Tool determination
# ---------------------------------------------------------------------------

class TestDetermineTools:
    """Verify department-specific tool resolution."""

    def test_engineering_returns_github(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        names = [t["name"] for t in tools]
        assert "GitHub Enterprise" in names

    def test_engineering_returns_aws(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        names = [t["name"] for t in tools]
        assert "AWS IAM" in names

    def test_engineering_returns_datadog(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        names = [t["name"] for t in tools]
        assert "Datadog" in names

    def test_engineering_returns_vpn(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        names = [t["name"] for t in tools]
        assert "VPN (Tailscale)" in names

    def test_unknown_department_returns_defaults(self) -> None:
        tools = run_demo.determine_tools("UnknownDept")
        assert len(tools) > 0, "Should return fallback tools for unknown departments"

    def test_each_tool_has_provisioning_steps(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        for tool in tools:
            assert len(tool["provisioning_steps"]) > 0, (
                f"Tool '{tool['name']}' has no provisioning steps"
            )

    def test_each_tool_has_access_level(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        for tool in tools:
            assert "access_level" in tool and tool["access_level"]

    def test_returns_list(self) -> None:
        tools = run_demo.determine_tools("Engineering")
        assert isinstance(tools, list)


# ---------------------------------------------------------------------------
# 3. Welcome email generation
# ---------------------------------------------------------------------------

class TestBuildWelcomeEmail:
    """Verify welcome email structure and personalisation."""

    def setup_method(self) -> None:
        self.tools = run_demo.determine_tools("Engineering")
        self.email = run_demo.build_welcome_email(SAMPLE_INFO, self.tools)

    def test_subject_contains_name(self) -> None:
        assert "John Doe" in self.email["subject"]

    def test_body_contains_name(self) -> None:
        assert "John Doe" in self.email["body"]

    def test_body_contains_department(self) -> None:
        assert "Engineering" in self.email["body"]

    def test_body_contains_role(self) -> None:
        assert "Senior Software Engineer" in self.email["body"]

    def test_body_contains_start_date(self) -> None:
        assert "2026-06-02" in self.email["body"]

    def test_body_contains_manager(self) -> None:
        assert "Jane Smith" in self.email["body"]

    def test_body_lists_tools(self) -> None:
        for tool in self.tools:
            assert tool["name"] in self.email["body"], (
                f"Welcome email should mention tool: {tool['name']}"
            )

    def test_returns_subject_and_body(self) -> None:
        assert "subject" in self.email
        assert "body" in self.email

    def test_body_is_non_empty(self) -> None:
        assert len(self.email["body"]) > 100  # noqa: PLR2004


# ---------------------------------------------------------------------------
# 4. Simulate agent (end-to-end unit test)
# ---------------------------------------------------------------------------

class TestSimulateAgent:
    """Verify the full agent simulation pipeline."""

    def setup_method(self) -> None:
        self.result = run_demo.simulate_agent(SAMPLE_TICKET)

    def test_result_has_employee_key(self) -> None:
        assert "employee" in self.result

    def test_result_has_tools_key(self) -> None:
        assert "tools" in self.result

    def test_result_has_equipment_key(self) -> None:
        assert "equipment" in self.result

    def test_result_has_welcome_email_key(self) -> None:
        assert "welcome_email" in self.result

    def test_result_is_json_serialisable(self) -> None:
        """Output must be valid JSON (for posting to Paperclip task comments)."""
        serialised = json.dumps(self.result)
        reloaded = json.loads(serialised)
        assert reloaded["employee"]["name"] == "John Doe"

    def test_equipment_is_list(self) -> None:
        assert isinstance(self.result["equipment"], list)
        assert len(self.result["equipment"]) > 0

    def test_tools_are_non_empty(self) -> None:
        assert len(self.result["tools"]) > 0


# ---------------------------------------------------------------------------
# 5. PaperclipClient integration smoke test (mocked)
# ---------------------------------------------------------------------------

class TestPaperclipClientMocked:
    """Smoke-test the client methods with mocked HTTP responses."""

    def _make_client(self) -> run_demo.PaperclipClient:
        return run_demo.PaperclipClient("http://localhost:3100")

    def _mock_response(
        self, json_data: Any, status_code: int = 200
    ) -> MagicMock:
        mock_resp = MagicMock()
        mock_resp.ok = status_code < 400
        mock_resp.status_code = status_code
        mock_resp.json.return_value = json_data
        mock_resp.text = json.dumps(json_data)
        return mock_resp

    def test_health_returns_dict(self) -> None:
        client = self._make_client()
        with patch.object(client.session, "get", return_value=self._mock_response({"status": "ok"})):
            result = client.health()
        assert result == {"status": "ok"}

    def test_list_companies_returns_list(self) -> None:
        client = self._make_client()
        with patch.object(
            client.session, "get", return_value=self._mock_response([{"id": "abc", "name": "Test"}])
        ):
            companies = client.list_companies()
        assert isinstance(companies, list)
        assert companies[0]["name"] == "Test"

    def test_create_company_posts_payload(self) -> None:
        client = self._make_client()
        expected = {"id": "cid-1", "name": "Demo Corp"}
        with patch.object(
            client.session, "post", return_value=self._mock_response(expected)
        ) as mock_post:
            company = client.create_company("Demo Corp", "A demo")
        assert company["id"] == "cid-1"
        mock_post.assert_called_once()

    def test_create_agent_posts_to_correct_url(self) -> None:
        client = self._make_client()
        expected_agent = {"id": "aid-1", "name": run_demo.AGENT_NAME}
        with patch.object(
            client.session, "post", return_value=self._mock_response(expected_agent)
        ) as mock_post:
            agent = client.create_agent("cid-1", {"name": run_demo.AGENT_NAME})
        assert agent["name"] == run_demo.AGENT_NAME
        call_url = mock_post.call_args[0][0]
        assert "companies/cid-1/agents" in call_url

    def test_create_issue_returns_issue(self) -> None:
        client = self._make_client()
        expected_issue = {"id": "iid-1", "title": "Onboard John Doe", "status": "todo"}
        with patch.object(
            client.session, "post", return_value=self._mock_response(expected_issue)
        ):
            issue = client.create_issue("cid-1", {"title": "Onboard John Doe"})
        assert issue["status"] == "todo"

    def test_patch_issue_sends_patch(self) -> None:
        client = self._make_client()
        with patch.object(
            client.session, "patch", return_value=self._mock_response({"id": "iid-1", "status": "done"})
        ) as mock_patch:
            result = client.patch_issue("iid-1", {"status": "done"})
        assert result["status"] == "done"
        mock_patch.assert_called_once()

    def test_add_comment_posts_body(self) -> None:
        client = self._make_client()
        with patch.object(
            client.session, "post", return_value=self._mock_response({"id": "cmt-1"})
        ) as mock_post:
            client.add_comment("iid-1", "Hello!")
        posted_json = mock_post.call_args[1]["json"]
        assert posted_json["body"] == "Hello!"

    def test_api_error_raises_runtime_error(self) -> None:
        client = self._make_client()
        with patch.object(
            client.session, "get", return_value=self._mock_response({"detail": "not found"}, 404)
        ):
            with pytest.raises(RuntimeError, match="API error 404"):
                client.health()


# ---------------------------------------------------------------------------
# 6. File and config integrity
# ---------------------------------------------------------------------------

class TestFileIntegrity:
    """Verify that required demo files exist and are non-empty."""

    def test_ticket_file_exists(self) -> None:
        assert run_demo.TICKET_FILE.exists(), (
            f"Ticket file missing: {run_demo.TICKET_FILE}"
        )

    def test_ticket_file_contains_john_doe(self) -> None:
        content = run_demo.TICKET_FILE.read_text(encoding="utf-8")
        assert "John Doe" in content

    def test_ticket_file_contains_engineering(self) -> None:
        content = run_demo.TICKET_FILE.read_text(encoding="utf-8")
        assert "Engineering" in content

    def test_agent_name_constant(self) -> None:
        assert run_demo.AGENT_NAME == "ITOnboardingAssistant"

    def test_system_prompt_non_empty(self) -> None:
        assert len(run_demo.AGENT_SYSTEM_PROMPT) > 50  # noqa: PLR2004


# ---------------------------------------------------------------------------
# 7. CLI argument parsing
# ---------------------------------------------------------------------------

class TestCLI:
    """Verify that the CLI entry point parses arguments without error."""

    def test_run_demo_exits_on_unreachable_server(self, capsys: pytest.CaptureFixture) -> None:
        """run_demo() should call sys.exit(1) when server is unreachable."""
        with pytest.raises(SystemExit) as exc_info:
            run_demo.run_demo("http://127.0.0.1:19999")  # guaranteed closed port
        assert exc_info.value.code == 1
