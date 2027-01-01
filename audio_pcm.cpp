#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <mmreg.h>
#include <stdint.h>
#include <new>

namespace {
constexpr uint32_t rate = 48000;
constexpr uint32_t channels = 2;
constexpr uint32_t align = channels * sizeof(float);
constexpr uint32_t frames = 480;
// Keep enough look-ahead to survive a busy 4K decode. Only samples
// reported as played advance the clock, never the submitted count.
constexpr uint32_t slots = 12;
enum Clock { starting, pcm, unavailable };

struct Session {
    volatile LONG refs = 2;
    volatile LONG state = starting;
    volatile LONG volume = 100;
    alignas(8) volatile LONG64 played = 0;
    double start = 0.0;
    double speed = 1.0;
    bool zero = false;
    HANDLE stop = nullptr;
    HANDLE job = nullptr;
    HANDLE child = nullptr;
    HANDLE pipe = nullptr;
    wchar_t *decoder = nullptr;
    wchar_t *fallback = nullptr;
    wchar_t *dump = nullptr;
};

struct Slot {
    WAVEHDR hdr{};
    uint32_t bytes = 0;
    uint32_t written = 0;
    float data[frames * channels]{};
};

struct Sink {
    HWAVEOUT wave = nullptr;
    HANDLE wake = nullptr;
    HANDLE dump = INVALID_HANDLE_VALUE;
    Slot queue[slots];
    uint32_t head = 0;
    uint32_t queued = 0;
    uint32_t prepared = 0;
    uint64_t sent = 0;
    uint64_t played = 0;
    uint64_t done = 0;
    uint64_t position_epoch = 0;
    uint32_t previous_position = 0;
    DWORD position_kind = 0;
    LARGE_INTEGER tick{};
    LARGE_INTEGER frequency{};
    double fraction = 0.0;
};

wchar_t *copy_wide(const wchar_t *s) {
    if (!s) return nullptr;
    const SIZE_T size = (static_cast<SIZE_T>(lstrlenW(s)) + 1) * sizeof(wchar_t);
    auto *r = static_cast<wchar_t *>(HeapAlloc(GetProcessHeap(), 0, size));
    if (r) CopyMemory(r, s, size);
    return r;
}

void close_process(HANDLE process) {
    if (!process) return;
    if (WaitForSingleObject(process, 0) == WAIT_TIMEOUT) {
        TerminateProcess(process, 1);
        WaitForSingleObject(process, 1000);
    }
    CloseHandle(process);
}

void close_decoder(Session *s) {
    if (s->pipe) CloseHandle(s->pipe);
    s->pipe = nullptr;
    close_process(s->child);
    s->child = nullptr;
}

void release(Session *s) {
    if (InterlockedDecrement(&s->refs) != 0) return;
    if (s->stop) CloseHandle(s->stop);
    if (s->job) CloseHandle(s->job);
    if (s->decoder) HeapFree(GetProcessHeap(), 0, s->decoder);
    if (s->fallback) HeapFree(GetProcessHeap(), 0, s->fallback);
    if (s->dump) HeapFree(GetProcessHeap(), 0, s->dump);
    delete s;
}

bool stopped(Session *s) {
    return WaitForSingleObject(s->stop, 0) != WAIT_TIMEOUT;
}

void fallback(Session *s) {
    InterlockedExchange(&s->state, unavailable);
    if (s->dump || s->zero || !s->fallback || !*s->fallback || stopped(s)) return;
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION info{};
    if (!CreateProcessW(nullptr, s->fallback, nullptr, nullptr, FALSE,
                        CREATE_NO_WINDOW | CREATE_SUSPENDED, nullptr, nullptr, &startup, &info)) return;
    if (s->job) AssignProcessToJobObject(s->job, info.hProcess);
    if (!stopped(s)) {
        ResumeThread(info.hThread);
        HANDLE handles[] = {s->stop, info.hProcess};
        WaitForMultipleObjects(2, handles, FALSE, INFINITE);
    }
    CloseHandle(info.hThread);
    close_process(info.hProcess);
}

bool start_decoder(Session *s) {
    SECURITY_ATTRIBUTES inherit{sizeof(inherit), nullptr, TRUE};
    HANDLE writer = nullptr;
    if (!CreatePipe(&s->pipe, &writer, &inherit, 65536)) return false;
    const HANDLE nul = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE,
                                  FILE_SHARE_READ | FILE_SHARE_WRITE, &inherit, OPEN_EXISTING, 0, nullptr);
    bool started = false;
    if (nul != INVALID_HANDLE_VALUE && SetHandleInformation(s->pipe, HANDLE_FLAG_INHERIT, 0)) {
        STARTUPINFOEXW startup{};
        startup.StartupInfo.cb = sizeof(startup);
        startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
        startup.StartupInfo.hStdInput = nul;
        startup.StartupInfo.hStdOutput = writer;
        startup.StartupInfo.hStdError = nul;
        SIZE_T bytes = 0;
        InitializeProcThreadAttributeList(nullptr, 1, 0, &bytes);
        startup.lpAttributeList = static_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(HeapAlloc(GetProcessHeap(), 0, bytes));
        if (startup.lpAttributeList) {
            if (InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &bytes)) {
                HANDLE stdio[] = {writer, nul};
                PROCESS_INFORMATION info{};
                if (UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                              stdio, sizeof(stdio), nullptr, nullptr) &&
                    CreateProcessW(nullptr, s->decoder, nullptr, nullptr, TRUE,
                                   CREATE_NO_WINDOW | CREATE_SUSPENDED | EXTENDED_STARTUPINFO_PRESENT,
                                   nullptr, nullptr, &startup.StartupInfo, &info)) {
                    s->child = info.hProcess;
                    if (s->job) AssignProcessToJobObject(s->job, info.hProcess);
                    started = !stopped(s) && ResumeThread(info.hThread) != DWORD(-1);
                    CloseHandle(info.hThread);
                }
                DeleteProcThreadAttributeList(startup.lpAttributeList);
            }
            HeapFree(GetProcessHeap(), 0, startup.lpAttributeList);
        }
    }
    if (nul != INVALID_HANDLE_VALUE) CloseHandle(nul);
    CloseHandle(writer);
    if (!started) close_decoder(s);
    return started;
}

