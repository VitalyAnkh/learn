#!/bin/bash
# ============ 作业脚本（在 GPU 节点上执行）============
# 三步：① 打印环境 ② 编译（-k：某个失败不影响其它）③ 依次运行编译出来的程序
set -uo pipefail
export PATH=/usr/local/cuda/bin:$PATH

echo "===== ① 环境 ====="
echo "host=$(hostname)  arch=$(uname -m)  cwd=$(pwd)"
nvidia-smi --query-gpu=index,name,memory.total,driver_version --format=csv
nvcc --version | tail -2

echo; echo "===== ② 编译 ====="
ARCH=${ARCH:-native}     # 不指定就用当前卡架构（B200 自动 sm_100、A100 自动 sm_80）
make clean >/dev/null 2>&1
if [ -n "${TARGETS:-}" ]; then      # 只编指定目标： TARGETS="01_vectorAdd 02_matmul_tiled"
  make -k ARCH=$ARCH $TARGETS 2>&1 | tail -25
else
  make -k ARCH=$ARCH 2>&1 | tail -25      # -k 遇到失败继续编其它（如依赖 cutlass 的文件）
fi

echo; echo "===== ③ 运行 ====="
if [ -n "${TARGETS:-}" ]; then BINS="$TARGETS"; else BINS=$(make -s print-bins); fi
FAIL=0; RAN=0
for b in $BINS; do
  [ -x "./$b" ] || { echo "--- $b --- （未编译出可执行文件，跳过）"; continue; }
  RAN=$((RAN+1)); echo "--- $b ---"
  ARGS=""; [ -f "$b.args" ] && ARGS=$(tr -d '\n' < "$b.args")   # X.args 传参
  ./"$b" $ARGS || { echo "  ❌ $b 退出码 $?"; FAIL=$((FAIL+1)); }
done
echo; echo "===== 完成：运行 $RAN 个，失败 $FAIL ====="
