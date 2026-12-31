"""Private GitHub Issues integration. Errors never include response bodies or tokens."""

import re
from urllib.parse import quote

import httpx

from smartdesk.state import Settings


class TicketError(ValueError):
    """A message safe to display to the employee."""


class ServiceOffline(TicketError):
    """A transport failure or temporary outage, never an ownership failure."""


class IssueRejected(TicketError):
    """GitHub definitively rejected an issue creation request."""


class GitHubClient:
    """A short-lived client restricted to the configured private repository."""

    def __init__(self, settings: Settings):
        repo = settings.github_repository.strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo) or repo.endswith(("/.", "/..")):
            raise TicketError("The ticket repository configuration is invalid.")
        if not settings.github_token.strip():
            raise TicketError("The ticket integration is not configured.")
        self.repo = repo
        self.client = httpx.Client(
            base_url="https://api.github.com",
            headers={
                "Authorization": f"Bearer {settings.github_token.strip()}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=10.0,
            follow_redirects=False,
        )

    def __enter__(self):
        try:
            response = self._read(f"/repos/{self.repo}")
            if self._json(response).get("private") is not True:
                raise TicketError("Ticket integration requires a private repository.")
            return self
        except Exception:
            self.client.close()
            raise

    def __exit__(self, *args):
        self.client.close()

    @staticmethod
    def _json(response: httpx.Response):
        try:
            return response.json()
        except (ValueError, TypeError):
            raise TicketError("The ticket service returned an invalid response.") from None

    def _read(self, path: str, *, params: dict | None = None, allow_missing: bool = False):
        for attempt in range(2):
            try:
                response = self.client.get(path, params=params)
            except httpx.RequestError:
                if attempt == 0:
                    continue
                raise ServiceOffline("GitHub is offline. Try again later.") from None
            if response.status_code >= 500 or response.status_code == 429:
                if attempt == 0:
                    continue
                raise ServiceOffline("GitHub is temporarily unavailable.")
            if response.is_success or (allow_missing and response.status_code == 404):
                return response
            break
        raise TicketError("The ticket service is unavailable or access was denied. Try again later.")

    def ensure_labels(self, labels: list[str]) -> None:
        for label in labels:
            path = f"/repos/{self.repo}/labels/{quote(label, safe='')}"
            if self._read(path, allow_missing=True).status_code != 404:
                continue
            try:
                response = self.client.post(
                    f"/repos/{self.repo}/labels", json={"name": label, "color": "64748b"}
                )
            except httpx.RequestError:
                # A label may have been created despite a lost response.
                if self._read(path, allow_missing=True).status_code != 404:
                    continue
                raise TicketError("The ticket labels could not be prepared. Try again later.") from None
            if response.is_success:
                continue
            # Another client may have created the label concurrently.
            if response.status_code == 422 and self._read(path, allow_missing=True).status_code != 404:
                continue
            raise TicketError("The ticket labels could not be prepared. Check repository permissions.")

    def create_issue(self, title: str, body: str, labels: list[str]) -> dict:
        """Never retry a POST. The caller journals and reconciles uncertain outcomes."""
        try:
            response = self.client.post(
                f"/repos/{self.repo}/issues", json={"title": title, "body": body, "labels": labels}
            )
        except httpx.RequestError:
            raise TicketError("Issue creation could not be confirmed. Check again before retrying.") from None
        if response.status_code in (400, 401, 403, 404, 422):
            raise IssueRejected("GitHub rejected the ticket. Check repository permissions and try again.")
        if not response.is_success:
            raise TicketError("Issue creation could not be confirmed. Check again before retrying.")
        data = self._json(response)
        if not isinstance(data, dict) or not isinstance(data.get("number"), int):
            raise TicketError("Issue creation could not be confirmed. Check again before retrying.")
        return data

    def find_request(self, marker: str) -> dict | None:
        """Search all issues, including closed issues, for the creation marker."""
        page = 1
        while True:
            response = self._read(
                f"/repos/{self.repo}/issues", params={"state": "all", "per_page": 100, "page": page}
            )
            issues = self._json(response)
            if not isinstance(issues, list):
                raise TicketError("The ticket service returned an invalid response.")
            for issue in issues:
                if isinstance(issue, dict) and "pull_request" not in issue and marker in (issue.get("body") or ""):
                    return issue
            if "next" not in response.links:
                return None
            page += 1

    def issue_detail(self, number: int) -> dict:
        response = self._read(f"/repos/{self.repo}/issues/{number}")
        issue = self._json(response)
        if not isinstance(issue, dict) or "pull_request" in issue:
            raise TicketError("Ticket not found.")
        latest = ""
        if issue.get("comments", 0):
            page = 1
            while True:
                response = self._read(
                    f"/repos/{self.repo}/issues/{number}/comments",
                    params={"per_page": 100, "page": page},
                )
                comments = self._json(response)
                if not isinstance(comments, list):
                    raise TicketError("The ticket service returned an invalid response.")
                if comments:
                    latest = comments[-1].get("body") or ""
                if "next" not in response.links:
                    break
                page += 1
        return issue_dict(issue, latest)


def issue_dict(issue: dict, comment: str = "") -> dict:
    """Convert the GitHub representation to the UI's stable issue shape."""
    try:
        labels = [
            label["name"] if isinstance(label, dict) else label
            for label in issue.get("labels", [])
        ]
        return {
            "number": int(issue["number"]),
            "title": str(issue["title"]),
            "url": str(issue["html_url"]),
            "status": str(issue["state"]),
            "labels": labels,
            "comment": comment,
        }
    except (KeyError, TypeError, ValueError):
        raise TicketError("The ticket service returned an invalid response.") from None
