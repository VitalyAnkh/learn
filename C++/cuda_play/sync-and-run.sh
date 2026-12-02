#!/bin/bash
# ============ 本地 → 集群：同步 + 提交 + 看日志 ============
# 用法：
#   ./sync-and-run.sh                          # 默认名 cuda-learn，组 hg_all.hg_f3_search_service_g
#   ./sync-and-run.sh -n mytest                # 指定任务名（重名会自动加 -2 / -3 后缀）
#   ./sync-and-run.sh -n mytest -g hg_all.hg_f3_f5_mix   # 换组（8×B300）
#   ./sync-and-run.sh -t "01_vectorAdd"        # 只编/只跑指定程序
#   ./sync-and-run.sh --arch sm_100            # 固定编译架构
#   ./sync-and-run.sh --nodes 2 --image ubuntu2404-cu131-arm
#   ./sync-and-run.sh --logs                   # 只看日志（默认上次提交的名字）
#   ./sync-and-run.sh --no-follow              # 提交完就返回，不跟日志
#   ./sync-and-run.sh --status                 # 看任务状态
set -uo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
REMOTE=/weka-hg/prod/deepseek/permanent/zqzhengquan/private/code/cuda_play
NAME=cuda-learn
GROUP=hg_all.hg_f3_search_service_g
IMAGE=ubuntu2404-cu131
NODES=1
ARCH=""
TARGETS=""
FOLLOW=1
ACTION=run

while [ $# -gt 0 ]; do
  case "$1" in
    -n|--name)   NAME=$2; shift 2;;
    -g|--group)  GROUP=$2; shift 2;;
    -t|--targets) TARGETS=$2; shift 2;;
    -i|--image)  IMAGE=$2; shift 2;;
    --nodes)     NODES=$2; shift 2;;
    --arch)      ARCH=$2; shift 2;;
    --logs)      ACTION=logs;  shift; [ -n "${1:-}" ] && [ "${1#-}" = "$1" ] && { NAME=$1; shift; };;
    --status)    ACTION=status; shift; [ -n "${1:-}" ] && [ "${1#-}" = "$1" ] && { NAME=$1; shift; };;
    --no-follow) FOLLOW=0; shift;;
    -h|--help)   sed -n '2,16p' "$0"; exit 0;;
    *) echo "未知参数: $1"; exit 1;;
  esac
done

LASTF="$SRC/.last_task_name"
[ -f "$LASTF" ] && LASTNAME=$(cat "$LASTF") || LASTNAME=$NAME

case "$ACTION" in
  logs)   ssh dev "bash -lc 'hfai logs ${NAME:-$LASTNAME}'" 2>&1; exit $?;;
  status) ssh dev "bash -lc 'hfai status ${NAME:-$LASTNAME}'" 2>&1; exit $?;;
esac

echo "== ① 同步本地 → $REMOTE =="
ssh dev "mkdir -p $REMOTE" || exit 1
rsync -az --delete --exclude '*.o' --exclude '.last_task_name' \
      --exclude '00_deviceQuery' --exclude '01_vectorAdd' --exclude '02_matmul_tiled' --exclude '03_separate_tu' \
      "$SRC"/ dev:"$REMOTE"/ || exit 1
echo "   ok"

echo "== ② 提交作业 =="
SUBNAME=$NAME
for attempt in 1 2 3 4; do
  ENVV=""
  [ -n "$ARCH" ]    && ENVV="$ENVV ARCH=$ARCH"
  [ -n "$TARGETS" ] && ENVV="$ENVV TARGETS='$TARGETS'"
  OUT=$(ssh dev "cd $REMOTE && . ~/hfai-env.sh && hfai bash run.sh -- --nodes $NODES -g $GROUP -i $IMAGE --name $SUBNAME" 2>&1)
  if echo "$OUT" | grep -q "重复创建\|already exists"; then
    SUBNAME_NEW="${NAME}-$((attempt+1))"
    echo "   ⚠️ 任务名 $SUBNAME 已被占用（同名任务还在跑/排队），改用 $SUBNAME_NEW"
    SUBNAME=$SUBNAME_NEW; continue
  fi
  echo "$OUT" | tail -4
  break
done
echo "$SUBNAME" > "$LASTF"
echo "   任务名: $SUBNAME   组: $GROUP   镜像: $IMAGE"

if [ "$FOLLOW" = "1" ]; then
  echo "== ③ 跟踪日志（Ctrl-C 只退出看日志，作业不受影响）=="
  ssh dev "bash -lc 'hfai logs -f $SUBNAME'" 2>&1
fi
