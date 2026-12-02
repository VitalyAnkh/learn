// 01_vectorAdd.cu —— 第一个真正的 kernel：向量加法 + 计时
// 编译: nvcc -O3 -std=c++17 -arch=native -o 01_vectorAdd 01_vectorAdd.cu
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cuda_runtime.h>

#define CK(x) do { cudaError_t e = (x); if (e != cudaSuccess) { \
  printf("CUDA error %s at %s:%d\n", cudaGetErrorString(e), __FILE__, __LINE__); exit(1); } } while (0)

// __global__ = 在 GPU 上执行、由 CPU 调用的 kernel
// 每个线程负责一个元素：全局线程号 = blockIdx.x * blockDim.x + threadIdx.x
__global__ void vecAdd(const float* a, const float* b, float* c, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) c[i] = a[i] + b[i];
}

int main(int argc, char** argv) {
    const int n = (argc > 1) ? atoi(argv[1]) : (1 << 24);  // 默认 1677 万
    const size_t bytes = (size_t)n * sizeof(float);

    float *h_a = (float*)malloc(bytes), *h_b = (float*)malloc(bytes), *h_c = (float*)malloc(bytes);
    for (int i = 0; i < n; ++i) { h_a[i] = 1.0f * i; h_b[i] = 2.0f * i; }

    float *d_a, *d_b, *d_c;
    CK(cudaMalloc(&d_a, bytes)); CK(cudaMalloc(&d_b, bytes)); CK(cudaMalloc(&d_c, bytes));
    CK(cudaMemcpy(d_a, h_a, bytes, cudaMemcpyHostToDevice));
    CK(cudaMemcpy(d_b, h_b, bytes, cudaMemcpyHostToDevice));

    const int threads = 256;
    const int blocks = (n + threads - 1) / threads;

    cudaEvent_t t0, t1; CK(cudaEventCreate(&t0)); CK(cudaEventCreate(&t1));
    CK(cudaEventRecord(t0));
    for (int r = 0; r < 10; ++r) vecAdd<<<blocks, threads>>>(d_a, d_b, d_c, n);  // 循环 10 次取平均
    CK(cudaEventRecord(t1));
    CK(cudaEventSynchronize(t1));
    CK(cudaGetLastError());   // ★ 习惯：kernel 启动后查一次错误
    float ms = 0; CK(cudaEventElapsedTime(&ms, t0, t1)); ms /= 10;

    CK(cudaMemcpy(h_c, d_c, bytes, cudaMemcpyDeviceToHost));
    int bad = 0;
    for (int i = 0; i < n; ++i) if (fabsf(h_c[i] - (h_a[i] + h_b[i])) > 1e-5f) { if (++bad < 3) printf("  错在 i=%d: %f\n", i, h_c[i]); }
    double gbps = (3.0 * bytes) / (ms * 1e6);   // 读 a、读 b、写 c
    printf("n=%d  blocks=%d threads=%d\n", n, blocks, threads);
    printf("耗时 %.3f ms  → 有效带宽 ≈ %.1f GB/s\n", ms, gbps);
    printf("校验: %s\n", bad == 0 ? "✅ 全部正确" : "❌ 有错");

    cudaFree(d_a); cudaFree(d_b); cudaFree(d_c); free(h_a); free(h_b); free(h_c);
    return 0;
}
