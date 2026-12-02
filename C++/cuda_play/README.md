# 用集群 GPU 学 CUDA —— 一步步可运行

> 目录：`/Users/quan.zheng/projects/dev/learn/C++/cuda_play`
> 流程：**本地写 → `dev-gpu`（免排队）编译验证 → 提交到 B200（排队）实测**

```bash
cd ~/projects/dev/learn/C++/cuda_play
./dev-test.sh          # ① 秒级：同步到 dev-gpu → 编译 → 跑
./sync-and-run.sh      # ② 同步到集群 → 提交 B200 → 跟日志
./job.sh wait          # ③ 等结果（结束自动打日志）
```

---

## 1. 卡与排队

| 用途 | 入口 | 卡 | 排队 |
|---|---|---|---|
| 写代码 / 快速验证 | `ssh dev-gpu` | 1 × A100-PCIE-40GB | 不用排队 |
| B200 实测 | `hg_all.hg_f3_search_service_g`（hfai） | **8 × B200** | 要排队（晚高峰常见） |
| B300 备选 | `hg_all.hg_f3_f5_mix`（hfai） | **8 × B300**（288 GB/卡） | 要排队，凌晨最容易排上 |

---

## 2. 目录里有什么

```
cuda_play/
├─ 00_deviceQuery.cu            # 卡信息：SM 数 / 显存 / 计算能力
├─ 01_vectorAdd.cu              # 第一个 kernel + cudaEvent 计时 + 实测带宽
├─ 02_matmul_tiled.cu           # 朴素 vs shared memory 分块（看 1.5x 加速）
├─ 02_matmul_tiled.args         # ← 这个程序的命令行参数（内容：1024）
├─ 03_separate_tu.cu            # 多文件项目示例的 main
├─ 03_separate_tu.d/            # ← 该程序自己的其它源文件（自动链进来）
│   ├─ vecadd_kernel.cuh        #    头文件（声明）
│   └─ vecadd_kernel.cu         #    kernel 实现（没有 main）
├─ Makefile                     # 编译规则（多文件、架构自适应）
├─ run.sh                       # 作业脚本（在 GPU 节点上跑：环境 → 编译 → 依次运行）
├─ dev-test.sh                  # 本地→dev-gpu：同步 + 编译 + 运行
├─ sync-and-run.sh              # 本地→集群：同步 + 提交 + 跟日志
├─ job.sh                       # 作业管理：status / logs / follow / wait / stop
├─ code-open.sh                 # 用 VS Code Remote-SSH 打开集群上的代码（官方推荐 VSCode 远程）
├─ gpu-shell.sh + keepalive.sh  # 在训练池 GPU 节点上拿一个交互 shell（不用写完整作业）
├─ src/                         # ★ 你自己的代码（不会被自动链接，见 §5）
└─ README.md
```

**你的其它文件（`vectoradd.cu` / `cute_gemm_fp16.cu` / `test_*.cu` / `CMakeLists.txt` …）我没动。**
其中 `cute_gemm_fp16.cu` 依赖 cutlass，容器里没有 ⇒ 它会编译失败，但不影响其它程序（见 §4 `-k`）。

---

## 3. 每个脚本做了什么

### `dev-test.sh` —— 免排队验证（最常用）

```bash
./dev-test.sh              # 默认目标机 dev-gpu；也可 ./dev-test.sh dev
```

三行核心：① `ssh dev-gpu 'mkdir -p ~/cuda_play'`；② `rsync` 把本地目录同步过去（排除已编译的可执行文件）；③ 远端 `make` + 依次运行。

### `sync-and-run.sh` —— 提交到训练池（B200）

```bash
./sync-and-run.sh                                  # 默认：名 cuda-learn、组 B200、1 节点
./sync-and-run.sh -n mytest                        # ← 指定任务名
./sync-and-run.sh -n mytest -g hg_all.hg_f3_f5_mix  # ← 换组（8×B300）
./sync-and-run.sh -t "01_vectorAdd"                 # ← 只编/只跑指定程序
./sync-and-run.sh --arch sm_100 --nodes 1 -i ubuntu2404-cu131
./sync-and-run.sh --logs [名字]   # 只看日志
./sync-and-run.sh --status [名字] # 只看状态
./sync-and-run.sh --no-follow     # 提交完立即返回
```

它做四件事：
1. **同步**：`rsync` 到 `/weka-hg/prod/deepseek/permanent/zqzhengquan/private/code/cuda_play/`
   （**必须放在集群网盘路径下**，否则 hfai 会去推云存储并报 `cloud storage service token failed`；
   按官方文档建议**放 weka 而不是 nfs** —— nfs 单机瓶颈会让编译/IO 很慢）
2. **提交**：`hfai bash run.sh -- --nodes N -g <组> -i <镜像> --name <名字>`
3. **重名处理**：名字被占用时 hfai 会报
   `您名字为 xxx 的任务正在运行，不能重复创建`
   ⇒ 脚本**自动**改用 `xxx-2`、`xxx-3`…重试（最多 4 次），并把最终名字存进 `.last_task_name`
