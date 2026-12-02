// 02_matmul_tiled.cu —— 矩阵乘：朴素版 vs 共享内存分块版（体会 shared memory 的价值）
// 编译: nvcc -O3 -std=c++17 -arch=native -o 02_matmul_tiled 02_matmul_tiled.cu
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cuda_runtime.h>

#define CK(x) do { cudaError_t e = (x); if (e != cudaSuccess) { \
  printf("CUDA error %s at %s:%d\n", cudaGetErrorString(e), __FILE__, __LINE__); exit(1); } } while (0)

// 朴素版：每线程算 C 的一个元素，全部访问走全局显存（慢在重复读 A/B）
__global__ void matmulNaive(const float* A, const float* B, float* C, int N) {
    int row = blockIdx.y * blockDim.y + threadIdx.y;
    int col = blockIdx.x * blockDim.x + threadIdx.x;
    if (row < N && col < N) {
        float s = 0.f;
        for (int k = 0; k < N; ++k) s += A[row * N + k] * B[k * N + col];
        C[row * N + col] = s;
    }
}

// 分块版：把 A、B 的 tile 先搬进 shared memory，块内复用，减少全局访存
constexpr int TS = 16;
__global__ void matmulTiled(const float* A, const float* B, float* C, int N) {
    __shared__ float As[TS][TS];
    __shared__ float Bs[TS][TS];
    int tx = threadIdx.x, ty = threadIdx.y;
    int row = blockIdx.y * TS + ty, col = blockIdx.x * TS + tx;
    float s = 0.f;
    for (int t = 0; t < (N + TS - 1) / TS; ++t) {
        int k = t * TS;
        As[ty][tx] = (row < N && k + tx < N) ? A[row * N + k + tx] : 0.f;
        Bs[ty][tx] = (k + ty < N && col < N) ? B[(k + ty) * N + col] : 0.f;
        __syncthreads();                       // ★ 等整块搬完
        #pragma unroll
        for (int j = 0; j < TS; ++j) s += As[ty][j] * Bs[j][tx];
        __syncthreads();                       // ★ 下一轮覆盖前必须再同步
    }
    if (row < N && col < N) C[row * N + col] = s;
}

static float bench(void (*launch)(const float*, const float*, float*, int), const float* dA, const float* dB, float* dC,
                   int N, float* hC, int reps = 5) {
    cudaEvent_t t0, t1; CK(cudaEventCreate(&t0)); CK(cudaEventCreate(&t1));
    CK(cudaEventRecord(t0));
    for (int r = 0; r < reps; ++r) launch(dA, dB, dC, N);
    CK(cudaEventRecord(t1)); CK(cudaEventSynchronize(t1));
    float ms = 0; CK(cudaEventElapsedTime(&ms, t0, t1)); ms /= reps;
    CK(cudaMemcpy(hC, dC, (size_t)N * N * sizeof(float), cudaMemcpyDeviceToHost));
    CK(cudaGetLastError());
    return ms;
}
static void launchNaive(const float* A, const float* B, float* C, int N) {
    dim3 th(16, 16), bl((N + 15) / 16, (N + 15) / 16);
    matmulNaive<<<bl, th>>>(A, B, C, N);
}
static void launchTiled(const float* A, const float* B, float* C, int N) {
    dim3 th(TS, TS), bl((N + TS - 1) / TS, (N + TS - 1) / TS);
    matmulTiled<<<bl, th>>>(A, B, C, N);
}

int main(int argc, char** argv) {
    const int N = (argc > 1) ? atoi(argv[1]) : 1024;
    const size_t sz = (size_t)N * N * sizeof(float);
    float *hA = (float*)malloc(sz), *hB = (float*)malloc(sz), *hC = (float*)malloc(sz);
    for (int i = 0; i < N * N; ++i) { hA[i] = (i % 7) * 0.5f; hB[i] = (i % 5) * 0.25f; }

    float *dA, *dB, *dC;
    CK(cudaMalloc(&dA, sz)); CK(cudaMalloc(&dB, sz)); CK(cudaMalloc(&dC, sz));
    CK(cudaMemcpy(dA, hA, sz, cudaMemcpyHostToDevice));
    CK(cudaMemcpy(dB, hB, sz, cudaMemcpyHostToDevice));

    const double flops = 2.0 * N * N * N;   // 2*N^3 次浮点运算
    float msN = bench(launchNaive, dA, dB, dC, N, hC);
    printf("朴素版 : %8.2f ms  → %8.1f GFLOP/s\n", msN, flops / (msN * 1e6));
    float msT = bench(launchTiled, dA, dB, dC, N, hC);
    printf("分块版 : %8.2f ms  → %8.1f GFLOP/s  (比朴素快 %.1fx)\n", msT, flops / (msT * 1e6), msN / msT);

    // 抽检 3 个元素与 CPU 结果对比
    int bad = 0;
    for (int idx : {0, N * N / 2, N * N - 1}) {
        int r = idx / N, c = idx % N;
        double s = 0; for (int k = 0; k < N; ++k) s += (double)hA[r * N + k] * hB[k * N + c];
        if (fabs(hC[idx] - s) > 1e-2 * (1 + fabs(s))) ++bad;
    }
    printf("校验: %s\n", bad ? "❌ 不一致" : "✅ 抽样一致");

    cudaFree(dA); cudaFree(dB); cudaFree(dC); free(hA); free(hB); free(hC);
    return 0;
}
