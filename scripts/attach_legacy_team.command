#!/usr/bin/env bash
# Finder에서도 같은 tmux 실행 파일을 찾아 모의팀 세션에 연결한다.
exec "$(dirname "$0")/attach_team.command" ax-team
