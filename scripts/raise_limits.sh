#!/usr/bin/env bash
# Codex 하위 에이전트를 1000개까지 돌릴 수 있게 macOS의 프로세스 수·열린 파일 수 한도를 올린다(관리자 암호 필요).
#   sudo bash scripts/raise_limits.sh          # 올리고, 재부팅 뒤에도 유지
#   sudo bash scripts/raise_limits.sh --undo   # macOS 기본값으로 되돌림
#   bash scripts/raise_limits.sh --status      # 지금 값만 보기(암호 필요 없음)
# 바꾼 뒤 새로 여는 터미널부터 적용된다. 이미 떠 있는 Codex·터미널은 닫았다 다시 열 것.
set -euo pipefail

LABEL=com.lotteax.agent-limits
PLIST=/Library/LaunchDaemons/$LABEL.plist

# 에이전트 1000개 × (셸 1 + 명령 1~2) + 평소 떠 있는 프로세스 약 500 을 넉넉히 덮는 값
MAXPROC=4096; MAXPROC_PER_USER=4000
MAXFILES=524288; MAXFILES_PER_PROC=262144

status() {
  sysctl kern.maxproc kern.maxprocperuid kern.maxfiles kern.maxfilesperproc
  launchctl limit maxproc; launchctl limit maxfiles
  echo "지금 떠 있는 프로세스: $(ps -A | wc -l | tr -d ' ')개"
  [ -f "$PLIST" ] && echo "재부팅 뒤 유지 설정: 있음 ($PLIST)" || echo "재부팅 뒤 유지 설정: 없음"
}

apply() {  # $1 maxproc $2 per-user $3 maxfiles $4 per-proc $5 maxfiles 기본 soft
  sysctl -w kern.maxproc="$1" >/dev/null || { echo "kern.maxproc=$1 이 거부됐어요(이 맥의 상한보다 큼)."; exit 1; }
  sysctl -w kern.maxprocperuid="$2" kern.maxfiles="$3" kern.maxfilesperproc="$4" >/dev/null
  launchctl limit maxproc "$2" "$1"
  launchctl limit maxfiles "$5" "$3"
}

case "${1:-}" in
  --status) status; exit 0 ;;
esac
[ "$(id -u)" = 0 ] || { echo "관리자 권한이 필요해요: sudo bash scripts/raise_limits.sh ${1:-}"; exit 1; }

if [ "${1:-}" = --undo ]; then
  launchctl bootout system "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  apply 2000 1333 30720 10240 256
  echo "macOS 기본값으로 되돌렸어요."; status; exit 0
fi

apply $MAXPROC $MAXPROC_PER_USER $MAXFILES $MAXFILES_PER_PROC $MAXFILES_PER_PROC

# 재부팅 때마다 같은 값을 다시 넣는 시스템 작업
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/bin/sh</string><string>-c</string>
    <string>sysctl -w kern.maxproc=$MAXPROC kern.maxprocperuid=$MAXPROC_PER_USER kern.maxfiles=$MAXFILES kern.maxfilesperproc=$MAXFILES_PER_PROC; launchctl limit maxproc $MAXPROC_PER_USER $MAXPROC; launchctl limit maxfiles $MAXFILES_PER_PROC $MAXFILES</string>
  </array>
  <key>RunAtLoad</key><true/>
</dict></plist>
EOF
chown root:wheel "$PLIST"; chmod 644 "$PLIST"
launchctl bootout system "$PLIST" 2>/dev/null || true
launchctl bootstrap system "$PLIST"

echo "한도를 올렸어요. 새로 여는 터미널부터 적용돼요(떠 있는 Codex 창은 닫았다 다시 열기)."
status
