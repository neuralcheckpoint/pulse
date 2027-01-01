#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0600
#include <windows.h>
#include <stdint.h>

static void convert709(const unsigned char*,unsigned char*,unsigned,unsigned);

namespace {
// Queue a bounded lead on machines with enough free RAM. If A waits for
// a skipped frame, B must be able to decode the same gap in parallel.
constexpr unsigned minimum_depth = 2;
unsigned depth_for(uint64_t size, bool prores) {
    MEMORYSTATUSEX m{};
    m.dwLength = sizeof(m);
    if (!GlobalMemoryStatusEx(&m) || m.ullAvailPhys < (12ULL << 30)) return minimum_depth;
    // Keep a longer queue for full UHD BGRA only when both live feeds
    // can fit without pressuring the system. Background QC stays shallow.
    if (prores && size==33177600 && m.ullAvailPhys >= (24ULL << 30) &&
        GetPriorityClass(GetCurrentProcess()) != IDLE_PRIORITY_CLASS &&
        GetPriorityClass(GetCurrentProcess()) != BELOW_NORMAL_PRIORITY_CLASS)
        return 32;
    constexpr uint64_t budget = 320ULL << 20;
    return size * 10 <= budget ? 10 : 5;
}
constexpr unsigned max_streams = 3;
constexpr uint64_t max_frame = 64ULL * 1024 * 1024;

struct Stream {
    HANDLE pipe;
    HANDLE worker;
    unsigned char *storage;
    SIZE_T size;
    SRWLOCK lock;
    CONDITION_VARIABLE change;
    volatile LONG refs;
    volatile LONG stop;
    unsigned width, height;
    unsigned depth;
    unsigned first;
    unsigned ready;
    bool finished;
};

struct Entry {
    uint64_t handle;
    Stream *stream;
};

// API calls are serialized by the UI thread. Workers own only their Stream.
Entry active[max_streams]{};

void release(Stream *s) {
    if (InterlockedDecrement(&s->refs) != 0) return;
    if (s->pipe) CloseHandle(s->pipe);
    if (s->storage) VirtualFree(s->storage, 0, MEM_RELEASE);
    HeapFree(GetProcessHeap(), 0, s);
}

bool stopping(Stream *s) {
    return InterlockedCompareExchange(&s->stop, 0, 0) != 0;
}

bool read_frame(Stream *s, unsigned char *dst) {
    SIZE_T read = 0;
    while (read < s->size && !stopping(s)) {
        DWORD got = 0;
        if (!ReadFile(s->pipe, dst + read, static_cast<DWORD>(s->size - read), &got, nullptr) || !got)
            return false;
        read += got;
    }
    return read == s->size;
}

DWORD WINAPI prefetch(void *arg) {
    auto *s = static_cast<Stream *>(arg);
    AcquireSRWLockExclusive(&s->lock);
    while (!stopping(s)) {
        while (s->ready == s->depth && !stopping(s))
            SleepConditionVariableSRW(&s->change, &s->lock, INFINITE, 0);
        if (stopping(s)) break;

        const unsigned tail = (s->first + s->ready) % s->depth;
        ReleaseSRWLockExclusive(&s->lock);
        const bool complete = read_frame(s, s->storage + s->size * tail);
        AcquireSRWLockExclusive(&s->lock);
        if (!complete || stopping(s)) break;
        ++s->ready;
        WakeAllConditionVariable(&s->change);
    }
    s->finished = true;
    WakeAllConditionVariable(&s->change);
    ReleaseSRWLockExclusive(&s->lock);
    release(s);
    return 0;
}

Entry *find(uint64_t handle) {
    for (auto &e : active) if (e.handle == handle && e.stream) return &e;
    return nullptr;
}

Stream *open(uint64_t handle, uint64_t size, bool prores=false) {
    if (!handle || !size || size > max_frame) return nullptr;
    Entry *slot = nullptr;
    for (auto &e : active) if (!e.stream) { slot = &e; break; }
    if (!slot) return nullptr;

    auto *s = static_cast<Stream *>(HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(Stream)));
    if (!s) return nullptr;
    s->refs = 1;
    s->size = static_cast<SIZE_T>(size);
    InitializeSRWLock(&s->lock);
    InitializeConditionVariable(&s->change);

