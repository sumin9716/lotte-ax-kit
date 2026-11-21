#!/bin/bash
# 팀 세션(ax-team)을 터미널 창으로 연다. 더블클릭해도 된다.
exec tmux attach -t "${1:-ax-team}"
