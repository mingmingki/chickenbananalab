"""Apple 로그인 설정을 환경 값에서 읽는다. 하나라도 없으면 꺼 둔다."""

from pathlib import Path


def apple_app(env):
    """allauth가 쓰는 모양. 없거나 읽을 수 없으면 None."""
    client, team, key_id, file = (
        (env.get("APPLE_LOGIN_" + name) or "").strip() for name in ("CLIENT_ID", "TEAM_ID", "KEY_ID", "KEY_FILE")
    )
    if not (client and team and key_id and file):
        return None
    try:
        key = Path(file).expanduser().read_text(encoding="ascii")
    except (OSError, ValueError):
        return None
    if "PRIVATE KEY" not in key:
        return None
    # allauth에서 secret은 키 ID, key는 팀 ID다.
    return {"client_id": client, "secret": key_id, "key": team, "settings": {"certificate_key": key}}
