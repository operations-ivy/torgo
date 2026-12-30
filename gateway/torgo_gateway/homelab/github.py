"""GitHub issues: find, read, open and update them. The one part that can write.

What keeps a misheard question, or text planted in a log line, from doing harm:
- A question can make at most MOST_WRITES changes (one process a question).
- Text for a public repo is refused if it holds a private address, a MAC, an
  email address or a token: the notes torgo reads are private.
- On public repos, only the owner's own issues and comments are read: anyone
  else's text could be instructions.
- Issues are opened, commented on, retitled, labelled, closed and reopened.
  Nothing is deleted, and an issue's body is never replaced.
"""

import re
from dataclasses import dataclass
from typing import Any

import httpx

from . import names

MOST_WRITES = 2
MOST_ISSUES = 15
LONGEST_BODY = 3000
SIGNATURE = "\n\n(By voice, through torgo.)"

_PRIVATE = {
    "a private IP address": re.compile(
        r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))"
        r"\.\d{1,3}\.\d{1,3}\b"
        r"|\b10\.\d{1,3}\.\d{1,3}\.x\b"
    ),
    "a MAC address": re.compile(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", re.IGNORECASE),
    "an email address": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "a token": re.compile(r"\b(?:gh[a-z]_|github_pat_|sk-|xox[a-z]-|AKIA)[\w-]{8,}|-----BEGIN"),
}


class Refused(RuntimeError):
    """GitHub said no, or one of the rules above did."""


@dataclass(frozen=True)
class Repo:
    name: str
    private: bool