4. **跟日志**：`hfai logs -f <名字>`（Ctrl-C 只退出看日志，作业继续跑）

### `job.sh` —— 管理已有作业

```bash
./job.sh status [名字]        # 表格
./job.sh logs   [名字]        # 一次性日志
./job.sh follow [名字]        # 持续跟
./job.sh wait   [名字] [分钟] # 每 20s 查一次，到终态自动打日志（默认 30 分钟）
./job.sh stop   [名字]        # 停止
```

> 名字省略时用 `.last_task_name`（上一次提交的名字）。
> ⚠️ `hfai` 的表格会把 `waiting_schedule` **截断成 `waiting_…`**，所以 `job.sh` 只匹配状态前缀 —— 自己写脚本时也别用完整状态词去 grep。

### `run.sh` —— 作业脚本（在 GPU 节点上执行）

```bash
① 环境：hostname / 架构 / nvidia-smi（卡型+显存+驱动）/ nvcc --version
② 编译：make clean && make -k ARCH=${ARCH:-native}
        （-k = 某个失败不影响其它；ARCH 不传就用当前卡架构：B200→sm_100，A100→sm_80）
③ 运行：对每个编译出来的可执行文件依次执行，有 <名字>.args 就带上它的参数
        最后汇总“运行 N 个，失败 M 个”
```

---

## 4. Makefile 的约定（为什么不用改它）

| 你的文件 | 会被怎么处理 |
|---|---|
| 顶层 `X.cu`（含 `main`） | 编译成可执行文件 `X` |
| `X.d/` 目录下的 `*.cu` / `*.cpp` | **自动**编译并链接进 `X`（多文件项目） |
| 头文件（`X.d/x.cuh` 或 `src/x.cuh`） | 用 `#include "x.cuh"` 即可（自动 `-I . -I src -I X.d`） |
| `src/` 下的其它代码 | **不会被自动链接**（避免牵连 cutlass 之类外部依赖）；要用就手动指定 |
| `X.args` | 运行时作为 `X` 的命令行参数（例：`02_matmul_tiled.args` 内容 `1024`） |

常用命令：

```bash
make                          # 编全部
make 01_vectorAdd             # 只编一个
make -k                       # 失败也继续（run.sh 用的就是这个）
ARCH=sm_100 make              # 指定架构
LDLIBS="-Xcompiler -pthread -lcublas" make   # 需要 pthread / cuBLAS 时
```

---

## 5. 多文件项目怎么写（已给可运行示例）

**规则：`X.cu` 是入口，`X.d/` 是它自己的其它源文件。**

`03_separate_tu.cu`（有 main）+ `03_separate_tu.d/vecadd_kernel.{cuh,cu}`（kernel 实现）：

```cpp
// 03_separate_tu.d/vecadd_kernel.cuh  —— 只放声明
#pragma once
#include <cuda_runtime.h>
void launchVecAdd(const float* a, const float* b, float* c, int n, cudaStream_t s = 0);
```
```cpp
// 03_separate_tu.d/vecadd_kernel.cu   —— 实现（注意没有 main）
#include "vecadd_kernel.cuh"
__global__ void vecAddKernel(const float* a, const float* b, float* c, int n) { ... }
void launchVecAdd(...) { vecAddKernel<<<blocks, threads>>>(a, b, c, n); }
```
```cpp
// 03_separate_tu.cu                   —— 使用
#include "vecadd_kernel.cuh"
int main() { ... launchVecAdd(da, db, dc, n); ... }
```

跑法完全一样：`./dev-test.sh` 或 `./sync-and-run.sh -t 03_separate_tu`。
实测输出：`多文件项目跑通: ho[123]=246（期望 246）, ho[last]=2097150（期望 2097150）`

> ⚠️ 一个易错点：kernel 参数名和局部变量同名会静默变成类型错误 ——
> 我第一版写 `const int t = 256, b = ...; vecAddKernel<<<b,t>>>(a, b, c, n)`，
> 结果把**块数 `b`** 当成向量传给了 kernel，报
> `argument of type "int" is incompatible with parameter of type "const float *"`。改成 `blocks/threads` 就好。

---

## 6. 常见错误

| 报错 | 原因 | 解决 |
|---|---|---|
| `您名字为 xxx 的任务正在运行，不能重复创建` | 同名任务还在排队/运行 | `-n 换个名`；`sync-and-run.sh` 会自动加后缀 |
| `waiting_…` 很久 | 集群排队 | 换组（B300 凌晨好排）/ 换时段；别擅自提优先级 |
| `failed` 且**日志空** | 镜像架构不匹配（ARM 组用了 x86 镜像） | ARM 组加 `-i ubuntu2404-cu131-arm` |
| `request cloud storage service token failed` | 在 Mac 本机提交 / 代码不在集群路径 | 必须 `ssh dev` 进容器提交，代码放 `.../jobs/` 下 |
| `error: class "cudaDeviceProp" has no member "memoryClockRate"` | CUDA 13 删了这些字段 | 用 `cudaDeviceGetAttribute`，或只报实测带宽 |
| `nvcc: command not found` | nvcc 在 `/usr/local/cuda/bin` | `export PATH=/usr/local/cuda/bin:$PATH`（脚本里已加） |
| `fatal error: cutlass/cutlass.h` | 你的 `cute_gemm_fp16.cu` 依赖 cutlass | 单独编别的目标，或用 `-k` 跳过 |
| `no kernel image is available` | 架构不匹配（A100 编的拿到 B200 跑） | 在目标机上重新 `make`（`ARCH=native`） |

