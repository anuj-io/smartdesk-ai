"""Credential-free approval, durability and GitHub API tests."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import httpx
import pytest

from smartdesk.state import Domain, Settings, TicketDraft
from smartdesk.storage import open_database
from smartdesk.tickets import TicketDecision, TicketError, TicketService


@pytest.fixture
def draft():
    return TicketDraft("Fictional.User@example.invalid", "Payroll question", "Please review the example.", Domain.HR)


@pytest.fixture
def service(tmp_path):
    return TicketService(tmp_path / "tickets.sqlite", Settings())


class FakeGitHub:
    def __init__(self):
        self.private = True
        self.labels = set()
        self.issues = {}
        self.issue_posts = 0
        self.requests = []
        self.lose_response = False
        self.reject = False
        self.read_failures = 0
        self.comments = {}

    def handle(self, request):
        path = request.url.path
        self.requests.append((request.method, path))
        assert request.headers["Authorization"] == "Bearer fictional-token"
        base = "/repos/example/private-helpdesk"
        assert path.startswith(base)
        suffix = path.removeprefix(base)
        if self.read_failures and request.method == "GET":
            self.read_failures -= 1
            return httpx.Response(503)
        if suffix == "":
            return httpx.Response(200, json={"private": self.private})
        if suffix.startswith("/labels/"):
            name = suffix.removeprefix("/labels/")
            return httpx.Response(200 if name in self.labels else 404, json={"name": name})
        if suffix == "/labels" and request.method == "POST":
            import json

            self.labels.add(json.loads(request.content)["name"])
            return httpx.Response(201, json={})
        if suffix == "/issues" and request.method == "POST":
            import json

            self.issue_posts += 1
            if self.reject:
                return httpx.Response(422, json={"message": "sensitive server detail"})
            data = json.loads(request.content)
            number = len(self.issues) + 1
            issue = {
                **data,
                "number": number,
                "html_url": f"https://example.invalid/issues/{number}",
                "state": "open",
                "labels": [{"name": label} for label in data["labels"]],
                "comments": 0,
            }
            self.issues[number] = issue
            if self.lose_response:
                self.lose_response = False
                raise httpx.ReadTimeout("sensitive detail", request=request)
            return httpx.Response(201, json=issue)
        if suffix == "/issues":
            return httpx.Response(200, json=list(self.issues.values()))
        if suffix.startswith("/issues/"):
            parts = suffix.split("/")
            number = int(parts[2])
            if len(parts) == 4 and parts[3] == "comments":
                return httpx.Response(200, json=self.comments.get(number, []))
            return httpx.Response(200, json=self.issues[number])
        raise AssertionError((request.method, suffix))


@pytest.fixture
def github(monkeypatch, tmp_path):
    fake = FakeGitHub()
    original_client = httpx.Client

    def client(**kwargs):
        return original_client(transport=httpx.MockTransport(fake.handle), **kwargs)

    monkeypatch.setattr("smartdesk.github.httpx.Client", client)
    settings = Settings(github_token="fictional-token", github_repository="example/private-helpdesk")
    path = tmp_path / "tickets.sqlite"
    return fake, TicketService(path, settings), path, settings


def test_restart_edit_cancel_and_no_write(github, draft):
    fake, service, path, settings = github
    assert service.submit("chat", draft) == {}
    assert service.submit("chat", draft) == {}
    assert fake.requests == []
    restarted = TicketService(path, settings)
    assert restarted.pending("chat") == replace(draft, employee_email="fictional.user@example.invalid")
    assert restarted.pending("other") is None
    assert restarted.decide("chat", TicketDecision.EDIT)["draft"].domain == Domain.HR
    assert restarted.pending("chat") is None
    edited = replace(draft, summary="Corrected payroll question")
    restarted.submit("chat", edited)
    assert restarted.pending("chat").summary == edited.summary
    assert restarted.decide("chat", TicketDecision.CANCEL) == {}
    assert restarted.pending("chat") is None
    with pytest.raises(TicketError):
        restarted.decide("chat", TicketDecision.APPROVE)
    assert fake.requests == []


def test_local_ownership_and_persistence(service, draft):
    service.submit("a", draft)
    first = service.decide("a", TicketDecision.APPROVE)
    assert first["status"] == "open"
    assert service.decide("a", TicketDecision.APPROVE) == first
    assert service.list_tickets("  FICTIONAL.USER@example.invalid  ") == [first]
    service.submit("b", replace(draft, employee_email="another@example.invalid"))
    second = service.decide("b", TicketDecision.APPROVE)
    assert second["number"] != first["number"]
    assert service.list_tickets("unknown@example.invalid") == []
    with pytest.raises(TicketError, match="not found"):
        service.detail("another@example.invalid", first["number"])
    with open_database(service.db_path) as connection:
        connection.execute(
            "UPDATE simulated_tickets SET status = ?, comment = ? WHERE number = ?",
            ("closed", "Fictional update", first["number"]),
        )
    restarted = TicketService(service.db_path, Settings())
    detail = restarted.detail(draft.employee_email, first["number"])
    assert (detail["status"], detail["comment"]) == ("closed", "Fictional update")


def test_concurrent_approval_creates_one_local_ticket(service, draft):
    service.submit("chat", draft)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: service.decide("chat", TicketDecision.APPROVE), range(4)))
    assert len({item["number"] for item in results}) == 1
    assert len(service.list_tickets(draft.employee_email)) == 1
    service.submit("chat", draft)
    assert service.pending("chat") is None


def test_github_create_track_and_check_ownership(github, draft):
    fake, service, path, settings = github
    service.submit("chat", draft)
    issue = service.decide("chat", TicketDecision.APPROVE)
    assert fake.issue_posts == 1
    assert issue["number"] == 1
    assert set(issue) == {"number", "title", "url", "status", "labels", "comment"}
    assert "HR" in issue["labels"]
    assert any(label.startswith("employee_id:") for label in issue["labels"])
    assert draft.employee_email.lower() not in fake.issues[1]["body"]
    fake.issues[1].update(state="closed", comments=1)
    fake.comments[1] = [{"body": "Fictional update"}]
    restarted = TicketService(path, settings)
    tracked = restarted.list_tickets(draft.employee_email)[0]
    assert (tracked["status"], tracked["comment"]) == ("closed", "Fictional update")
    before = len(fake.requests)
    with pytest.raises(TicketError, match="not found"):
        restarted.detail("someone-else@example.invalid", 1)
    assert len(fake.requests) == before
    fake.issues[1]["labels"] = [{"name": "HR"}]
    with pytest.raises(TicketError, match="ownership"):
        restarted.detail(draft.employee_email, 1)


def test_lost_response_reconciles_without_second_post(github, draft):
    fake, service, path, settings = github
    fake.lose_response = True
    service.submit("chat", draft)
    with pytest.raises(TicketError, match="could not be confirmed"):
        service.decide("chat", TicketDecision.APPROVE)
    assert fake.issue_posts == 1
    restarted = TicketService(path, settings)
    issue = restarted.decide("chat", TicketDecision.APPROVE)
    assert issue["number"] == 1
    assert fake.issue_posts == 1
    assert restarted.decide("chat", TicketDecision.APPROVE) == issue


def test_uncertain_without_match_never_blindly_reposts(github, draft, monkeypatch):
    fake, service, _, _ = github
    original = fake.handle

    def lost_before_acceptance(request):
        if request.method == "POST" and request.url.path.endswith("/issues"):
            fake.issue_posts += 1
            raise httpx.ReadTimeout("fictional timeout", request=request)
        return original(request)

    monkeypatch.setattr(fake, "handle", lost_before_acceptance)
    service.submit("chat", draft)
    with pytest.raises(TicketError, match="could not be confirmed"):
        service.decide("chat", TicketDecision.APPROVE)
    with pytest.raises(TicketError, match="still unconfirmed"):
        service.decide("chat", TicketDecision.APPROVE)
    assert fake.issue_posts == 1
    assert not fake.issues


def test_definite_rejection_can_retry(github, draft):
    fake, service, _, _ = github
    fake.reject = True
    service.submit("chat", draft)
    with pytest.raises(TicketError, match="rejected") as error:
        service.decide("chat", TicketDecision.APPROVE)
    assert "sensitive" not in str(error.value)
    fake.reject = False
    assert service.decide("chat", TicketDecision.APPROVE)["number"] == 1
    assert fake.issue_posts == 2


def test_public_repository_and_missing_credentials_block_writes(github, draft):
    fake, service, path, _ = github
    fake.private = False
    service.submit("chat", draft)
    with pytest.raises(TicketError, match="private repository"):
        service.decide("chat", TicketDecision.APPROVE)
    assert fake.issue_posts == 0
    assert all(method == "GET" for method, _ in fake.requests)
    missing = TicketService(path, Settings(github_repository="example/private-helpdesk"))
    with pytest.raises(TicketError, match="not configured"):
        missing.decide("chat", TicketDecision.APPROVE)


def test_read_retries_are_bounded(github, draft):
    fake, service, _, _ = github
    fake.read_failures = 2
    service.submit("chat", draft)
    with pytest.raises(TicketError, match="unavailable"):
        service.decide("chat", TicketDecision.APPROVE)
    assert len(fake.requests) == 2
    assert fake.issue_posts == 0
    assert service.decide("chat", TicketDecision.APPROVE)["number"] == 1


def test_destination_change_requires_new_review(github, draft):
    fake, service, path, _ = github
    service.submit("chat", draft)
    changed = TicketService(path, Settings())
    with pytest.raises(TicketError, match="destination changed"):
        changed.decide("chat", TicketDecision.APPROVE)
    assert fake.requests == []
    changed.decide("chat", TicketDecision.EDIT)
    changed.submit("chat", draft)
    assert changed.decide("chat", TicketDecision.APPROVE)["url"].startswith("local://")


def test_validation_and_domain_inference(service, draft):
    with pytest.raises(TicketError, match="email"):
        service.submit("chat", replace(draft, employee_email="bad"))
    with pytest.raises(TicketError, match="summary"):
        service.submit("chat", replace(draft, summary=""))
    with pytest.raises(TicketError, match="Choose"):
        service.decide("chat", "invalid")
    service.submit("chat", replace(draft, domain=None))
    assert service.pending("chat").domain == Domain.HR
    with pytest.raises(TicketError, match="Resolve"):
        service.submit("chat", replace(draft, summary="Different"))


def test_failed_detail_after_creation_does_not_create_again(github, draft, monkeypatch):
    fake, service, path, settings = github
    original = fake.handle
    failures = 2

    def unavailable_detail(request):
        nonlocal failures
        if failures and request.method == "GET" and request.url.path.endswith("/issues/1"):
            failures -= 1
            return httpx.Response(503)
        return original(request)

    monkeypatch.setattr(fake, "handle", unavailable_detail)
    service.submit("chat", draft)
    result = service.decide("chat", TicketDecision.APPROVE)
    assert result["cached_at"] and result["number"] == 1
    restarted = TicketService(path, settings)
    assert restarted.pending("chat") is None
    assert "cached_at" not in restarted.detail(draft.employee_email, 1)
    assert restarted.decide("chat", TicketDecision.APPROVE)["number"] == 1
    assert fake.issue_posts == 1


def test_reconciliation_and_comments_follow_pages(github, draft, monkeypatch):
    fake, service, _, _ = github
    fake.lose_response = True
    service.submit("chat", draft)
    with pytest.raises(TicketError):
        service.decide("chat", TicketDecision.APPROVE)
    fake.issues[1]["comments"] = 2
    original = fake.handle

    def paginated(request):
        page = request.url.params.get("page")
        if request.method == "GET" and request.url.path.endswith("/issues") and page == "1":
            return httpx.Response(
                200, json=[], headers={"Link": '<https://api.github.com/example?page=2>; rel="next"'}
            )
        if request.method == "GET" and request.url.path.endswith("/comments"):
            if page == "1":
                return httpx.Response(
                    200, json=[{"body": "Earlier"}],
                    headers={"Link": '<https://api.github.com/example?page=2>; rel="next"'},
                )
            return httpx.Response(200, json=[{"body": "Latest"}])
        return original(request)

    monkeypatch.setattr(fake, "handle", paginated)
    issue = service.decide("chat", TicketDecision.APPROVE)
    assert issue["comment"] == "Latest"
    assert fake.issue_posts == 1


def test_restore_and_offline_read(github, draft, tmp_path):
    from contextlib import closing
    import sqlite3

    fake, service, path, settings = github
    service.submit("archive", draft)
    assert not path.with_suffix(".sqlite.sql").exists()
    service.decide("archive", TicketDecision.APPROVE)
    backup = path.with_suffix(".sqlite.sql")
    assert "fictional-token" not in backup.read_text()
    restored = tmp_path / "restored.sqlite"
    with closing(sqlite3.connect(restored)) as conn:
        conn.executescript(backup.read_text())
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT description FROM ticket_snapshots").fetchone() == (draft.description,)
    recovered = TicketService(restored, settings)
    fake.read_failures = 2
    assert recovered.detail(draft.employee_email, 1)["cached_at"]
    with pytest.raises(TicketError):
        recovered.detail("other@example.com", 1)
    fake.issues[1]["labels"] = []
    with pytest.raises(TicketError):
        recovered.detail(draft.employee_email, 1)
    assert fake.issue_posts == 1
