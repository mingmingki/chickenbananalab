#!/usr/bin/env bash
# Deploy origin/main on the web server. The GitHub "Deploy" workflow pipes this file into
# `bash -s` over SSH, after a few `export DEPLOY_...=...` lines. It can also be run by hand on
# the server: `bash deploy/remote_deploy.sh`.
#
# Steps: fetch -> wait for running quantity analyses -> fast-forward -> pip (only when
# requirements.txt changed) -> manage.py check -> migrate -> collectstatic -> restart -> health.
# Anything that fails before the restart puts the old commit back and leaves the running site
# alone. A failed health check after the restart puts the old commit back and restarts again,
# unless this deploy applied a migration (then it stops and says so).
#
# Settings (all optional):
#   DEPLOY_PATH              checkout on the server (default: the service's WorkingDirectory,
#                            else ~/chickenbananalab)
#   DEPLOY_BRANCH            default main
#   DEPLOY_SERVICE           systemd unit to restart (default gunicorn)
#   DEPLOY_PYTHON            python of the site's virtualenv (default: next to the gunicorn in
#                            the unit's ExecStart, else venv/.venv/env in DEPLOY_PATH, else python3)
#   DEPLOY_HEALTH_URL        page that must answer (any status below 500) after the restart;
#                            skipped when empty or when it does not answer before the restart
#   DEPLOY_JOB_WAIT_MINUTES  how long to wait for running quantity analyses (default 20)
#   DEPLOY_POLL_SECONDS      how often to ask while waiting (default 30)
#   DEPLOY_FORCE             1: restart even when the checkout is already up to date