bool open_sink(Sink &d, const wchar_t *dump) {
    if (dump) {
        d.dump = CreateFileW(dump, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                             nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        return d.dump != INVALID_HANDLE_VALUE &&
               QueryPerformanceFrequency(&d.frequency) && QueryPerformanceCounter(&d.tick);
    }
    WAVEFORMATEX w{};
    w.wFormatTag = WAVE_FORMAT_IEEE_FLOAT;
    w.nChannels = channels;
    w.nSamplesPerSec = rate;
    w.nAvgBytesPerSec = rate * align;
    w.nBlockAlign = align;
    w.wBitsPerSample = 32;
    d.wake = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    if (waveOutOpen(&d.wave, WAVE_MAPPER, &w, reinterpret_cast<DWORD_PTR>(d.wake), 0,
                    d.wake ? CALLBACK_EVENT : CALLBACK_NULL) != MMSYSERR_NOERROR) {
        if (d.wake) CloseHandle(d.wake);
        d.wake = nullptr;
        d.wave = nullptr;
        return false;
    }
    for (auto &slot : d.queue) {
        slot.hdr.lpData = reinterpret_cast<char *>(slot.data);
        slot.hdr.dwBufferLength = sizeof(slot.data);
        if (waveOutPrepareHeader(d.wave, &slot.hdr, sizeof(slot.hdr)) != MMSYSERR_NOERROR) return false;
        ++d.prepared;
    }
    return true;
}

void close_sink(Sink &d) {
    if (d.dump != INVALID_HANDLE_VALUE) CloseHandle(d.dump);
    if (!d.wave) return;
    waveOutReset(d.wave);
    for (uint32_t i = 0; i < d.prepared; ++i)
        waveOutUnprepareHeader(d.wave, &d.queue[i].hdr, sizeof(WAVEHDR));
    waveOutClose(d.wave);
    if (d.wake) CloseHandle(d.wake);
}

void pop(Sink &d) {
    auto &slot = d.queue[d.head];
    d.done += slot.bytes / align;
    slot.bytes = 0;
    slot.written = 0;
    d.head = (d.head + 1) % slots;
    --d.queued;
}

void wave_position(Sink &d) {
    while (d.queued && (d.queue[d.head].hdr.dwFlags & WHDR_DONE)) pop(d);
    // Query the actual device cursor, bounded by completed and submitted audio.
    MMTIME now{};
    now.wType = TIME_SAMPLES;
    uint64_t position = d.done;
    if (waveOutGetPosition(d.wave, &now, sizeof(now)) == MMSYSERR_NOERROR &&
        (now.wType == TIME_SAMPLES || now.wType == TIME_BYTES)) {
        const uint32_t count = now.wType == TIME_SAMPLES ? now.u.sample : now.u.cb;
        if (d.position_kind == now.wType && d.previous_position > count &&
            d.previous_position - count > 0x80000000UL) d.position_epoch += 1ULL << 32;
        if (d.position_kind != now.wType) d.position_epoch = 0;
        d.position_kind = now.wType;
        d.previous_position = count;
        const uint64_t extended = d.position_epoch + count;
        position = now.wType == TIME_SAMPLES ? extended : extended / align;
    }
    if (position < d.done) position = d.done;
    if (position > d.sent) position = d.sent;
    if (position > d.played) d.played = position;
}

bool dump_position(Sink &d) {
    LARGE_INTEGER now{};
    if (!QueryPerformanceCounter(&now)) return false;
    const double delta = (now.QuadPart - d.tick.QuadPart) * (double(rate) / d.frequency.QuadPart);
    d.tick = now;
    if (!d.queued) {
        d.fraction = 0.0;
        return true;
    }
    const double credit = delta + d.fraction;
    uint64_t budget = static_cast<uint64_t>(credit);
    d.fraction = credit - static_cast<double>(budget);
    while (budget && d.queued) {
        auto &slot = d.queue[d.head];
        const uint32_t remain = (slot.bytes - slot.written) / align;
        const uint32_t count = budget < remain ? static_cast<uint32_t>(budget) : remain;
        DWORD wrote = 0;
        if (!WriteFile(d.dump, reinterpret_cast<const char *>(slot.data) + slot.written,
                       count * align, &wrote, nullptr) || wrote != count * align) return false;
        slot.written += wrote;
        d.played += count;
        budget -= count;
        if (slot.written == slot.bytes) pop(d);
    }
    if (!d.queued) d.fraction = 0.0;
    return true;
}

enum Read { waiting, full, eof, failed };

Read fill(Session *s, Slot &slot) {
    auto *data = reinterpret_cast<char *>(slot.data);
    while (slot.bytes < sizeof(slot.data)) {
        DWORD available = 0;
        if (!PeekNamedPipe(s->pipe, nullptr, 0, nullptr, &available, nullptr) || !available) {
            if (WaitForSingleObject(s->child, 0) != WAIT_OBJECT_0) return waiting;
            // Recheck after observing process exit, which races its last write.
            if (!PeekNamedPipe(s->pipe, nullptr, 0, nullptr, &available, nullptr) || !available) {
                DWORD exit_code = 1;
                return GetExitCodeProcess(s->child, &exit_code) && !exit_code ? eof : failed;
            }
        }
        const DWORD left = sizeof(slot.data) - slot.bytes;
        DWORD got = 0;
        if (!ReadFile(s->pipe, data + slot.bytes, available < left ? available : left, &got, nullptr) ||
            !got) return failed;
        slot.bytes += got;
    }
    return full;
}

bool submit(Sink &d, Slot &slot, LONG volume, bool zero) {
    const float gain = static_cast<float>(volume) * 0.01f;
    if ((d.wave && zero) || volume == 0) ZeroMemory(slot.data,slot.bytes);
    else if (volume != 100) {
        for (uint32_t i = 0; i < slot.bytes / sizeof(float); ++i) slot.data[i] *= gain;
    }
    if (d.wave) {
        slot.hdr.dwBufferLength = slot.bytes;
        if (waveOutWrite(d.wave, &slot.hdr, sizeof(slot.hdr)) != MMSYSERR_NOERROR) return false;
    }
    d.sent += slot.bytes / align;
    ++d.queued;
    return true;
}

void play(Session *s, Sink &d) {
    InterlockedExchange(&s->state, pcm);
    bool end = false;
    while (!stopped(s)) {
        if (d.wave) wave_position(d);
        else if (!dump_position(d)) break;
        InterlockedExchange64(&s->played, d.played);
        while (d.queued < slots && !stopped(s)) {
            auto &slot = d.queue[(d.head + d.queued) % slots];
            if (!end) {
                const Read r = fill(s, slot);
                if (r == waiting) break;
                if (r == failed) return;
                end = r == eof;
                if (end) {
                    if (slot.bytes % align) return;
                    close_decoder(s);
                }
            }
            if (end && !slot.bytes) {
                ZeroMemory(slot.data, sizeof(slot.data));
                slot.bytes = sizeof(slot.data);
            }
            if (!submit(d, slot, InterlockedCompareExchange(&s->volume, 0, 0), s->zero)) return;
        }
        if (d.wake && d.queued == slots) {
            HANDLE events[] = {s->stop, d.wake};
            const DWORD ev = WaitForMultipleObjects(2, events, FALSE, 12);
            if (ev == WAIT_OBJECT_0 || ev == WAIT_FAILED) break;
        } else if (WaitForSingleObject(s->stop, 2) != WAIT_TIMEOUT) break;
    }
}

DWORD WINAPI run(void *arg) {
    auto *s = static_cast<Session *>(arg);
    Sink sink;
    s->job = CreateJobObjectW(nullptr, nullptr);
    if (s->job) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if (!SetInformationJobObject(s->job, JobObjectExtendedLimitInformation, &limits, sizeof(limits))) {
            CloseHandle(s->job);
            s->job = nullptr;
        }
    }
    // Open the decoder before initializing the endpoint. The first samples
    // can fill the bounded pipe while the Windows mixer opens the device.
    const bool open = !stopped(s) && start_decoder(s) && !stopped(s) && open_sink(sink, s->dump);
    if (open && sink.wave) SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL);
    if (open) play(s, sink);
    InterlockedExchange(&s->state, unavailable);
    close_sink(sink);
    close_decoder(s);
    if (!open || !sink.sent) fallback(s);
    release(s);
    return 0;
}
} // namespace