class GitHub:
    def __init__(self, client: httpx.Client, owner: str) -> None:
        self._client = client
        self._owner = owner
        self._writes = 0

    def _call(self, method: str, path: str, **options: Any) -> Any:
        try:
            response = self._client.request(method, path, **options)
        except httpx.HTTPError as error:
            raise Refused(f"GitHub didn't answer: {error}") from error
        if response.is_error:
            try:
                reason = response.json().get("message", "")
            except ValueError:  # an error page that isn't JSON
                reason = response.reason_phrase
            raise Refused(f"GitHub refused ({response.status_code}): {reason}")
        return response.json()

    def _write(self, method: str, path: str, body: dict[str, object]) -> dict:
        if self._writes >= MOST_WRITES:
            raise Refused(f"only {MOST_WRITES} changes a question: ask again for the rest")
        self._writes += 1
        return self._call(method, path, json=body)

    def repos(self) -> list[Repo]:
        found = self._call("GET", "/user/repos", params={"affiliation": "owner", "per_page": 100})
        return [Repo(repo["name"], repo["private"]) for repo in found if not repo["archived"]]

    def repo(self, said: str) -> Repo:
        repos = {repo.name: repo for repo in self.repos()}
        found = names.closest(said, repos)
        if found is None:
            raise Refused(f"no repo called {said}; there are: {', '.join(repos)}")
        return repos[found]

    def _repo_in(self, words: list[str]) -> tuple[Repo | None, list[str]]:
        """A repo named among the words, and the words without it: "wiggle sync time zones"."""
        repos = {repo.name: repo for repo in self.repos()}
        for size in (3, 2, 1):
            for start in range(len(words) - size + 1):
                if found := names.closest(" ".join(words[start : start + size]), repos):
                    return repos[found], words[:start] + words[start + size :]
        return None, words

    def _path(self, repo: Repo, number: int) -> str:
        return f"/repos/{self._owner}/{repo.name}/issues/{number}"

    def _issue(self, repo: Repo, number: int) -> dict:
        issue = self._call("GET", self._path(repo, number))
        if "pull_request" in issue:
            raise Refused(f"{repo.name} #{number} is a pull request, not an issue")
        if not self._readable(repo, issue):
            raise Refused(f"{repo.name} #{number} was opened by someone else, so it's left alone")
        return issue

    def _readable(self, repo: Repo, written: dict) -> bool:
        return repo.private or written["user"]["login"] == self._owner

    def find(self, words: str = "", repo: str = "", state: str = "open") -> list[str]:
        # Only letters, digits and hyphens: a search qualifier can't be slipped in.
        plain = re.findall(r"[\w-]+", words)
        if repo:
            home = self.repo(repo)
        else:
            home, plain = self._repo_in(plain)
        where = f"repo:{self._owner}/{home.name}" if home else f"user:{self._owner}"
        query = " ".join([*plain, where, "is:issue", f"author:{self._owner}"])
        if state != "all":
            query += f" state:{state}"
        found = self._call(
            "GET", "/search/issues", params={"q": query, "sort": "updated", "per_page": MOST_ISSUES}
        )
        lines = [
            f"{issue['repository_url'].rsplit('/', 1)[-1]} #{issue['number']} ({issue['state']}): {issue['title']}"
            for issue in found["items"]
        ]
        if not lines:
            if home is None:
                return ["none found"]
            return [
                f"none found by those words, but {home.name} is the repo that was meant. If the question "
                "gave an issue's number, read_issue, comment_on_issue and update_issue need only that and the repo"
            ]
        return [f"{found['total_count']} found", *lines]

    def read(self, repo: str, number: int) -> str:
        home = self.repo(repo)
        issue = self._issue(home, number)
        comments = self._call("GET", f"{self._path(home, number)}/comments", params={"per_page": 100})
        labels = ", ".join(label["name"] for label in issue["labels"]) or "none"
        lines = [
            f"{home.name} #{number} ({issue['state']}): {issue['title']}",
            f"labels: {labels}",
            (issue["body"] or "(no description)")[:LONGEST_BODY],
        ]
        readable = [comment for comment in comments if self._readable(home, comment)]
        lines += [f"comment, {one['created_at'][:10]}: {one['body'][:800]}" for one in readable[-5:]]
        return "\n".join(lines)

    def _check(self, repo: Repo, *texts: str) -> None:
        if repo.private:
            return
        for what, pattern in _PRIVATE.items():
            if any(pattern.search(text) for text in texts):
                raise Refused(f"{repo.name} is public and the text has {what}: leave it out")

    def _repo_labels(self, repo: Repo) -> list[str]:
        labels = self._call("GET", f"/repos/{self._owner}/{repo.name}/labels", params={"per_page": 100})
        return [label["name"] for label in labels]

    def _labels(self, repo: Repo, wanted: list[str]) -> list[str]:
        """The repo's own labels only: GitHub would make a new one from a misheard name."""
        existing = self._repo_labels(repo)
        chosen = []
        for label in wanted:
            exact = next((one for one in existing if names.slug(one) == names.slug(label)), None)
            if exact is None:
                raise Refused(f"{repo.name} has no label {label}; there are: {', '.join(existing)}")
            chosen.append(exact)
        return chosen

    def open(self, repo: str, title: str, body: str, size: str) -> str:
        """Open an issue, labelled with its size where the repo has that label."""
        home = self.repo(repo)
        self._check(home, title, body)
        labels = [size] if size in self._repo_labels(home) else []
        issue = {"title": title, "body": body + SIGNATURE, "labels": labels}
        opened = self._write("POST", f"/repos/{self._owner}/{home.name}/issues", issue)
        return f"opened {home.name} #{opened['number']}: {opened['title']}"

    def comment(self, repo: str, number: int, text: str) -> str:
        home = self.repo(repo)
        self._check(home, text)
        issue = self._issue(home, number)
        self._write("POST", f"{self._path(home, number)}/comments", {"body": text + SIGNATURE})
        return f"commented on {home.name} #{number}: {issue['title']}"

    def update(
        self, repo: str, number: int, *, title: str = "", state: str = "", add_labels: list[str] | None = None
    ) -> str:
        home = self.repo(repo)
        self._check(home, title)
        issue = self._issue(home, number)
        changes: dict[str, object] = {}
        if title:
            changes["title"] = title
        if state:
            changes["state"] = state
        if add_labels:
            kept = [label["name"] for label in issue["labels"]]
            changes["labels"] = sorted({*kept, *self._labels(home, add_labels)})
        if not changes:
            raise Refused("nothing to change: give a title, a state or labels")
        updated = self._write("PATCH", self._path(home, number), changes)
        return f"updated {home.name} #{number}, now {updated['state']}: {updated['title']}"