---

---

## 6.5 官方文档（《AGI 研发欢迎文档》）推荐的做法 vs 我们这套

我读了飞书那份文档，几条关键建议与我们原来的做法不一致，**已经按文档调整**：

| 文档建议 | 我们原来的做法 | 现在 |
|---|---|---|
| **代码放 weka，不要放 nfs**（nfs 单机瓶颈，编译/IO 卡；碎片目录也建议软链过去） | 代码放 `/nfs-hg/.../jobs/` | ✅ 已迁到 `/weka-hg/prod/deepseek/permanent/$USER/private/code/cuda_play`，`~/cuda_play` 软链过去；`~/.vscode-server ~/.cache ~/.local ~/.cargo` 也软链到 weka |
| **推荐用 VSCode 远程开发**（Remote - SSH） | 纯命令行 | ✅ 加了 `code-open.sh`；`ssh dev-gpu` 已免密，VSCode 直接连 |
| **建议 CPU 开发机开发 + 集群提交任务调试** | 用 GPU 开发机（`dev-gpu`）验证 | 保留（A100 单卡比 CPU 机更适合验证 CUDA），但**编译+校验走 dev-gpu，正式跑走 hfai** 这一点与文档一致 |
| **优先级一般用 30，别轻易用 50**（会插队打断别人） | 用默认优先级 | ✅ 一致，脚本不含 `-p` |
| **不要设全局代理**（会让 hfai 提交报权限错误）；代理只在开发容器有效、任务容器无效 | 无 | ✅ 已注意；容器内要联网时用 `withproxy` 只给单条命令 |
| **任务日志 4MB 轮转**，过期不可恢复 | 只看 stdout | 重要输出请落盘（`tee` 到 weka 目录） |
| **任务会被打断（suspend）**，长任务要支持断点续跑 | 小作业无所谓 | 我们的例子都在秒级，不受影响；将来写长任务再加 checkpoint |
| **禁止 Cursor / Copilot / TRAE 等会上传代码的工具** | — | ⚠️ 写 CUDA 时别用这些 AI 补全工具，只能用公司允许的方式（如 DSH / Codex 订阅） |

### VSCode 三步设置（官方给的，减少 nfs 卡顿）

1. 装 **Remote - SSH** 插件；
2. 设置 `Remote - SSH: Local Server Download` → `always`，`Remote: Download Extensions Locally` → 启用；
3. 把远程 server 目录指到 weka（我们已把 `~/.vscode-server` 软链到 weka，等效完成）：
   `~/.vscode-server` → `/weka-hg/prod/deepseek/permanent/$USER/private/home_dirs/.vscode-server`

打开方式：
```bash
./code-open.sh                 # = code --remote ssh-remote+dev-gpu <weka 上的 cuda_play>
# 或手动：ssh dev-gpu  之后在 VSCode 左下角选 Remote-SSH: Connect to Host
```
> ⚠️ 若在 VSCode 里**编辑**了集群上的文件，你的本地目录不会自动同步；本地仍是唯一真源，
> 下次 `./dev-test.sh` 会以本地覆盖远端。要双向同步可得另外搭（暂未做）。

### 想在 B200 上「像写代码一样」调试（不必等完整作业）

```bash
./gpu-shell.sh dbg-b200 hg_all.hg_f3_search_service_g 60
# 提交一个只 sleep 的占位作业 → 排到后自动 hfai ssh 进去 → exit 后自动 stop
```
⚠️ 这是**占 1 个 GPU 节点 60 分钟**，公共资源，能不用就不用；用完脚本会自动 stop。

## 7. 学习路线

1. **01**：改 `threads`（32→1024）看带宽；加 `__restrict__`；对比 pageable vs pinned 内存。
2. **02**：`TS` 改 32；故意造 **bank conflict** 看性能掉多少；删掉第二次 `__syncthreads()` 看错误结果。
3. **新写**：warp shuffle 归约、原子操作直方图、CUDA streams 重叠、多卡（B200 节点 8 张）。
4. **对照库**：cuBLAS 跑同一 GEMM（`LDLIBS="-lcublas"`），理解 Tensor Core 为什么重要。

---

## 8. 公共资源纪律

- 作业 `--nodes 1` 就够学习用；**默认优先级**，不擅自提优先级。
- 跑完 `./job.sh stop`，不要挂着空占。
- 开发容器（dev / dev-gpu / dev-f6）是调试入口，长训练走 hfai 作业。
