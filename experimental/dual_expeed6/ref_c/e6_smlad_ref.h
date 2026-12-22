#ifndef FURRYKON_E6_SMLAD_REF_H
#define FURRYKON_E6_SMLAD_REF_H

/* C99. Contiguous HWC, disjoint input/output, dimensions as in the specs.
 * Pass aligned host int32_t biases (copy unaligned little-endian fields).
 * The frozen weights bound every dot product including bias to int32_t. */
#include <stdint.h>
#if defined(__ARM_FEATURE_SIMD32)
#include <arm_acle.h>
#endif

static inline int8_t e6_clip(int v, int low) {
    return (int8_t)(v > 127 ? 127 : v < low ? low : v);
}

/* Signed floor shift, including negative ties, without shifting negative C values. */
static inline int e6_floor(int64_t v, unsigned bits) {
    return v < 0 ? -1 - (int)((uint64_t)(-1 - v) >> bits) : (int)((uint64_t)v >> bits);
}

static inline int8_t e6_q31(int32_t acc, int32_t multiplier, int residual, int linear) {
    int64_t scaled = (int64_t)acc * multiplier + (INT64_C(1) << 30);
    /* Quantized ReLU6 maps [0,6] to [0,127]. */
    return e6_clip(e6_floor(scaled, 31) + residual, linear ? -127 : 0);
}

/* RGB8 to BGR8. Stage 1 and eye shift the low half, V32 keeps it unchanged. */
static inline void e6_bgr(const uint8_t *rgb, uint8_t *out, int count, int shift_low) {
    for (int i = 0; i < count; ++i) {
        int v = rgb[i / 3 * 3 + 2 - i % 3];
        out[i] = (uint8_t)(v + (shift_low && v < 128));
    }
}

/* Exact 384x256 -> 144x96 area reduction for color search. */
static inline void e6_color(const uint8_t *rgb, uint8_t *bgr) {
    static const uint8_t coeff[3][8] = {
        {3,3,2,0,0,0,0,0}, {0,0,1,3,3,1,0,0}, {0,0,0,0,0,2,3,3}
    };
    for (int y = 0; y < 96; ++y)
        for (int x = 0; x < 144; ++x)
            for (int c = 2; c >= 0; --c) {
                int sum = 0;
                for (int j = 0; j < 8; ++j)
                    for (int i = 0; i < 8; ++i)
                        sum += coeff[y % 3][j] * coeff[x % 3][i] *
                            rgb[((y / 3 * 8 + j) * 384 + x / 3 * 8 + i) * 3 + c];
                int v = (sum + 31 + ((sum >> 6) & 1)) >> 6;
                *bgr++ = (uint8_t)(v + (v < 128));
            }
}

static inline void e6_brightness(const uint8_t *y8, const uint8_t *lut, uint8_t *out) {
    int total = 0;
    for (int y = 8; y < 256; y += 16)
        for (int x = 8; x < 384; x += 16)
            total += y8[384 * y + x];
    lut += 256 * (((total + 192) / 384) >> 4);
    for (int i = 0; i < 384 * 256; ++i)
        out[i] = lut[y8[i]];
}

static inline void e6_focus(const uint8_t *src, int8_t *out, int h, int w, int channels) {
    for (int y = 0; y < h; y += 2)
        for (int x = 0; x < w; x += 2)
            for (int dy = 0; dy < 2; ++dy)
                for (int i = 0; i < 2 * channels; ++i)
                    *out++ = e6_clip(src[((y + dy) * w + x) * channels + i] - 128, -127);
}

static inline void e6_contrast(const uint8_t *src, int8_t *out) {
    for (int y = 0; y < 256; y += 4)
        for (int x = 0; x < 384; x += 4) {
            int lo = 255, hi = 0, sum[4] = {0,0,0,0};
            for (int j = 0; j < 4; ++j)
                for (int i = 0; i < 4; ++i) {
                    int v = src[(y + j) * 384 + x + i];
                    sum[(j / 2) * 2 + i / 2] += v;
                    if (v < lo) lo = v;
                    if (v > hi) hi = v;
                }
            for (int i = 0; i < 4; ++i)
                *out++ = (int8_t)e6_floor(sum[i] - 510, 2);
            *out++ = e6_clip(hi - lo, 0);
            *out++ = (int8_t)((hi - lo) >> 1);
        }
}

/* DW [C,K,K]. K=3 or 5, stride=1 or 2, dilation=1 or 2. Zero padding. */
static inline void e6_dw(const int8_t *src, const int8_t *weights, const int32_t *bias,
                         int8_t *out, int h, int w, int channels, int k, int stride,
                         int dilation, int32_t multiplier) {
    for (int y = 0; y < h; y += stride)
        for (int x = 0; x < w; x += stride)
            for (int c = 0; c < channels; ++c) {
                int32_t acc = bias[c];
                for (int j = 0; j < k; ++j) {
                    int row = y + (j - k / 2) * dilation;
                    if (row < 0 || row >= h) continue;
                    for (int i = 0; i < k; ++i) {
                        int col = x + (i - k / 2) * dilation;
                        if (col >= 0 && col < w)
                            acc += src[(row * w + col) * channels + c] * weights[(c * k + j) * k + i];
                    }
                }
                *out++ = e6_q31(acc, multiplier, 0, 0);
            }
}

#if defined(__ARM_FEATURE_SIMD32)
static inline int16x2_t e6_pair(const int8_t *p) {
    return (int16x2_t)((uint16_t)p[0] | ((uint32_t)(uint16_t)p[1] << 16));
}
#endif

/* PW [out,in]. ACLE spelling of __SMLAD, two signed halfwords per MAC pair. */
static inline void e6_pw(const int8_t *src, const int8_t *weights, const int32_t *bias,
                         const int8_t *skip, int8_t *out, int pixels, int ci, int co,
                         int32_t multiplier, int linear) {
    for (int p = 0; p < pixels; ++p, src += ci)
        for (int c = 0; c < co; ++c) {
            const int8_t *row = weights + c * ci;
            int32_t acc = bias[c];
            int i = 0;
#if defined(__ARM_FEATURE_SIMD32)
            for (; i + 1 < ci; i += 2)
                acc = __smlad(e6_pair(src + i), e6_pair(row + i), acc);
#endif
            for (; i < ci; ++i)
                acc += src[i] * row[i];
            *out++ = e6_q31(acc, multiplier, skip ? *skip++ : 0, linear);
        }
}

static inline void e6_fpn(const int8_t *low, const int8_t *high, int8_t *out,
                          int h, int w, int channels) {
    for (int y = 0; y < 2 * h; ++y)
        for (int x = 0; x < 2 * w; ++x)
            for (int c = 0; c < channels; ++c)
                *out++ = e6_clip(low[(y / 2 * w + x / 2) * channels + c] + *high++, 0);
}

static inline void e6_pool(const int8_t *src, int8_t *out, int channels) {
    for (int c = 0; c < channels; ++c)
        out[c] = (int8_t)e6_floor(src[c] + src[c + channels] +
                                  src[c + 2 * channels] + src[c + 3 * channels], 2);
}
#endif
