#!/bin/bash
# 在 dev-gpu（免排队）上编译 + 跑一遍，先确认代码没问题，再提交到 B200 排队实测。
# 用法: ./dev-test.sh [同步目标容器别名，默认 dev-gpu]
set -uo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DEST=/weka-hg/prod/deepseek/permanent/zqzhengquan/private/code/cuda_play
HOST=${1:-dev-gpu}

echo "== 1) 同步到 $HOST:$DEST =="
ssh "$HOST" "mkdir -p $DEST" || exit 1
rsync -az --delete --exclude '*.o' --exclude '00_deviceQuery' --exclude '01_vectorAdd' \
      --exclude '02_matmul_tiled' "$SRC"/ "$HOST:$DEST"/ || exit 1

echo "== 2) 编译 =="
ssh "$HOST" "cd $DEST && export PATH=/usr/local/cuda/bin:\$PATH && nvcc --version | tail -2 && make clean >/dev/null 2>&1; make 2>&1 | tail -20"

echo "== 3) 运行 =="
ssh "$HOST" "cd $DEST && export PATH=/usr/local/cuda/bin:\$PATH && ./00_deviceQuery && ./01_vectorAdd && ./02_matmul_tiled 1024"
