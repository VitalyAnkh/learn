#!/bin/bash
# 在训练池的 GPU 节点上拿一个**交互 shell**（不用写完整作业也能调 CUDA）
#   原理：提交一个只 sleep 的作业 → hfai ssh 进去 → 退出时自动 stop
# 用法: ./gpu-shell.sh [名字] [组] [分钟数]
#   例: ./gpu-shell.sh dbg-b200 hg_all.hg_f3_search_service_g 60
# ⚠️ 会占用 1 个节点若干分钟；这是公共资源，用完脚本会自动 stop。
set -uo pipefail
NAME=${1:-dbg-gpu}
GROUP=${2:-hg_all.hg_f3_search_service_g}
MIN=${3:-60}
REMOTE=/weka-hg/prod/deepseek/permanent/zqzhengquan/private/code/cuda_play

echo "== 提交占位作业 $NAME（组 $GROUP，$MIN 分钟后自动退出）=="
ssh dev "cd $REMOTE && . ~/hfai-env.sh && hfai bash keepalive.sh -- --nodes 1 -g $GROUP -i ubuntu2404-cu131 --name $NAME" 2>&1 | tail -3

echo "== 等它调度到节点 =="
for i in $(seq 1 90); do
  S=$(ssh dev "bash -lc 'hfai status $NAME 2>/dev/null'" | grep -oE "waiting|building|running|succeeded|failed" | tail -1)
  echo "  [$i] ${S:-unknown}"
  [ "$S" = "running" ] && break
  [ "$S" = "failed" ] && { echo "作业失败"; exit 1; }
  sleep 20
done

echo "== 进入交互 shell（exit 退出并自动 stop）=="
ssh dev "bash -lc 'hfai ssh $NAME'"
echo "== 收尾：停止占位作业 =="
ssh dev "bash -lc 'hfai stop $NAME'" 2>&1 | tail -1
