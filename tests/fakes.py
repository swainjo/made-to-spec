"""In-memory stand-ins for GitHub and Linear.

Each answers mts.py's requests by operation name, with hand-written responses
in the real APIs' shape. Pages are tiny, so paging is always exercised.
"""

import io
import itertools
import json
import re
import subprocess
import urllib.error

PAGE = 2


def page(nodes, variables):
    start = int(variables.get("after") or 0)
    end = start + PAGE
    return {"nodes": nodes[start:end],
            "pageInfo": {"hasNextPage": end < len(nodes), "endCursor": str(end)}}


class Fake:
    def __init__(self):
        self.clock = itertools.count(1)
        self.ids = itertools.count(1)
        self.calls = []
        self.fail = {}  # operation name -> exception or response to give instead

    def time(self):
        return f"2026-01-01T00:{next(self.clock):02d}:00Z"

    def answer(self, payload):
        kind, name = re.match(r"\s*(query|mutation) (\w+)", payload["query"]).groups()
        self.calls.append((kind, name))
        if name in self.fail:
            result = self.fail[name]
            if isinstance(result, list):
                result = result.pop(0) if result else None
            if isinstance(result, Exception):
                raise result
            if result is not None:
                return result
        return getattr(self, name)(payload["variables"])

    @property
    def writes(self):
        return [name for kind, name in self.calls if kind == "mutation"]


# --- GitHub ----------------------------------------------------------------

class FakeGitHub(Fake):
    """Stands in for `gh api graphql`, for the repo o/r."""

    def __init__(self):
        super().__init__()
        self.issues, self.labels = {}, {}
        self.author = "OWNER"
        self.renamed_to = None

    def run(self, argv, **kwargs):
        assert argv == ["gh", "api", "graphql", "--input", "-"], argv
        request = json.loads(kwargs["input"])
        if self.renamed_to and "repository(" in request["query"]:
            assert "followRenames: false" in request["query"]
            body = self.no_repo()
        else:
            body = self.answer(request)
        errors = body.get("errors")
        return subprocess.CompletedProcess(
            argv, 1 if errors else 0, json.dumps(body),
            f"gh: {errors[0]['message']}" if errors else "")

    # helpers for tests

    def comment(self, number, body, association="OWNER", mine=False):
        self.issues[number]["comments"].append({
            "body": body, "createdAt": self.time(),
            "authorAssociation": association, "viewerDidAuthor": mine})

    def add_label(self, name):
        self.labels[name] = {"id": f"L{next(self.ids)}", "name": name}

    # shapes

    def by_id(self, node_id):
        return next(i for i in self.issues.values() if i["id"] == node_id)

    def brief(self, issue):
        return {"number": issue["number"], "state": issue["state"],
                "stateReason": issue["stateReason"],
                "repository": {"nameWithOwner": issue["repo"]},
                "labels": {"nodes": [self.labels[n] for n in issue["labels"]]}}

    def full(self, issue):
        newest = issue["comments"][-PAGE:]
        parent = self.issues.get(issue["parent"])
        return {**self.brief(issue), "id": issue["id"], "title": issue["title"],
                "body": issue["body"], "url": f"https://github.com/o/r/issues/{issue['number']}",
                "parent": self.brief(parent) if parent else None,
                "subIssues": {"nodes": [self.brief(i) for i in self.issues.values()
                                        if i["parent"] == issue["number"]]},
                "comments": {"nodes": newest,
                             "pageInfo": {"hasPreviousPage": len(issue["comments"]) > PAGE}}}

    def no_repo(self):
        return {"errors": [{"type": "NOT_FOUND", "path": ["repository"],
                            "message": "Could not resolve to a Repository"}]}

    # operations

    def Repo(self, v):
        if (v["owner"], v["name"]) != ("o", "r"):
            return self.no_repo()
        return {"data": {"repository": {
            "id": "R1", "labels": page(list(self.labels.values()), v)}}}

    def Issue(self, v):
        issue = self.issues.get(v["number"])
        if not issue or issue["repo"] != "o/r":
            return {"data": {"repository": {"issue": None}},
                    "errors": [{"type": "NOT_FOUND", "path": ["repository", "issue"],
                                "message": "Could not resolve to an Issue"}]}
        return {"data": {"repository": {"issue": self.full(issue)}}}

    def Issues(self, v):
        found = [self.full(i) for i in self.issues.values() if i["repo"] == "o/r"]
        return {"data": {"repository": {"issues": page(found, v)}}}

    def Comments(self, v):
        return {"data": {"node": {"comments": page(self.by_id(v["id"])["comments"], v)}}}

    def CreateIssue(self, v):
        number = len(self.issues) + 1
        parent = v["input"].get("parentIssueId")
        assert v["input"]["repositoryId"] == "R1"
        self.issues[number] = {
            "id": f"I{number}", "number": number, "repo": "o/r", "state": "OPEN",
            "stateReason": None, "labels": [], "comments": [], "title": v["input"]["title"],
            "body": v["input"]["body"].replace("\n", "\r\n"),
            "parent": self.by_id(parent)["number"] if parent else None}
        return {"data": {"createIssue": {"issue": {"number": number}}}}

    def UpdateIssue(self, v):
        self.by_id(v["id"])["body"] = v["body"]
        return {"data": {"updateIssue": {"clientMutationId": None}}}

    def AddComment(self, v):
        self.comment(self.by_id(v["id"])["number"], v["body"], self.author)
        return {"data": {"addComment": {"clientMutationId": None}}}

    def AddLabels(self, v):
        names = [n for n, label in self.labels.items() if label["id"] in v["labels"]]
        assert len(names) == len(v["labels"])
        self.by_id(v["id"])["labels"] += names
        return {"data": {"addLabelsToLabelable": {"clientMutationId": None}}}

    def RemoveLabels(self, v):
        issue = self.by_id(v["id"])
        issue["labels"] = [n for n in issue["labels"] if self.labels[n]["id"] not in v["labels"]]
        return {"data": {"removeLabelsFromLabelable": {"clientMutationId": None}}}

    def CloseIssue(self, v):
        issue = self.by_id(v["id"])
        assert issue["state"] == "OPEN"  # closing a closed issue may not change the reason
        issue.update(state="CLOSED", stateReason=v["reason"])
        return {"data": {"closeIssue": {"clientMutationId": None}}}

    def ReopenIssue(self, v):
        self.by_id(v["id"]).update(state="OPEN", stateReason="REOPENED")
        return {"data": {"reopenIssue": {"clientMutationId": None}}}

    def CreateLabel(self, v):
        assert v["input"]["name"].lower() not in {n.lower() for n in self.labels}
        assert re.fullmatch("[0-9a-f]{6}", v["input"]["color"])
        self.add_label(v["input"]["name"])
        return {"data": {"createLabel": {"clientMutationId": None}}}


