// 03_separate_tu.cu —— 多文件项目示例：main 在这里，kernel 在 03_separate_tu.d/vecadd_kernel.cu
// 体会三件事：声明(.cuh) / 定义(.cu) / 使用(main) 分离；Makefile 自动把 .d/ 下的源文件链进来
#include <cstdio>
#include <cstdlib>
#include <cuda_runtime.h>
#include "vecadd_kernel.cuh"     // ← 由 -I 03_separate_tu.d 找到；里面只是声明

#define CK(x) do { cudaError_t e = (x); if (e != cudaSuccess) { \
  printf("CUDA error %s (%s:%d)\n", cudaGetErrorString(e), __FILE__, __LINE__); exit(1); } } while (0)

int main() {
    const int n = 1 << 20;
    size_t bytes = (size_t)n * sizeof(float);
    float *h = (float*)malloc(bytes), *ho = (float*)malloc(bytes);
    for (int i = 0; i < n; ++i) h[i] = (float)i;
    float *da, *db, *dc;
    CK(cudaMalloc(&da, bytes)); CK(cudaMalloc(&db, bytes)); CK(cudaMalloc(&dc, bytes));
    CK(cudaMemcpy(da, h, bytes, cudaMemcpyHostToDevice));
    CK(cudaMemcpy(db, h, bytes, cudaMemcpyHostToDevice));
    launchVecAdd(da, db, dc, n);            // 定义在另一个编译单元
    CK(cudaGetLastError());
    CK(cudaMemcpy(ho, dc, bytes, cudaMemcpyDeviceToHost));
    printf("多文件项目跑通: ho[123]=%.0f（期望 246）, ho[last]=%.0f（期望 %d）\n",
           ho[123], ho[n - 1], 2 * (n - 1));
    return 0;
}
