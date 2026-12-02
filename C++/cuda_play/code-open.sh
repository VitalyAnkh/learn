#!/bin/bash
# 用 VS Code Remote-SSH 打开集群上的代码目录（官方推荐用 VSCode 远程开发）
# 依赖：本机装 VS Code + Remote - SSH 插件；`code` 命令在 PATH
# 用法: ./code-open.sh [别名] [远端目录]
set -uo pipefail
HOST=${1:-dev-gpu}
DIR=${2:-/weka-hg/prod/deepseek/permanent/zqzhengquan/private/code/cuda_play}
command -v code >/dev/null || { echo "没找到 code 命令：VS Code 里 Shell Command: Install 'code' command in PATH"; exit 1; }
echo "打开 vscode://ssh-remote+$HOST → $DIR"
exec code --remote "ssh-remote+$HOST" "$DIR"
