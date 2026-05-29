"""
Paperclip Platform — IT Onboarding & Access Provisioning Demo
=============================================================
This script demonstrates the Paperclip control-plane loop by:
  1. Bootstrapping a demo company
  2. Registering an ITOnboardingAssistant agent
  3. Creating an onboarding task derived from new_hire_ticket.txt
  4. Simulating the agent processing the ticket (structured JSON output + welcome email)
  5. Closing the task and printing a rich summary

Usage:
    python run_demo.py [--base-url http://localhost:3100]

Requirements:
    pip install requests rich
"""

import argparse
import json
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

try:
    import requests
    from rich import print as rprint
    from rich.console import Console
    from rich.panel import Panel
    from rich.rule import Rule
    from rich.syntax import Syntax
    from rich.table import Table
except ImportError as exc:
    print(f"[ERROR] Missing dependency: {exc}")
    print("Run: pip install requests rich")
    sys.exit(1)

console = Console()

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

TICKET_FILE = Path(__file__).parent / "new_hire_ticket.txt"
AGENT_NAME = "ITOnboardingAssistant"
COMPANY_NAME = "ACME Corp (Demo)"

AGENT_SYSTEM_PROMPT = textwrap.dedent("""
    You are ITOnboardingAssistant, an expert IT automation agent embedded in
    the Paperclip control plane at ACME Corp.

    When you receive an onboarding ticket your job is to:
    1. Parse the ticket to extract: name, department, role, start date, manager,
       location, access requirements, and equipment.
    2. Determine department-specific tooling:
       - Engineering  → GitHub Enterprise, AWS IAM, Datadog, Jira, Slack, VPN
       - Marketing    → HubSpot, Google Analytics, Figma, Slack
       - Finance      → QuickBooks, Sage, Google Workspace, Slack
       - Sales        → Salesforce, LinkedIn Sales Nav, Slack
    3. Emit a structured JSON provisioning payload (see schema below).
    4. Draft a personalised plain-text welcome email addressed to the new hire.

    Output JSON schema:
    {
      "employee": { "name": str, "department": str, "role": str, "start_date": str },
      "tools": [{ "name": str, "access_level": str, "provisioning_steps": [str] }],
      "equipment": [str],
      "welcome_email": { "subject": str, "body": str }
    }
""").strip()


# ---------------------------------------------------------------------------
# Paperclip API helpers
# ---------------------------------------------------------------------------

