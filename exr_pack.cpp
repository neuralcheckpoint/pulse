// No CRT or allocation. Python checks all array dimensions and strides.
extern "C" { __declspec(selectany) int _fltused = 0; }

using half_bits = unsigned short;
using byte = unsigned char;
extern "C" __declspec(dllexport)
void pulse_pack(const half_bits* b, const half_bits* g, const half_bits* r, const half_bits* a,
                const byte* color, const byte* alpha, byte* dst, int dst_stride, int width, int height) {
    for (int y = 0; y < height; ++y) {
        byte* d = dst + y * dst_stride;
        for (int i = y * width, stop = i + width; i < stop; ++i) {
            d[0] = color[b[i]];
            d[1] = color[g[i]];
            d[2] = color[r[i]];
            d[3] = a ? alpha[a[i]] : 255;
            d += 4;
        }
    }
}


// Count the same float32 RGB plateaus as the Rust and Blood references.
namespace {

float magnitude(float v) {
    return v < 0.0f ? -v : v;
}

int step_between(const float* a, const float* b, int width_a, int width_b) {
    if (width_a < 6 || width_b < 6) return 0;
    float dominant = 0.0f;
    for (int c = 0; c < 3; ++c) {
        if (!(a[c] > 1.0f && a[c] < 254.0f && b[c] > 1.0f && b[c] < 254.0f)) return 0;
        const float delta = b[c] - a[c];
        if (magnitude(delta) > magnitude(dominant)) dominant = delta;
    }
    if (magnitude(dominant) < 0.5f || magnitude(dominant) > 3.0f) return 0;
    return dominant > 0.0f ? 1 : -1;
}

unsigned marked_pixels(const float* line, int length) {
    if (length < 18) return 0;
    auto* first = line;
    auto* previous = line;
    int width_previous = 0, width_before = 0;
    int previous_step = 0;
    int start = 0, plateau = 0, marked_until = 0;
    unsigned marked = 0;
    for (int k = 1; ; ++k) {
        const auto* pixel = line + 3ull * k;
        if (k < length && !(magnitude(pixel[0] - first[0]) >= 0.25f ||
                            magnitude(pixel[1] - first[1]) >= 0.25f ||
                            magnitude(pixel[2] - first[2]) >= 0.25f)) continue;
        const int width = k - start;
        const int step = step_between(previous, first, width_previous, width);
        if (step != 0 && step == previous_step) {
            if (plateau - 2 >= marked_until) marked += width_before;
            if (plateau - 1 >= marked_until) marked += width_previous;
            if (plateau >= marked_until) marked += width;
            marked_until = plateau + 1;
        }
        if (k == length) break;
        previous_step = step;
        width_before = width_previous;
        width_previous = width;
        previous = first;
        first = pixel;
        start = k;
        ++plateau;
    }
    return marked;
}

} // namespace

// RGB rows and columns are packed separately, in unmodified display levels.
extern "C" __declspec(dllexport)
unsigned long long pulse_banding(const float* horizontal, const float* vertical,
                                 int width, int height, int rows, int cols) {
    if (!horizontal || !vertical || width <= 0 || height <= 0 || rows < 0 || cols < 0) return 0;
    unsigned long long marked = 0;
    for (int row = 0; row < rows; ++row) {
        marked += marked_pixels(horizontal + 3ull * row * width, width);
    }
    for (int col = 0; col < cols; ++col) {
        marked += marked_pixels(vertical + 3ull * col * height, height);
    }
    return marked;
}


// IEEE binary16 has increasing magnitude bits. +/-0 are both nonnegative.
// Non-finite values request the original float32 classification path.
extern "C" __declspec(dllexport)
int pulse_half_flags(const half_bits* r, const half_bits* g, const half_bits* b, int pixels) {
    unsigned negatives=0, invalid=0, bright=0;
    const half_bits* channels[3]={r,g,b};
    for (auto plane : channels) {
        for (int i=0;i<pixels;++i) {
            const unsigned v=plane[i];
            invalid |= (v & 0x7fff) >= 0x7c00;
            negatives += v > 0x8000;
            bright |= v > 0x4f80 && v < 0x7c00;
        }
    }
    if (invalid) return 2;
    return (negatives*1000ull > 3ull*pixels ? 4 : 0) | (bright ? 8 : 0);
}