main() {
    set -uo pipefail

    log() { printf '[deploy %s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
    fail() { printf '[deploy %s] FAILED: %s\n' "$(date '+%H:%M:%S')" "$*" >&2; exit 1; }

    local branch="${DEPLOY_BRANCH:-main}"
    local service="${DEPLOY_SERVICE:-gunicorn}"
    local wait_minutes="${DEPLOY_JOB_WAIT_MINUTES:-20}"
    local poll="${DEPLOY_POLL_SECONDS:-30}"
    local health_url="${DEPLOY_HEALTH_URL:-}"

    case "$wait_minutes" in ''|*[!0-9]*) fail "DEPLOY_JOB_WAIT_MINUTES must be a whole number" ;; esac
    case "$poll" in ''|*[!0-9]*|0) fail "DEPLOY_POLL_SECONDS must be a positive whole number" ;; esac

    # The unit's ExecStart and WorkingDirectory say where the site runs.
    local unit_exec="" unit_dir=""
    if command -v systemctl >/dev/null 2>&1; then
        unit_exec="$(systemctl show -p ExecStart --value "$service" 2>/dev/null | sed -n 's/.*path=\([^ ;]*\).*/\1/p' | head -n 1)"
        unit_dir="$(systemctl show -p WorkingDirectory --value "$service" 2>/dev/null | head -n 1)"
    fi

    local path="${DEPLOY_PATH:-}"
    # A literal ~ comes through quoted from the workflow; expand it here.
    # shellcheck disable=SC2088
    case "$path" in "~") path="$HOME" ;; "~/"*) path="$HOME/${path#\~/}" ;; esac
    if [ -z "$path" ]; then
        if [ -n "$unit_dir" ] && [ -d "$unit_dir/.git" ]; then path="$unit_dir"; else path="$HOME/chickenbananalab"; fi
    fi
    [ -d "$path/.git" ] || fail "no git checkout at $path (set the DEPLOY_PATH variable)"
    cd "$path" || fail "cannot enter $path"

    local py="${DEPLOY_PYTHON:-}"
    if [ -z "$py" ]; then
        local candidates=() candidate
        case "${unit_exec##*/}" in gunicorn*) candidates+=("${unit_exec%/*}/python") ;; esac
        candidates+=("$path/venv/bin/python" "$path/.venv/bin/python" "$path/env/bin/python")
        for candidate in "${candidates[@]}"; do
            if [ -x "$candidate" ]; then py="$candidate"; break; fi
        done
        [ -n "$py" ] || py="python3"
    fi
    command -v "$py" >/dev/null 2>&1 || fail "no python at '$py' (set the DEPLOY_PYTHON variable)"

    log "checkout $path, branch $branch, service $service, python $py"

    # Only one deploy at a time on this server.
    if command -v flock >/dev/null 2>&1; then
        exec 9>"${TMPDIR:-/tmp}/chickenbananalab-deploy.lock"
        flock -w 600 9 || fail "another deploy is still running"
    fi

    local current
    current="$(git symbolic-ref --quiet --short HEAD || true)"
    [ "$current" = "$branch" ] || fail "the checkout is on '${current:-detached HEAD}', not '$branch'; nothing was changed"

    git fetch --quiet origin "$branch" || fail "git fetch failed; nothing was changed"
    local old new
    old="$(git rev-parse HEAD)"
    new="$(git rev-parse "origin/$branch")"
    if [ "$old" = "$new" ] && [ "${DEPLOY_FORCE:-0}" != "1" ]; then
        log "already at $(git log -1 --format='%h %s' "$new"); nothing to do"
        exit 0
    fi
    git merge-base --is-ancestor "$old" "$new" \
        || fail "the server has commits that are not on origin/$branch; nothing was changed"

    # quantity_running_jobs prints "N running quantity analysis(es)" and exits 1 when N > 0.
    running_jobs() {
        local out status count
        out="$("$py" manage.py quantity_running_jobs 2>&1)"
        status=$?
        count="$(printf '%s\n' "$out" | sed -n 's/^\([0-9][0-9]*\) running quantity analysis.*/\1/p' | tail -n 1)"
        if [ -z "$count" ]; then
            printf '%s\n' "$out" >&2
            return 2
        fi
        if [ "$count" != "0" ]; then printf '%s\n' "$out"; return 1; fi
        [ "$status" -eq 0 ] || { printf '%s\n' "$out" >&2; return 2; }
        return 0
    }

    wait_for_jobs() {
        local deadline=$(( $(date +%s) + wait_minutes * 60 ))
        while :; do
            running_jobs
            case $? in
                0) return 0 ;;
                2) log "could not ask manage.py quantity_running_jobs"; return 2 ;;
            esac
            if [ "$(date +%s)" -ge "$deadline" ]; then
                log "quantity analyses are still running after $wait_minutes min"
                return 1
            fi
            log "waiting ${poll}s for running quantity analyses to finish"
            sleep "$poll"
        done
    }

    wait_for_jobs || fail "not deployed: running quantity analyses did not finish, or could not be checked; nothing was changed"

    log "updating $(git rev-parse --short "$old") -> $(git rev-parse --short "$new")"
    git merge --ff-only --quiet "$new" || fail "git could not fast-forward (local changes in the way?); nothing was changed"

    local migrated=0 restarted=0

    rollback() {
        log "putting back $(git rev-parse --short "$old")"
        if ! git reset --keep "$old"; then
            log "git reset --keep $old failed; the checkout is still at $(git rev-parse --short HEAD)"
            return 1
        fi
        "$py" manage.py collectstatic --noinput >/dev/null 2>&1 || log "collectstatic after rollback failed"
        if [ "$restarted" = "1" ]; then
            sudo -n systemctl restart "$service" || { log "restart after rollback failed"; return 1; }
            log "restarted $service on the old commit"
            if [ -n "$health_url" ]; then
                sleep 3
                if page_ok; then log "$health_url answers again"; else log "$health_url still does not answer"; fi
            fi
        fi
        return 0
    }

    abort() {
        printf '[deploy %s] FAILED: %s\n' "$(date '+%H:%M:%S')" "$*" >&2
        if [ "$migrated" = "1" ]; then
            log "this deploy applied a migration, so the code is left at $(git rev-parse --short HEAD); fix it forward"
        else
            rollback || true
        fi
        exit 1
    }

    if git diff --name-only "$old" "$new" | grep -qx -e 'requirements.txt'; then
        log "requirements.txt changed: pip install"
        "$py" -m pip install --quiet --disable-pip-version-check -r requirements.txt || abort "pip install failed"
    fi

    "$py" manage.py check --fail-level ERROR || abort "manage.py check failed"

    if ! "$py" manage.py migrate --check >/dev/null 2>&1; then
        log "applying migrations"
        migrated=1
        "$py" manage.py migrate --noinput || abort "migrate failed"
    fi

    "$py" manage.py collectstatic --noinput | tail -n 1 || abort "collectstatic failed"

    # An analysis may have started since the first check.
    wait_for_jobs || abort "an analysis started during the deploy and did not finish"

    # The page check only counts if the page answers now, before the restart.
    page_status() { curl -sS -L -o /dev/null -w '%{http_code}' --max-time 20 "$health_url" 2>/dev/null || true; }
    page_ok() { local code; code="$(page_status)"; [ "${code:-000}" -ge 200 ] 2>/dev/null && [ "$code" -lt 500 ]; }
    if [ -n "$health_url" ]; then
        if ! command -v curl >/dev/null 2>&1; then
            log "curl is not installed; skipping the page check"
            health_url=""
        elif ! page_ok; then
            log "$health_url does not answer from the server even before the restart; skipping the page check"
            health_url=""
        fi
    fi

    log "restarting $service"
    sudo -n systemctl restart "$service" \
        || abort "could not restart $service (needs passwordless sudo for: systemctl restart $service)"
    restarted=1

    local tries=0
    until systemctl is-active --quiet "$service"; do
        tries=$((tries + 1))
        [ "$tries" -lt 10 ] || abort "$service is not active after the restart"
        sleep 2
    done

    if [ -n "$health_url" ]; then
        tries=0
        until page_ok; do
            tries=$((tries + 1))
            [ "$tries" -lt 10 ] || abort "$health_url did not answer after the restart"
            sleep 3
        done
        log "$health_url answers"
    fi

    log "deployed $(git log -1 --format='%h %s')"
}

main "$@" </dev/null
exit $?
