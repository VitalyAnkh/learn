#!/bin/bash
# 只睡觉的作业：用来在训练池上占一台 GPU 机器做交互调试（配合 gpu-shell.sh）
MIN=${1:-60}
echo "keepalive on $(hostname)，将占用 ${MIN} 分钟后自动退出"
nvidia-smi --query-gpu=index,name,memory.total --format=csv
for i in $(seq 1 "$MIN"); do sleep 60; done
echo "keepalive 结束"
