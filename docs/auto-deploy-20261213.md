# Auto-deploy on merge to main — 2026-12-13

Every push to `main` now runs the **Deploy** workflow (`.github/workflows/deploy.yml`). It connects to the web server over SSH and runs `deploy/remote_deploy.sh` there. The Actions tab also has a **Run workflow** button: it deploys by hand, and its **force** option restarts the server even when nothing changed.

Until the three required secrets are set, every run is skipped with a notice, so nothing happens on the server.

## What the server does
1. `git fetch`. The server checkout must be on `main` with no commits of its own.
2. **Waits for analyses:** `manage.py quantity_running_jobs` is asked every 30 s, for up to 20 min. If analyses are still running at the end, nothing is changed and the run fails, so it can be run again later.
3. **Fast-forwards to `origin/main`.** Local edits in the way stop the deploy before anything changes.
4. **`pip install -r requirements.txt`,** only when `requirements.txt` changed.
5. **`manage.py check`.** If it fails, the old commit is put back and the running site is not touched.
6. **`manage.py migrate --noinput`,** only when there are unapplied migrations.
7. **`manage.py collectstatic --noinput`.**
8. **Restart:** asks about running analyses once more, then runs `sudo -n systemctl restart gunicorn`.
9. **Health check:** `systemctl is-active`. The page check then asks the site's home page for any status below 500. The page check runs only if the page answered before the restart.
   - If either check fails, the old commit is put back and gunicorn is restarted again.
   - This does not happen when the deploy applied a migration. Then the run stops and says so, and the fix goes forward in a new commit.

### How the script finds things
- **Checkout:** the gunicorn unit's `WorkingDirectory`, else `~/chickenbananalab`.
- **Python:** the one next to the unit's `gunicorn`, else `venv`, `.venv` or `env` in the checkout, else `python3`.

Both can be set with the variables below. The script can also be run by hand on the server: `bash deploy/remote_deploy.sh`.

## One-time setup
### On the server, as the user that owns the checkout
```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/github_deploy -C github-actions-deploy
echo "restrict $(cat ~/.ssh/github_deploy.pub)" >> ~/.ssh/authorized_keys
sudo -n systemctl is-active gunicorn && echo "sudo ok"
```
If the last line asks for a password or fails, allow the restart without one:
```bash
echo "$USER ALL=(root) NOPASSWD: /usr/bin/systemctl restart gunicorn" | sudo tee /etc/sudoers.d/github-deploy
sudo chmod 440 /etc/sudoers.d/github-deploy && sudo visudo -c
```

### In the GitHub repo
Go to **Settings → Secrets and variables → Actions**.

**Secrets:**

| Secret | Value |
|---|---|
| `DEPLOY_HOST` | the server's IP or SSH host name, the one used to SSH in today |
| `DEPLOY_USER` | the SSH user, for example `ubuntu` |
| `DEPLOY_SSH_KEY` | the whole content of `~/.ssh/github_deploy`, the private key |
| `DEPLOY_PORT` | optional, default 22 |
| `DEPLOY_KNOWN_HOSTS` | optional but recommended: the line the first run prints under "Server key not pinned" |

After `DEPLOY_SSH_KEY` is saved, delete `~/.ssh/github_deploy` from the server. Keep the `.pub` file.

**Variables (all optional):**

| Variable | Default |
|---|---|
| `DEPLOY_PATH` | the unit's `WorkingDirectory`, else `~/chickenbananalab` |
| `DEPLOY_SERVICE` | `gunicorn` |
| `DEPLOY_PYTHON` | found as described above |
| `DEPLOY_HEALTH_URL` | `https://www.abchickend.com/` |
| `DEPLOY_JOB_WAIT_MINUTES` | `20` |

## Tests
- **Simulated server:** `deploy/remote_deploy.sh` was run against a local origin and server checkout, with the real Django `manage.py`. `systemctl`, `sudo` and the page check were stubs. These cases were run:
  - normal deploy
  - already up to date
  - an analysis running past the wait
  - an analysis finishing during the wait
  - a syntax error, which put the old commit back with no restart
  - the page failing after the restart, which put the old commit back and restarted again
  - a migration followed by a page failure, which stopped with no rollback
  - a local edit in the way
  - a `requirements.txt` change
  - the page not answering before the restart
  - `~/` in `DEPLOY_PATH`
  - forced restart
- **Over real SSH:** the workflow's own steps were run against a local `sshd`. This covered a pinned host key, a wrong host key (refused) and the first-seen host key.
- **Lint:** `actionlint` and `shellcheck` pass.
- **Not run on GitHub or on the real server yet.**