# --- Linear ----------------------------------------------------------------

STATES = [("Backlog", "backlog"), ("Todo", "unstarted"), ("In Progress", "started"),
          ("Done", "completed"), ("Canceled", "canceled"), ("Duplicate", "duplicate"),
          ("In Review", "started"), ("Blocked", "started")]


class FakeLinear(Fake):
    """Stands in for urlopen, for a workspace with teams Widgets and Other."""

    def __init__(self):
        super().__init__()
        self.teams = {"T1": "Widgets", "T2": "Other"}
        self.keys = {"T1": "ABC", "T2": "OTH"}
        self.states, self.issues, self.labels = [], {}, []
        self.set_states(STATES)

    def set_states(self, states, team="T1"):
        self.states = [s for s in self.states if s["team"] != team] + [
            {"id": f"S-{team}-{name}", "name": name, "type": kind, "position": place,
             "team": team} for place, (name, kind) in enumerate(states)]

    def urlopen(self, request, timeout):
        assert request.full_url == "https://api.linear.app/graphql"
        assert request.get_header("Authorization") == "lin_test_key" and timeout
        return io.BytesIO(json.dumps(self.answer(json.loads(request.data))).encode())

    # helpers for tests

    def add(self, team="T1", title="Other", parent=None, state="Backlog"):
        number = sum(i["team"] == team for i in self.issues.values()) + 1
        issue = {"id": f"uuid-{team}-{number}", "identifier": f"{self.keys[team]}-{number}",
                 "team": team, "title": title, "description": "", "parent": parent,
                 "state": f"S-{team}-{state}", "labels": [], "comments": [], "trashed": None}
        self.issues[issue["id"]] = issue
        return issue

    def get(self, identifier):
        return next(i for i in self.issues.values() if i["identifier"] == identifier)

    def comment(self, identifier, body, external=False):
        self.get(identifier)["comments"].append({
            "body": body, "createdAt": self.time(),
            "externalUser": {"id": "E1"} if external else None})

    def add_label(self, name, team="T1"):
        self.labels.append({"id": f"L{next(self.ids)}", "name": name,
                            "team": {"id": team} if team else None})

    def state_of(self, issue):
        state = next(s for s in self.states if s["id"] == issue["state"])
        return {k: state[k] for k in ("id", "name", "type")}

    def shape(self, issue):
        parent = self.issues.get(issue["parent"])
        return {"id": issue["id"], "identifier": issue["identifier"], "title": issue["title"],
                "description": issue["description"] or None,
                "url": f"https://linear.app/x/issue/{issue['identifier']}",
                "trashed": issue["trashed"], "team": {"id": issue["team"]},
                "state": self.state_of(issue),
                "labels": {"nodes": [{"id": l["id"], "name": l["name"]}
                                     for l in self.labels if l["id"] in issue["labels"]]},
                "parent": {"identifier": parent["identifier"]} if parent else None}

    # operations

    def Team(self, v):
        return {"data": {"teams": {"nodes": [
            {"id": team, "states": {"nodes": [s for s in self.states if s["team"] == team][::-1]}}
            for team, name in self.teams.items() if name == v["name"]]}}}

    def Issue(self, v):
        for issue in self.issues.values():
            if v["id"] in (issue["id"], issue["identifier"]):
                return {"data": {"issue": self.shape(issue)}}
        return {"data": None, "errors": [{"message": "Entity not found: Issue"}]}

    def Issues(self, v):
        where = v["filter"]
        if "team" in where:
            team = where["team"]["id"]["eq"]
            found = [i for i in self.issues.values() if i["team"] == team]
        elif "id" in where["parent"]:
            found = [i for i in self.issues.values() if i["parent"] == where["parent"]["id"]["eq"]]
        else:
            team = where["parent"]["team"]["id"]["eq"]
            found = [i for i in self.issues.values()
                     if i["parent"] and self.issues[i["parent"]]["team"] == team]
        newest_first = [self.shape(i) for i in reversed(found)]
        return {"data": {"issues": page(newest_first, v)}}

    def Comments(self, v):
        where = v["filter"]["issue"]
        text = v["filter"].get("body", {}).get("contains", "")
        found = [{**c, "issue": {"identifier": i["identifier"]}}
                 for i in self.issues.values() for c in i["comments"]
                 if text in c["body"] and (i["id"] == where["id"]["eq"] if "id" in where
                                           else i["team"] == where["team"]["id"]["eq"])]
        return {"data": {"comments": page(found[::-1], v)}}

    def Labels(self, v):
        return {"data": {"issueLabels": page(
            [l for l in self.labels if l["name"].lower().startswith(v["start"])], v)}}

    def CreateIssue(self, v):
        given = v["input"]
        issue = self.add(given["teamId"], given["title"], given.get("parentId"))
        assert given["stateId"] in {s["id"] for s in self.states}
        issue.update(description=given["description"], state=given["stateId"])
        return {"data": {"issueCreate": {"success": True,
                                         "issue": {"identifier": issue["identifier"]}}}}

    def UpdateIssue(self, v):
        issue, given = self.issues[v["id"]], v["input"]
        assert set(given) <= {"description", "stateId", "addedLabelIds", "removedLabelIds"}
        issue["description"] = given.get("description", issue["description"])
        issue["state"] = given.get("stateId", issue["state"])
        issue["labels"] = [l for l in issue["labels"] if l not in given.get("removedLabelIds", [])]
        issue["labels"] += given.get("addedLabelIds", [])
        return {"data": {"issueUpdate": {"success": True}}}

    def AddComment(self, v):
        self.comment(self.issues[v["input"]["issueId"]]["identifier"], v["input"]["body"])
        return {"data": {"commentCreate": {"success": True}}}

    def CreateLabel(self, v):
        assert re.fullmatch("#[0-9a-f]{6}", v["input"]["color"])
        self.add_label(v["input"]["name"], v["input"]["teamId"])
        return {"data": {"issueLabelCreate": {"success": True}}}


def http_error(code, message="nope"):
    body = json.dumps({"errors": [{"message": message}]}).encode()
    return urllib.error.HTTPError("https://api.linear.app/graphql", code, message, {},
                                  io.BytesIO(body))