    const HANDLE process = GetCurrentProcess();
    const HANDLE original = reinterpret_cast<HANDLE>(handle & 0xffffffffULL);
    if (!DuplicateHandle(process, original, process, &s->pipe, 0, FALSE, DUPLICATE_SAME_ACCESS)) {
        release(s);
        return nullptr;
    }
    s->depth = depth_for(size,prores);
    for (;;) {
        s->storage = static_cast<unsigned char *>(VirtualAlloc(nullptr, s->size * s->depth,
                                                              MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
        if (s->storage || s->depth == minimum_depth) break;
        s->depth = minimum_depth;
    }
    if (!s->storage) {
        release(s);
        return nullptr;
    }
    s->refs = 2;
    s->worker = CreateThread(nullptr, 0, prefetch, s, 0, nullptr);
    if (!s->worker) {
        s->refs = 1;
        release(s);
        return nullptr;
    }
    *slot = {handle, s};
    return s;
}
} // namespace

extern "C" int pulse_prefetch_start(uint64_t handle, uint64_t size) {
    if (auto *e = find(handle)) return e->stream->size == size ? 1 : 0;
    return open(handle, size) ? 1 : -1;
}

extern "C" int pulse_prefetch_planar(uint64_t handle, int w, int h) {
    if (w < 3840 || h < 2160 || (w & 31) || (h & 1) || uint64_t(w)*h > 16777216 || find(handle)) return 0;
    auto *s = open(handle, uint64_t(w)*h*3/2);
    if (!s) return 0;
    // Only the consumer accesses these fields. The producer reads raw bytes.
    s->width=w;
    s->height=h;
    return 1;
}

static int consume(uint64_t handle, unsigned char *dst, uint64_t size, int mode, bool poll) {
    const bool discard=mode==1;
    if (!discard && !dst) return 0;
    auto *e = find(handle);
    if (poll && (!e || !e->stream->width)) return -1;
    if (mode==2 && !e) return -1;
    auto *s = e ? e->stream : open(handle, size, mode==3);
    if (!s) return -1;
    // Mixing byte sizes after prefetch would break the stream's frame boundaries.
    if ((s->width ? uint64_t(s->width)*s->height*4 : s->size) != size) return 0;

    AcquireSRWLockExclusive(&s->lock);
    if (poll && !s->ready && !s->finished) {
        ReleaseSRWLockExclusive(&s->lock);
        return 2;
    }
    while (!s->ready && !s->finished)
        SleepConditionVariableSRW(&s->change, &s->lock, INFINITE, 0);
    if (!s->ready) {
        ReleaseSRWLockExclusive(&s->lock);
        return 0;
    }
    if (!discard) {
        const auto *frame = s->storage + s->first * s->size;
        // Keep the slot occupied until the copy finishes, allowing the other
        // slot to fill in parallel.
        ReleaseSRWLockExclusive(&s->lock);
        if (s->width) convert709(frame,dst,s->width,s->height);
        else CopyMemory(dst, frame, s->size);
        AcquireSRWLockExclusive(&s->lock);
    }
    s->first = (s->first + 1) % s->depth;
    --s->ready;
    WakeAllConditionVariable(&s->change);
    ReleaseSRWLockExclusive(&s->lock);
    return 1;
}

extern "C" int pulse_prefetch_read(uint64_t handle, unsigned char *dst, uint64_t size, int mode) {
    return consume(handle,dst,size,mode,false);
}

extern "C" int pulse_prefetch_try(uint64_t handle, unsigned char *dst, uint64_t size) {
    return consume(handle,dst,size,2,true);
}

extern "C" void pulse_prefetch_close(uint64_t handle) {
    auto *e = find(handle);
    if (!e) return;
    auto *s = e->stream;
    *e = {};

    AcquireSRWLockExclusive(&s->lock);
    InterlockedExchange(&s->stop, 1);
    WakeAllConditionVariable(&s->change);
    ReleaseSRWLockExclusive(&s->lock);

    // Retry cancellation to cover entry into ReadFile between the stop check
    // and the first cancellation. The worker retains a reference if it has
    // not unwound by the time the caller closes the producer.
    const ULONGLONG deadline = GetTickCount64() + 32;
    while (WaitForSingleObject(s->worker, 0) == WAIT_TIMEOUT) {
        CancelSynchronousIo(s->worker);
        if (WaitForSingleObject(s->worker, 1) != WAIT_TIMEOUT || GetTickCount64() >= deadline) break;
    }
    CloseHandle(s->worker);
    release(s);
}
#include <emmintrin.h>
#include <stddef.h>

// Match the unscaled FFmpeg BGRA fast path for limited-range BT.709.
// Q13 products are floored individually before the per-channel sums.
static void convert709(const unsigned char *yuv, unsigned char *bgra, unsigned w, unsigned h) {
    const size_t pixels = static_cast<size_t>(w) * h;
    const auto zero = _mm_setzero_si128();
    const auto opaque = _mm_set1_epi8(-1);
    const auto y_offset = _mm_set1_epi16(16 * 8);
    const auto uv_offset = _mm_set1_epi16(128 * 8);
    const auto cy = _mm_set1_epi16(9539);
    const auto cbu = _mm_set1_epi16(17305);
    const auto cgu = _mm_set1_epi16(-1747);
    const auto cgv = _mm_set1_epi16(-4366);
    const auto crv = _mm_set1_epi16(14686);

    for (unsigned j = 0; j < h; j += 2) {
        const size_t row = static_cast<size_t>(j) * w;
        const auto *y = yuv + row;
        const auto *u = yuv + pixels + row / 4;
        const auto *v = u + pixels / 4;
        auto *dst = bgra + row * 4;

        for (unsigned x = 0; x < w; x += 16) {
            auto expand_chroma = [&](const unsigned char *p) {
                const auto s = _mm_loadl_epi64(reinterpret_cast<const __m128i *>(p));
                return _mm_sub_epi16(_mm_slli_epi16(_mm_unpacklo_epi8(s, zero), 3), uv_offset);
            };
            const auto uc = expand_chroma(u + x / 2);
            const auto vc = expand_chroma(v + x / 2);
            const auto bu = _mm_mulhi_epi16(uc, cbu);
            const auto green = _mm_add_epi16(_mm_mulhi_epi16(uc, cgu), _mm_mulhi_epi16(vc, cgv));
            const auto rv = _mm_mulhi_epi16(vc, crv);

            auto emit_row = [&](const unsigned char *src, unsigned char *out) {
                const auto ys = _mm_loadu_si128(reinterpret_cast<const __m128i *>(src));
                const auto lo = _mm_mulhi_epi16(
                    _mm_sub_epi16(_mm_slli_epi16(_mm_unpacklo_epi8(ys, zero), 3), y_offset), cy);
                const auto hi = _mm_mulhi_epi16(
                    _mm_sub_epi16(_mm_slli_epi16(_mm_unpackhi_epi8(ys, zero), 3), y_offset), cy);
                auto finalize = [&](const __m128i chroma) {
                    return _mm_packus_epi16(_mm_add_epi16(lo, _mm_unpacklo_epi16(chroma, chroma)),
                                            _mm_add_epi16(hi, _mm_unpackhi_epi16(chroma, chroma)));
                };
                const auto b = finalize(bu);
                const auto g = finalize(green);
                const auto r = finalize(rv);
                const auto bg0 = _mm_unpacklo_epi8(b, g);
                const auto bg1 = _mm_unpackhi_epi8(b, g);
                const auto ra0 = _mm_unpacklo_epi8(r, opaque);
                const auto ra1 = _mm_unpackhi_epi8(r, opaque);
                _mm_storeu_si128(reinterpret_cast<__m128i *>(out), _mm_unpacklo_epi16(bg0, ra0));
                _mm_storeu_si128(reinterpret_cast<__m128i *>(out + 16), _mm_unpackhi_epi16(bg0, ra0));
                _mm_storeu_si128(reinterpret_cast<__m128i *>(out + 32), _mm_unpacklo_epi16(bg1, ra1));
                _mm_storeu_si128(reinterpret_cast<__m128i *>(out + 48), _mm_unpackhi_epi16(bg1, ra1));
            };
            emit_row(y + x, dst + static_cast<size_t>(x) * 4);
            emit_row(y + w + x, dst + (static_cast<size_t>(w) + x) * 4);
        }
    }
}