class PaperclipClient:
    """Minimal HTTP wrapper for the Paperclip REST API."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})

    def _url(self, path: str) -> str:
        return f"{self.base_url}/api{path}"

    def _raise(self, resp: requests.Response) -> None:
        if not resp.ok:
            raise RuntimeError(
                f"API error {resp.status_code}: {resp.text[:400]}"
            )

    def health(self) -> dict[str, Any]:
        resp = self.session.get(self._url("/health"), timeout=10)
        self._raise(resp)
        return resp.json()

    def list_companies(self) -> list[dict[str, Any]]:
        resp = self.session.get(self._url("/companies"), timeout=10)
        self._raise(resp)
        return resp.json()

    def create_company(self, name: str, description: str) -> dict[str, Any]:
        payload = {
            "name": name,
            "description": description,
            "issuePrefix": "ONB",
        }
        resp = self.session.post(self._url("/companies"), json=payload, timeout=10)
        self._raise(resp)
        return resp.json()

    def create_agent(self, company_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self.session.post(
            self._url(f"/companies/{company_id}/agents"),
            json=payload,
            timeout=10,
        )
        self._raise(resp)
        return resp.json()

    def patch_agent(self, agent_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self.session.patch(
            self._url(f"/agents/{agent_id}"),
            json=payload,
            timeout=10,
        )
        self._raise(resp)
        return resp.json()

    def list_agents(self, company_id: str) -> list[dict[str, Any]]:
        resp = self.session.get(
            self._url(f"/companies/{company_id}/agents"), timeout=10
        )
        self._raise(resp)
        return resp.json()

    def create_issue(self, company_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self.session.post(
            self._url(f"/companies/{company_id}/issues"),
            json=payload,
            timeout=10,
        )
        self._raise(resp)
        return resp.json()

    def patch_issue(self, issue_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        resp = self.session.patch(
            self._url(f"/issues/{issue_id}"),
            json=payload,
            timeout=10,
        )
        self._raise(resp)
        return resp.json()

    def add_comment(self, issue_id: str, body: str) -> dict[str, Any]:
        resp = self.session.post(
            self._url(f"/issues/{issue_id}/comments"),
            json={"body": body},
            timeout=10,
        )
        self._raise(resp)
        return resp.json()

    def get_dashboard(self, company_id: str) -> dict[str, Any]:
        resp = self.session.get(
            self._url(f"/companies/{company_id}/dashboard"), timeout=10
        )
        self._raise(resp)
        return resp.json()

    def list_issues(self, company_id: str, assignee_agent_id: str = None) -> list[dict[str, Any]]:
        path = f"/companies/{company_id}/issues"
        params = {}
        if assignee_agent_id:
            params["assigneeAgentId"] = assignee_agent_id
        resp = self.session.get(self._url(path), params=params, timeout=10)
        self._raise(resp)
        return resp.json()


# ---------------------------------------------------------------------------
# Agent logic (simulated — in production this runs inside the adapter process)
# ---------------------------------------------------------------------------

def parse_ticket(ticket_text: str) -> dict[str, Any]:
    """Extract structured fields from the raw ticket text."""
    lines = ticket_text.splitlines()

    def find(keyword: str) -> str:
        for line in lines:
            if keyword.lower() in line.lower() and ":" in line:
                return line.split(":", 1)[1].strip()
        return "Unknown"

    return {
        "name": find("Full Name"),
        "department": find("Department"),
        "role": find("Role"),
        "start_date": find("Start Date"),
        "manager": find("Manager"),
        "location": find("Location"),
    }


def determine_tools(department: str) -> list[dict[str, Any]]:
    """Return department-specific tooling with provisioning steps."""
    catalog: dict[str, list[dict[str, Any]]] = {
        "Engineering": [
            {
                "name": "GitHub Enterprise",
                "access_level": "member – acmecorp-engineering org",
                "provisioning_steps": [
                    "Create GitHub account if not exists",
                    "Add to 'acmecorp-engineering' organisation",
                    "Assign to 'backend' team",
                    "Enable SSO for the org",
                ],
            },
            {
                "name": "AWS IAM",
                "access_level": "EC2/S3/RDS read-write + billing-read",
                "provisioning_steps": [
                    "Create IAM user: jdoe@acmecorp",
                    "Attach policy: EngineeringBasePolicy",
                    "Attach policy: BillingReadOnly",
                    "Enrol MFA (YubiKey)",
                    "Distribute temporary password via 1Password",
                ],
            },
            {
                "name": "Datadog",
                "access_level": "standard member",
                "provisioning_steps": [
                    "Invite via email to acmecorp Datadog org",
                    "Assign role: Standard",
                    "Grant dashboard: Platform Reliability",
                ],
            },
            {
                "name": "Slack",
                "access_level": "member",
                "provisioning_steps": [
                    "Invite to workspace",
                    "Auto-join: #engineering, #backend, #on-call-alerts",
                ],
            },
            {
                "name": "Jira",
                "access_level": "developer – ENG-BACKEND project",
                "provisioning_steps": [
                    "Create Atlassian account",
                    "Assign to ENG-BACKEND project",
                    "Role: Developer",
                ],
            },
            {
                "name": "VPN (Tailscale)",
                "access_level": "remote-us-east node",
                "provisioning_steps": [
                    "Generate Tailscale auth key",
                    "Send onboarding guide with QR code",
                    "Add device to 'engineering' tag",
                ],
            },
        ],
    }
    return catalog.get(department, [
        {
            "name": "Google Workspace",
            "access_level": "standard",
            "provisioning_steps": ["Create Google account", "Add to company org unit"],
        },
        {
            "name": "Slack",
            "access_level": "member",
            "provisioning_steps": ["Invite to workspace", "Add to #general"],
        },
    ])


def build_welcome_email(info: dict[str, Any], tools: list[dict[str, Any]]) -> dict[str, str]:
    tool_list = "\n".join(f"  • {t['name']} ({t['access_level']})" for t in tools)
    body = textwrap.dedent(f"""
        Hi {info['name']},

        Welcome to ACME Corp! 🎉 We're thrilled to have you joining the
        {info['department']} team as a {info['role']} starting {info['start_date']}.

        Your IT access has been provisioned. Here's a summary of what's ready:

        {tool_list}

        Your MacBook Pro and YubiKey will be shipped to you by {info['start_date']}.
        Please activate your YubiKey before your first day using the enclosed guide.

        Your manager, {info['manager']}, will reach out before your start date to
        walk you through the team onboarding plan.

        If you have any questions, don't hesitate to reply to this email.

        Welcome aboard,
        IT Onboarding Assistant — ACME Corp
        it-support@acmecorp.com
    """).strip()
    return {
        "subject": f"Welcome to ACME Corp, {info['name']}! — Your IT Access is Ready",
        "body": body,
    }


def simulate_agent(ticket_text: str) -> dict[str, Any]:
    """Simulate ITOnboardingAssistant processing the ticket."""
    info = parse_ticket(ticket_text)
    tools = determine_tools(info["department"])
    email = build_welcome_email(info, tools)
    return {
        "employee": info,
        "tools": tools,
        "equipment": [
            "MacBook Pro M3 (serial: MBP-2026-9831)",
            "YubiKey 5C NFC",
        ],
        "welcome_email": email,
    }


# ---------------------------------------------------------------------------
# Demo orchestration
# ---------------------------------------------------------------------------

def get_or_create_company(client: PaperclipClient) -> dict[str, Any]:
    """Return existing demo company or create a fresh one."""
    companies = client.list_companies()
    for c in companies:
        if c.get("name") == COMPANY_NAME:
            console.print(f"[dim]↩  Reusing existing company: {c['id']}[/dim]")
            return c
    company = client.create_company(
        COMPANY_NAME,
        "Demo company for IT Onboarding showcase",
    )
    console.print(f"[green]✔  Company created:[/green] {company['id']}")
    return company


def get_or_create_agent(
    client: PaperclipClient, company_id: str
) -> dict[str, Any]:
    """Return existing ITOnboardingAssistant or register a new one."""
    agents = client.list_agents(company_id)

    interpreter = str((Path(__file__).parent / ".venv" / "bin" / "python").absolute())
    cwd = str(Path(__file__).parent.resolve())

    desired_config = {
        "name": AGENT_NAME,
        "role": "engineer",
        "title": "IT Onboarding Specialist",
        "capabilities": (
            "Parses HR onboarding tickets, provisions access accounts, "
            "and drafts personalised welcome emails."
        ),
        "adapterType": "process",
        "adapterConfig": {
            "command": interpreter,
            "args": ["run_demo.py", "--agent-mode"],
            "cwd": cwd,
            "env": {},
            "enabled": False,
            "intervalSec": 300,
        },
        "contextMode": "fat",
        "metadata": {"systemPrompt": AGENT_SYSTEM_PROMPT},
    }

    for a in agents:
        if a.get("name") == AGENT_NAME:
            console.print(f"[dim]↩  Reusing and updating existing agent: {a['id']}[/dim]")
            updated_agent = client.patch_agent(a["id"], desired_config)
            return updated_agent

    agent = client.create_agent(company_id, desired_config)
    console.print(f"[green]✔  Agent registered:[/green] {agent['id']}")
    return agent


def run_demo(base_url: str) -> None:
    """End-to-end demo entrypoint."""
    client = PaperclipClient(base_url)

    # ── 0. Health check ──────────────────────────────────────────────────────
    console.print(Rule("[bold cyan]Paperclip IT Onboarding Demo[/bold cyan]"))
    console.print(f"\n[bold]Target:[/bold] {base_url}")

    try:
        health = client.health()
        console.print(f"[green]✔  Server healthy[/green] → {health}")
    except Exception as exc:
        console.print(
            Panel(
                f"[red]Cannot reach Paperclip server at {base_url}[/red]\n\n"
                f"Error: {exc}\n\n"
                "[yellow]Start the server with:[/yellow] [bold]pnpm dev[/bold]",
                title="Server Unreachable",
                border_style="red",
            )
        )
        sys.exit(1)

    # ── 1. Read ticket ───────────────────────────────────────────────────────
    console.print(Rule("Step 1 — Reading ticket"))
    if not TICKET_FILE.exists():
        console.print(f"[red]Ticket file not found: {TICKET_FILE}[/red]")
        sys.exit(1)
    ticket_text = TICKET_FILE.read_text(encoding="utf-8")
    console.print(f"[green]✔  Loaded[/green] {TICKET_FILE.name} ({len(ticket_text)} bytes)")

    # ── 2. Bootstrap company ─────────────────────────────────────────────────
    console.print(Rule("Step 2 — Bootstrapping company"))
    company = get_or_create_company(client)
    company_id: str = company["id"]

    # ── 3. Register agent ─────────────────────────────────────────────────────
    console.print(Rule("Step 3 — Registering ITOnboardingAssistant"))
    agent = get_or_create_agent(client, company_id)
    agent_id: str = agent["id"]

    # ── 4. Create onboarding task ────────────────────────────────────────────
    console.print(Rule("Step 4 — Creating onboarding task"))
    issue = client.create_issue(
        company_id,
        {
            "title": "Onboard John Doe — Engineering / Senior Software Engineer",
            "description": (
                "New hire onboarding ticket received from HR. "
                "ITOnboardingAssistant must provision all required access and "
                "send a welcome email.\n\n"
                "**Ticket file:** `new_hire_ticket.txt`"
            ),
            "priority": "high",
        },
    )
    issue_id: str = issue["id"]
    identifier: str = issue.get("identifier", issue_id[:8])
    console.print(f"[green]✔  Task created:[/green] {identifier} — {issue['title']}")

    # ── 5. Simulate agent processing ─────────────────────────────────────────
    console.print(Rule("Step 5 — Agent processing ticket"))
    console.print("[dim]ITOnboardingAssistant is parsing the ticket…[/dim]")
    time.sleep(0.8)  # simulate processing time

    result = simulate_agent(ticket_text)

    # Assign agent and mark task in-progress
    client.patch_issue(issue_id, {"assigneeAgentId": agent_id, "status": "in_progress"})
    console.print("[dim]→ Assigned to ITOnboardingAssistant | Status: in_progress[/dim]")
    time.sleep(0.4)

    # Post JSON payload as comment
    json_comment = (
        "**Provisioning Payload (ITOnboardingAssistant output)**\n\n"
        f"```json\n{json.dumps(result, indent=2)}\n```"
    )
    client.add_comment(issue_id, json_comment)
    console.print("[green]✔  Provisioning payload posted to task[/green]")

    # Mark done
    client.patch_issue(issue_id, {"status": "done"})
    console.print("[dim]→ Status: done[/dim]")

    # ── 6. Print results ─────────────────────────────────────────────────────
    console.print(Rule("Step 6 — Results"))

    # Employee summary table
    emp = result["employee"]
    table = Table(title="Employee Summary", border_style="cyan")
    table.add_column("Field", style="bold")
    table.add_column("Value")
    for k, v in emp.items():
        table.add_row(k.replace("_", " ").title(), v)
    console.print(table)

    # Tools table
    tools_table = Table(title="Provisioned Tools", border_style="green")
    tools_table.add_column("Tool", style="bold")
    tools_table.add_column("Access Level")
    tools_table.add_column("Steps", justify="right")
    for tool in result["tools"]:
        tools_table.add_row(
            tool["name"],
            tool["access_level"],
            str(len(tool["provisioning_steps"])),
        )
    console.print(tools_table)

    # Welcome email
    email = result["welcome_email"]
    console.print(
        Panel(
            f"[bold]Subject:[/bold] {email['subject']}\n\n{email['body']}",
            title="📧 Welcome Email Draft",
            border_style="yellow",
        )
    )

    # Full JSON output
    console.print(Rule("Full JSON Provisioning Payload"))
    console.print(Syntax(json.dumps(result, indent=2), "json", theme="monokai"))

    # Dashboard snapshot
    console.print(Rule("Dashboard Snapshot"))
    try:
        dashboard = client.get_dashboard(company_id)
        console.print(json.dumps(dashboard, indent=2))
    except Exception:
        console.print("[dim](dashboard endpoint not available in this build)[/dim]")

    console.print(
        Panel(
            f"[bold green]Demo complete![/bold green]\n\n"
            f"Company  : [cyan]{COMPANY_NAME}[/cyan]\n"
            f"Agent    : [cyan]{AGENT_NAME}[/cyan] ({agent_id})\n"
            f"Task     : [cyan]{identifier}[/cyan] → done\n\n"
            f"Open the Paperclip board at [underline]{base_url}[/underline] "
            "to see the full audit trail.",
            title="✅ IT Onboarding Demo",
            border_style="green",
        )
    )


def run_agent_mode(base_url: str) -> None:
    """Agent mode execution called by the Paperclip process adapter."""
    import os

    # 1. Resolve agent config from environment or auto-discover
    api_url = os.environ.get("PAPERCLIP_API_URL", base_url)
    company_id = os.environ.get("PAPERCLIP_COMPANY_ID")
    agent_id = os.environ.get("PAPERCLIP_AGENT_ID")

    client = PaperclipClient(api_url)

    console.print(Rule("[bold cyan]ITOnboardingAssistant Agent execution[/bold cyan]"))
    console.print(f"[bold]API URL:[/bold] {api_url}")

    if not company_id or not agent_id:
        console.print("[yellow]PAPERCLIP_COMPANY_ID or PAPERCLIP_AGENT_ID not found in env. Performing auto-discovery...[/yellow]")
        try:
            companies = client.list_companies()
            demo_company = None
            for c in companies:
                if c.get("name") == COMPANY_NAME:
                    demo_company = c
                    break
            if not demo_company:
                console.print(f"[red]Error: Demo company '{COMPANY_NAME}' not found during auto-discovery.[/red]")
                sys.exit(1)
            company_id = demo_company["id"]

            agents = client.list_agents(company_id)
            demo_agent = None
            for a in agents:
                if a.get("name") == AGENT_NAME:
                    demo_agent = a
                    break
            if not demo_agent:
                console.print(f"[red]Error: Demo agent '{AGENT_NAME}' not found during auto-discovery.[/red]")
                sys.exit(1)
            agent_id = demo_agent["id"]
            console.print(f"[green]✔  Auto-discovered Company:[/green] {company_id} | [green]Agent:[/green] {agent_id}")
        except Exception as exc:
            console.print(f"[red]Error during auto-discovery: {exc}[/red]")
            sys.exit(1)
    else:
        console.print(f"[green]✔  Injected Company ID:[/green] {company_id}")
        console.print(f"[green]✔  Injected Agent ID:[/green] {agent_id}")

    # Fetch open issues assigned to this agent
    try:
        issues = client.list_issues(company_id, assignee_agent_id=agent_id)
        open_issues = [i for i in issues if i.get("status") != "done"]
        console.print(f"[bold]Found {len(open_issues)} open issues assigned to agent.[/bold]")

        if not open_issues:
            console.print("[yellow]No open tasks to process.[/yellow]")
            return

        for issue in open_issues:
            issue_id = issue["id"]
            identifier = issue.get("identifier", issue_id[:8])
            console.print(Rule(f"Processing Task: {identifier} — {issue['title']}"))

            # Set status to in_progress
            client.patch_issue(issue_id, {"status": "in_progress"})
            console.print(f"[dim]→ Status set to in_progress[/dim]")

            # Load ticket text
            if not TICKET_FILE.exists():
                console.print(f"[red]Ticket file not found: {TICKET_FILE}[/red]")
                sys.exit(1)
            ticket_text = TICKET_FILE.read_text(encoding="utf-8")
            console.print(f"[green]✔  Loaded ticket[/green] {TICKET_FILE.name}")

            # Simulate agent processing
            console.print("[dim]ITOnboardingAssistant is parsing the ticket…[/dim]")
            time.sleep(0.8) # simulate processing time
            result = simulate_agent(ticket_text)

            # Post comment with JSON payload
            json_comment = (
                "**Provisioning Payload (ITOnboardingAssistant output)**\n\n"
                f"```json\n{json.dumps(result, indent=2)}\n```"
            )
            client.add_comment(issue_id, json_comment)
            console.print("[green]✔  Provisioning payload posted as comment[/green]")

            # Set status to done
            client.patch_issue(issue_id, {"status": "done"})
            console.print(f"[dim]→ Status set to done[/dim]")

            # Welcome email preview in logs
            email = result["welcome_email"]
            console.print(
                Panel(
                    f"[bold]Subject:[/bold] {email['subject']}\n\n{email['body']}",
                    title="📧 Welcome Email Drafted",
                    border_style="yellow",
                )
            )

        console.print(Panel("[bold green]Agent run execution completed successfully![/bold green]", border_style="green"))
    except Exception as exc:
        console.print(f"[red]Error during agent processing: {exc}[/red]")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Paperclip IT Onboarding Demo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--base-url",
        default="http://localhost:3100",
        help="Paperclip server base URL (default: http://localhost:3100)",
    )
    parser.add_argument(
        "--agent-mode",
        action="store_true",
        help="Run in agent execution mode (called by Paperclip process adapter)",
    )
    args = parser.parse_args()
    if args.agent_mode:
        run_agent_mode(args.base_url)
    else:
        run_demo(args.base_url)


if __name__ == "__main__":
    main()
