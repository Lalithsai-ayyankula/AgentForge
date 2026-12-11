# AgentForge v1.0.0 release candidate

V1.0 targets an authorized repository and a trusted local operator or team. The supported release path uses direct model providers. The optional Gateway requires a compatible sibling checkout for strict per-request budgeting. The controlled Docker evaluator is suitable for benchmark and trusted-repository use.

## Validation and evidence

The release checklist, exact local test counts and known blockers are in [Release validation](docs/RELEASE_VALIDATION.md). The [portfolio benchmark export](docs/portfolio/benchmark-evidence.json) contains selected, sanitized historical rows and source manifest fingerprints. Original artifacts remain in their existing local locations.

## Before publishing

- Choose the repository destination and review the staged file list for sensitive material.
- Choose a license if the project will be distributed under open-source terms. No license has been selected.
- Confirm the published README and screenshots describe the controlled scope and scripted local demonstration.
- Keep draft PR #1 separate from the release.

After review, run the following from the repository root. The current workspace has neither a commit nor an AgentForge remote. Configure your intended GitHub repository as `origin` first. Run the publishing steps only once you authorize them and have confirmed the branch name and destination.

```powershell
git status --short
git add -- .
git diff --cached --stat
git diff --cached --check
git commit -m "Prepare AgentForge v1.0.0"
git push -u origin HEAD
git tag -a v1.0.0 -m "AgentForge v1.0.0"
git push origin v1.0.0
gh release create v1.0.0 --verify-tag --draft --title "AgentForge v1.0.0" --notes-file RELEASE_NOTES.md
```

Review the draft in GitHub before publishing it.