extern "C" uint64_t pulse_audio_start(const wchar_t *decoder_command, const wchar_t *fallback_command,
                                     const wchar_t *dump_path, double start, double speed, uint32_t volume, uint32_t zero) {
    auto *s = new (std::nothrow) Session;
    if (!s) return 0;
    s->decoder = copy_wide(decoder_command);
    s->fallback = copy_wide(fallback_command);
    if (dump_path && *dump_path) s->dump = copy_wide(dump_path);
    s->stop = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    if (!s->stop || !s->decoder || (dump_path && *dump_path && !s->dump)) {
        s->refs = 1;
        release(s);
        return 0;
    }
    s->start = start;
    s->speed = speed;
    s->zero = zero != 0;
    s->volume = volume;
    if (const HANDLE thread = CreateThread(nullptr, 0, run, s, 0, nullptr)) {
        CloseHandle(thread);
        return reinterpret_cast<uint64_t>(s);
    }
    s->refs = 1;
    release(s);
    return 0;
}

extern "C" void pulse_audio_stop(uint64_t handle) {
    if (!handle) return;
    auto *s = reinterpret_cast<Session *>(handle);
    SetEvent(s->stop);
    release(s);
}

extern "C" double pulse_audio_time(uint64_t handle) {
    if (!handle) return -1.0;
    auto *s = reinterpret_cast<Session *>(handle);
    if (InterlockedCompareExchange(&s->state, 0, 0) == unavailable) return -1.0;
    const uint64_t played = InterlockedCompareExchange64(&s->played, 0, 0);
    return s->start + (static_cast<double>(played) / rate) * s->speed;
}

extern "C" void pulse_audio_volume(uint64_t handle, uint32_t volume) {
    if (handle) InterlockedExchange(&reinterpret_cast<Session *>(handle)->volume, volume);
}
