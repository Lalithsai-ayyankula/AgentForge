from backend.app import repository


def test_publish_preserves_pinned_file_mode_and_reuses_draft(monkeypatch):
    monkeypatch.setattr(repository, "app_token", lambda: "test-token")
    github = repository.GitHub("owner/demo")
    calls = []
    draft = {"number": 1, "html_url": "https://github.com/owner/demo/pull/1", "state": "open", "draft": True}
    replies = iter([
        [], {"tree": {"sha": "base-tree"}},
        {"truncated": False, "tree": [{"path": "inventory.py", "type": "blob", "mode": "100755"}]},
        {"sha": "new-tree"}, None, {"sha": "new-commit"}, {}, draft, [draft],
    ])

    def call(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return next(replies)

    monkeypatch.setattr(github, "call", call)
    task = {"run_id": "run", "base": "base-commit", "title": "Demo fix", "specification": {},
            "artifact_digest": "digest", "final_approval": {},
            "artifact": {"edits": [{"path": "inventory.py", "content": "updated"}],
                         "summary": "Fix", "verification": [], "review": {}, "usage": [], "duration_seconds": 1}}
    assert github.publish("main", task) == draft
    assert github.publish("main", task) == draft
    tree = next(kwargs["data"] for method, path, kwargs in calls if (method, path) == ("POST", "/git/trees"))
    assert tree == {"base_tree": "base-tree", "tree": [
        {"path": "inventory.py", "mode": "100755", "type": "blob", "content": "updated"},
    ]}
    assert sum((method, path) == ("POST", "/pulls") for method, path, _ in calls) == 1
