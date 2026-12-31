// SPDX-License-Identifier: GPL-3.0-only OR CC-BY-NC-SA-4.0
#pragma once
#include <stdbool.h>
#include "e7_af_strategy_v0.h"

typedef struct { int x, y; } BhPoint;
typedef struct {
    uint32_t epoch, sequence, track, frame;
    uint64_t time, since;
    unsigned side, manual, opposite, age;
    bool paired, timing;
    BhPoint head, eye[2];
} Bh02d;

extern const E7AfStrategyV0 bh02d;

typedef struct { int x, y, w, h; } BhDetection;
BhDetection bh02d_transform(BhDetection in, int q10, int xq, int yq);
bool bh02d_admit(BhDetection in, unsigned score, unsigned threshold, unsigned extent);
unsigned bh02d_extent(unsigned mode, unsigned part, unsigned native_extent);
