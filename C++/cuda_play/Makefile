# ============ 编译规则（多文件项目）============
# 约定：
#   ① 顶层 X.cu（含 main）            → 可执行文件 X
#   ② 如果存在 X.d/ 目录，其中的 *.cu / *.cpp 会自动编译并链接进 X（多文件项目）
#   ③ 头文件放 X.d/ 或 src/，用 #include "x.cuh" 即可（自动 -I . -I src -I X.d）
#   ④ 程序参数：写一个 X.args 文件（如 02_matmul_tiled.args 里写 1024）
#   ⑤ src/ 下你自己的其它代码不会被自动链接（避免牵连 cutlass 之类的外部依赖）
# 用法：
#   make                   # 编译全部顶层 .cu
#   make 01_vectorAdd       # 只编一个
#   make -k                 # 某个失败也继续编其它（run.sh 用这个）
#   ARCH=sm_100 make        # 指定架构：B200=sm_100 / B300=sm_103 / A100=sm_80 / H800=sm_90
#   LDLIBS="-Xcompiler -pthread -lcublas" make
NVCC      ?= nvcc
ARCH      ?= native
NVCCFLAGS ?= -O3 -std=c++17 --generate-line-info
INCLUDES   = -I . -I src
LDLIBS    ?=

TOP_CU := $(wildcard *.cu)
BINS   := $(patsubst %.cu,%,$(TOP_CU))

.SECONDEXPANSION:
all: $(BINS)

$(BINS): %: %.cu $$(wildcard $$*.d/*.cu) $$(wildcard $$*.d/*.cpp)
	$(NVCC) $(NVCCFLAGS) -arch=$(ARCH) $(INCLUDES) $(if $(wildcard $*.d),-I $*.d) \
	  -o $@ $< $(wildcard $*.d/*.cu) $(wildcard $*.d/*.cpp) $(LDLIBS)

clean:
	rm -f $(BINS)

print-bins:
	@for b in $(BINS); do [ -x "$$b" ] && echo "$$b "; done; true

.PHONY: all clean print-bins
