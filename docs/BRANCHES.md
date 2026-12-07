# Branch model

This repository uses **two long-lived branches that share the same application
code**. They differ only in settings (environment / configuration), not in
application logic.

| Branch        | Purpose                                                         |
|---------------|-----------------------------------------------------------------|
| `main`        | The AWS cloud version. All development lands here.              |
| `onprem-beta` | Exactly what runs on the on-prem server.                        |

## How changes flow

- **All work targets `main`.** Create a `feature/*` branch, open a pull request
  into `main`, and merge it after CI passes.
- **`onprem-beta` is only ever updated by a pull request from `main`.** Never
  commit directly to `onprem-beta`; never open a feature PR against it. When the
  on-prem server needs the latest changes, open a `main -> onprem-beta` PR and
  merge it.

Because both branches hold the same application code, a
`git diff origin/onprem-beta origin/main -- frontend backend` should show only
intended, settings-independent differences.

## Updating the on-prem server

The server's application folder is a plain `git` checkout of `onprem-beta`.
To update it, pull the branch and then do only the steps that apply to what
actually changed:

```sh
# 1. Get the latest on-prem code (fast-forward only — never a merge commit).
git pull --ff-only

# 2. If anything under frontend/ changed: rebuild the front end.
#    (No restart is needed after a rebuild.)
cd frontend
npm install
npm run build-govmap

# 3. If backend/requirements.txt changed: install Python dependencies.
backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# 4. If anything else under backend/ changed: restart the API on port 30886.
#    The watchdog restarts it automatically.
```

Run each step only when its condition is met. If nothing under `frontend/` or
`backend/` changed, no action beyond `git pull --ff-only` is required.
