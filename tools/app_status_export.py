#!/usr/bin/env python3
"""맥에 있는 앱 폴더들의 개발 상황을 모아 AI 비즈니스 센터로 보낸다.

이름, 버전, 빌드, 브랜치, 최근 커밋 시각과 개수만 읽는다. 코드, 커밋 내용, 폴더 경로는 담지 않고
저장소에 아무것도 쓰지 않는다.

  python3 tools/app_status_export.py 앱폴더... > app-status.json   # 파일로 만들어 화면에서 올리기
  python3 tools/app_status_export.py 앱폴더... --send              # 바로 보내기(ABCHICKEND_APP_STATUS_KEY 필요)
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINT = "https://www.abchickend.com/api/business-center/app-status/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def git(folder, *args):
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(folder), *args], capture_output=True, text=True, timeout=30)
    return result.stdout.strip() if result.returncode == 0 else ""


def setting(folder, name):
    """Xcode 설정에서 값을 찾는다. 앱 대상이 여럿이면 가장 많이 나온 값을 쓴다."""
    files = [*folder.glob("project.yml"), *folder.glob("*.xcodeproj/project.pbxproj"), *folder.glob("Configuration/*.xcconfig")]
    values = []
    for path in files:
        values += re.findall(rf"\b{name}\s*[:=]\s*\"?([0-9][0-9A-Za-z.]*)", path.read_text("utf-8", errors="ignore"))
    return max(set(values), key=values.count) if values else ""


def app_name(folder):
    # 작업용 복사본(…-build4)은 같은 앱으로 본다.
    name = re.sub(r"(?i)^abchickend[-_]|[-_]build\d+$", "", folder.name)
    return re.sub(r"[-_]+", " ", name).strip().upper()


def read_app(folder):
    return {
        "name": app_name(folder), "version": setting(folder, "MARKETING_VERSION"), "build": setting(folder, "CURRENT_PROJECT_VERSION"),
        "branch": git(folder, "branch", "--show-current"), "last_commit_at": git(folder, "log", "-1", "--format=%cI"),
        "commits_7d": len(git(folder, "log", "--since=7.days", "--format=%h").splitlines()),
        "uncommitted": len(git(folder, "status", "--porcelain").splitlines()),
    }


def main():
    parser = argparse.ArgumentParser(description="앱 개발 상황 모으기")
    parser.add_argument("folders", nargs="+", type=Path, help="앱 저장소 폴더")
    parser.add_argument("--send", action="store_true", help="센터로 바로 보내기")
    args = parser.parse_args()
    apps = {}
    for folder in args.folders:
        if (folder / ".git").exists() and git(folder, "log", "-1", "--format=%h"):
            app = read_app(folder)
            # 같은 앱의 폴더가 여럿이면 가장 최근에 작업한 것을 쓴다.
            known = apps.get(app["name"])
            if known is None or datetime.fromisoformat(known["last_commit_at"]) < datetime.fromisoformat(app["last_commit_at"]):
                apps[app["name"]] = app
        else:
            print(f"건너뜀(저장소 아님): {folder.name}", file=sys.stderr)
    if not apps:
        sys.exit("앱 저장소를 찾지 못했습니다.")
    payload = {"version": 1, "observed_at": datetime.now(timezone.utc).isoformat(), "apps": sorted(apps.values(), key=lambda a: a["name"])}
    if not args.send:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return
    key = os.environ.get("ABCHICKEND_APP_STATUS_KEY", "")
    if len(key) < 32:
        sys.exit("ABCHICKEND_APP_STATUS_KEY(32자 이상)가 필요합니다.")
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    request = Request(ENDPOINT, data=body, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "ABCHICKEND-AppStatus/1.0",
        "X-ABCHICKEND-App-Signature": hmac.new(key.encode(), body, hashlib.sha256).hexdigest()})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        print(f"보냄: 앱 {len(apps)}개 · 응답 {response.status}")


if __name__ == "__main__":
    main()
