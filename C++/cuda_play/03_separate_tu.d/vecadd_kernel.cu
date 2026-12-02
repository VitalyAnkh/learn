// 共享实现单元（没有 main）：放在 03_separate_tu.d/ 下，
// Makefile 会把它自动编译并链接进 03_separate_tu —— 这就是「多文件项目」的约定
#include "vecadd_kernel.cuh"
__global__ void vecAddKernel(const float* a, const float* b, float* c, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) c[i] = a[i] + b[i];
}
void launchVecAdd(const float* a, const float* b, float* c, int n, cudaStream_t s) {
    const int threads = 256;
    const int blocks = (n + threads - 1) / threads;
    vecAddKernel<<<blocks, threads, 0, s>>>(a, b, c, n);
}
