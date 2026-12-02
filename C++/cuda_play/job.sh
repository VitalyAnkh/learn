#!/bin/bash
# ============ 作业管理（比直接敲 hfai 顺手，状态解析做了防截断）============
# 用法：
#   ./job.sh status [任务名]        # 看表格
#   ./job.sh logs   [任务名]        # 一次性打印日志
#   ./job.sh follow [任务名]        # 持续跟日志
#   ./job.sh wait   [任务名] [分钟] # 等它到终态（默认 30 分钟），结束时自动打日志
#   ./job.sh stop   [任务名]        # 停止/取消
set -uo pipefail
CMD=${1:-status}; shift || true
LASTF="$(dirname "$0")/.last_task_name"
NAME=${1:-}; shift || true
[ -z "$NAME" ] && { [ -f "$LASTF" ] && NAME=$(cat "$LASTF") || NAME=cuda-learn; }
MAXMIN=${1:-30}
run() { ssh dev "bash -lc '$*'"; }

# 状态取前缀（hfai 的表格会把 waiting_schedule 截断成 waiting_…）
state() {
  run "hfai status $NAME 2>/dev/null" | grep -oE "waiting|building|running|succeeded|failed|stopped|canceled" | tail -1
}

case "$CMD" in
  status) run "hfai status $NAME";;
  logs)   run "hfai logs $NAME";;
  follow) run "hfai logs -f $NAME";;
  stop)   run "hfai stop $NAME";;
  wait)
    echo "等待任务 $NAME（最多 ${MAXMIN} 分钟，每 20s 查一次）"
    for i in $(seq 1 $((MAXMIN * 3))); do
      S=$(state)
      printf '[%3d] %-10s %s\n' "$i" "${S:-unknown}" "$(date +%H:%M:%S)"
      case "$S" in
        succeeded|failed|stopped|canceled) echo "→ 终态: $S"; break;;
      esac
      sleep 20
    done
    echo; echo "===== 日志 ====="; run "hfai logs $NAME" | grep -vE "^\||^\+|^=" | tail -60
    ;;
  *) sed -n '2,12p' "$0"; exit 1;;
esac
