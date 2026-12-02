#pragma once
// 共享头文件：只放声明（被 main 引用）
#include <cuda_runtime.h>
void launchVecAdd(const float* a, const float* b, float* c, int n, cudaStream_t s = 0);
