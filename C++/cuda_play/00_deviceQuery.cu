// 00_deviceQuery.cu —— 认识你拿到的 GPU
// 编译: nvcc -O3 -std=c++17 -arch=native -o 00_deviceQuery 00_deviceQuery.cu
#include <cstdio>
#include <cuda_runtime.h>

#define CK(x) do { cudaError_t e = (x); if (e != cudaSuccess) { \
  printf("CUDA error %s at %s:%d\n", cudaGetErrorString(e), __FILE__, __LINE__); return 1; } } while (0)

int main() {
    int ndev = 0;
    CK(cudaGetDeviceCount(&ndev));
    printf("可见 GPU 数: %d\n\n", ndev);
    for (int i = 0; i < ndev; ++i) {
        cudaDeviceProp p{};
        CK(cudaGetDeviceProperties(&p, i));
        printf("=== GPU %d: %s ===\n", i, p.name);
        printf("  计算能力 (SM 版本)   : %d.%d\n", p.major, p.minor);
        printf("  SM(流多处理器)数量   : %d\n", p.multiProcessorCount);
        printf("  全局显存             : %.1f GB\n", p.totalGlobalMem / 1073741824.0);
        printf("  每 SM 寄存器/SM 共享 : %d regs / %zu B\n", p.regsPerMultiprocessor, p.sharedMemPerMultiprocessor);
        printf("  每线程块最大线程数   : %d\n", p.maxThreadsPerBlock);
        printf("  warp 大小            : %d\n", p.warpSize);
        printf("  L2 缓存              : %.1f MB\n", p.l2CacheSize / 1048576.0);
        // 注：CUDA 13 移除了 cudaDeviceProp.memoryClockRate/memoryBusWidth，实际带宽由 01_vectorAdd 实测给出
        int clock_khz = 0;
        if (cudaDeviceGetAttribute(&clock_khz, cudaDevAttrClockRate, i) == cudaSuccess)
            printf("  SM 主频              : %.0f MHz\n", clock_khz / 1000.0);
        printf("\n");
    }
    // 顺带看一眼主机侧：谁在跑、有几张卡被占
    return 0;
}
