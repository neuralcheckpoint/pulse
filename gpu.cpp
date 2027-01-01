#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <math.h>


// The C ABI is also linked by freestanding Blood builds.
extern "C" __declspec(selectany) int _fltused = 0;

namespace {

#include "gpu.inc"

struct Params {
    int w, h, ow, oh;
    unsigned channel, diagnostic, mode, curtain;
    float exposure;
    unsigned ready;
    unsigned reserved[2];
};
static_assert(sizeof(Params) == 48, "HLSL constant buffer layout");

template <class T>
void release(T*& object) {
    if (object) object->Release();
    object = nullptr;
}

struct Input {
    ID3D11Texture2D* texture;
    ID3D11ShaderResourceView* view;

    void clear() {
        release(view);
        release(texture);
    }
};

struct Backend {
    HMODULE d3d;

    ID3D11Device* device;
    ID3D11DeviceContext* context;
    ID3D11ComputeShader* shader;
    ID3D11Buffer* params;
    Input a, b;
    ID3D11Texture2D* target;
    ID3D11Texture2D* staging;
    ID3D11UnorderedAccessView* output;
    int w, h, ow, oh;
    int driver;
    bool unavailable;

    void clear() {
        release(context);
        a.clear();
        b.clear();
        release(output);
        release(target);
        release(staging);
        release(params);
        release(shader);
        release(device);

        if (d3d) FreeLibrary(d3d);

        d3d = nullptr;
        w = h = ow = oh = driver = 0;
        unavailable = false;
    }

    bool initialize(int requested) {
        if (driver != requested) clear();
        driver = requested;
        if (unavailable) return false;
        if (device) return true;

        if (createPipeline(static_cast<D3D_DRIVER_TYPE>(requested))) return true;
        clear();
        driver = requested;
        unavailable = true;
        return false;
    }

    bool createPipeline(D3D_DRIVER_TYPE driver_type) {
        d3d = LoadLibraryExW(L"d3d11.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);

        if (!d3d) return false;

        auto createDevice = reinterpret_cast<decltype(&D3D11CreateDevice)>(
            GetProcAddress(d3d, "D3D11CreateDevice"));


        if (!createDevice) return false;

        const D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_11_0;
        if (FAILED(createDevice(nullptr, driver_type, nullptr, 0, &level, 1,
                                D3D11_SDK_VERSION, &device, nullptr, &context))) return false;

        HRESULT result = device->CreateComputeShader(shader_bytes, sizeof(shader_bytes), nullptr, &shader);

        if (FAILED(result)) return false;

        D3D11_BUFFER_DESC desc = {};
        desc.ByteWidth = sizeof(Params);
        desc.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        return SUCCEEDED(device->CreateBuffer(&desc, nullptr, &params));
    }

    bool createInput(Input& input, int width, int height) {
        if (input.view) return true;
        D3D11_TEXTURE2D_DESC desc = {};
        desc.Width = width;
        desc.Height = height;
        desc.MipLevels = desc.ArraySize = desc.SampleDesc.Count = 1;
        // RGBA order here denotes the byte positions B, G, R, A.
        desc.Format = DXGI_FORMAT_R8G8B8A8_UINT;
        desc.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        if (FAILED(device->CreateTexture2D(&desc, nullptr, &input.texture))) return false;
        if (SUCCEEDED(device->CreateShaderResourceView(input.texture, nullptr, &input.view))) return true;
        input.clear();
        return false;
    }

    bool createOutput(int width, int height) {
        if (ow == width && oh == height) return true;

        release(output);
        release(target);
        release(staging);
        ow = oh = 0;

        D3D11_TEXTURE2D_DESC desc = {};
        desc.Width = width;
        desc.Height = height;
        desc.MipLevels = desc.ArraySize = desc.SampleDesc.Count = 1;
        desc.Format = DXGI_FORMAT_R32_UINT;
        desc.BindFlags = D3D11_BIND_UNORDERED_ACCESS;
        if (FAILED(device->CreateTexture2D(&desc, nullptr, &target)) ||
            FAILED(device->CreateUnorderedAccessView(target, nullptr, &output))) return false;

        desc.Usage = D3D11_USAGE_STAGING;
        desc.BindFlags = 0;
        desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        if (FAILED(device->CreateTexture2D(&desc, nullptr, &staging))) return false;
        ow = width;
        oh = height;
        return true;
    }

    bool render(const unsigned char* bgra, const unsigned char* other,
                unsigned char* out, const Params& p) {
        if (w != p.w || h != p.h) {
            a.clear();
            b.clear();
            w = p.w;
            h = p.h;
        }
        if ((p.mode != 2 && !createInput(a, w, h)) ||
            (p.mode != 0 && !createInput(b, w, h)) ||
            !createOutput(p.ow, p.oh)) return false;

        // The shader chooses A or B per source texel, including all bilinear
        // taps and diagnostic neighbors. Only transfer the columns it reads.
        if (p.mode == 1) {
            const UINT cut = p.curtain;
            const D3D11_BOX left{0,0,0,cut,UINT(h),1};
            const D3D11_BOX right{cut,0,0,UINT(w),UINT(h),1};
            if (cut) context->UpdateSubresource(a.texture, 0, &left, bgra, w * 4, 0);
            if (cut < UINT(w)) context->UpdateSubresource(b.texture, 0, &right, other + cut*4, w * 4, 0);
        } else {
            if (p.mode != 2) context->UpdateSubresource(a.texture, 0, nullptr, bgra, w * 4, 0);
            if (p.mode != 0) context->UpdateSubresource(b.texture, 0, nullptr, other, w * 4, 0);
        }
        context->UpdateSubresource(params, 0, nullptr, &p, 0, 0);
        ID3D11ShaderResourceView* inputs[] = {p.mode == 2 ? nullptr : a.view,
                                             p.mode == 0 ? nullptr : b.view};
        context->CSSetShader(shader, nullptr, 0);
        context->CSSetConstantBuffers(0, 1, &params);
        context->CSSetShaderResources(0, 2, inputs);
        context->CSSetUnorderedAccessViews(0, 1, &output, nullptr);
        context->Dispatch((ow + 15) / 16, (oh + 7) / 8, 1);

        ID3D11UnorderedAccessView* no_output = nullptr;
        context->CSSetUnorderedAccessViews(0, 1, &no_output, nullptr);
        inputs[0] = inputs[1] = nullptr;
        context->CSSetShaderResources(0, 2, inputs);
        context->CopyResource(staging, target);

        D3D11_MAPPED_SUBRESOURCE map = {};
        if (FAILED(context->Map(staging, 0, D3D11_MAP_READ, 0, &map))) {
            if (FAILED(device->GetDeviceRemovedReason())) {
                const int old_driver = driver;
                clear();
                driver = old_driver;
                unavailable = true;
            }
            return false;
        }
        const auto* pixels = static_cast<const unsigned char*>(map.pData);
        const unsigned stride = ow * 4;
        for (int y = 0; y < oh; ++y) {
            auto* dst = out + y * stride;
            const auto* src = pixels + y * map.RowPitch;
            size_t count = stride;
            // Keep the copy independent of a C runtime on Windows x64.
            __asm__("rep movsb" : "+D"(dst), "+S"(src), "+c"(count) : : "memory");
        }
        context->Unmap(staging, 0);
        return true;
    }
};

Backend backend = {};
SRWLOCK gpu_lock = SRWLOCK_INIT;

bool validSize(int n) {
    return n > 0 && n <= D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION;
}

} // namespace

// Input and output are tightly packed top-down BGRA8. The caller owns all buffers.
extern "C" int pulse_gpu(const unsigned char* bgra, int w, int h, unsigned char* out,
                         int ow, int oh, int canal, double stops, int diag, int modo,
                         const unsigned char* b, double cortina, int flags) {
    if (!bgra || !out || !validSize(w) || !validSize(h) || !validSize(ow) || !validSize(oh) ||
        canal < 0 || canal > 5 || diag < 0 || diag > 9 || diag == 5 ||
        modo < 0 || modo > 3 || (modo && !b) || (flags & ~3)) return 0;

    const bool ready = (flags & 2) != 0;
    if (ready || stops != stops) stops = 0.0;
    if (stops < -64.0) stops = -64.0;
    if (stops > 64.0) stops = 64.0;
    if (!(cortina >= 0.0)) cortina = 0.0;
    if (cortina > 1.0) cortina = 1.0;

    const Params p = {w, h, ow, oh, static_cast<unsigned>(canal), static_cast<unsigned>(diag),
                      static_cast<unsigned>(modo), static_cast<unsigned>(cortina * w),
                      static_cast<float>(stops), ready ? 1u : 0u, {}};
    const auto driver = (flags & 1) ? D3D_DRIVER_TYPE_WARP : D3D_DRIVER_TYPE_HARDWARE;
    AcquireSRWLockExclusive(&gpu_lock);
    const bool ok = backend.initialize(driver) && backend.render(bgra, b, out, p);
    ReleaseSRWLockExclusive(&gpu_lock);
    return ok ? 1 : 0;
}

extern "C" void pulse_gpu_prepare(int warp) {
    AcquireSRWLockExclusive(&gpu_lock);
    backend.initialize(warp ? D3D_DRIVER_TYPE_WARP : D3D_DRIVER_TYPE_HARDWARE);
    ReleaseSRWLockExclusive(&gpu_lock);
}

extern "C" void pulse_gpu_close() {
    AcquireSRWLockExclusive(&gpu_lock);
    backend.clear();
    ReleaseSRWLockExclusive(&gpu_lock);
}


#pragma clang fp contract(off)

// CPU scopes. Count the same grid and quantize with the same operations as cores.blood.
namespace {

struct ScopeCounts {
    unsigned hist[256 * 3];
    unsigned wave[256 * 256 * 3];
    unsigned vector[256 * 256];
};

struct ScopeDraw {
    unsigned char lut[1024] = {};
    double peak;
    unsigned char brightness(unsigned n) {
        if (!n) return 16;
        if (n < sizeof lut && lut[n]) return lut[n];
        const auto value = static_cast<unsigned char>(48.0 + 207.0 * log(1.0 + n) / peak);
        if (n < sizeof lut) lut[n] = value;
        return value;
    }
};

unsigned scope_byte(double x) {
    x = x < 0.0 ? 0.0 : x > 1.0 ? 1.0 : x;
    return static_cast<unsigned>(x * 255.0 + 0.5);
}

} // namespace

extern "C" int pulse_scopes_cpu(const unsigned char* bgra, int w, int h, unsigned char* hist,
                                unsigned char* wave, unsigned char* vector,
                                const unsigned char* b_bgra, int curtain) {
    if (!bgra || !hist || !wave || !vector || w <= 0 || h <= 0) return 0;
    auto heap = GetProcessHeap();
    auto* counts = static_cast<ScopeCounts*>(HeapAlloc(heap, HEAP_ZERO_MEMORY, sizeof(ScopeCounts)));
    if (!counts) return 0;

    const size_t width = w, height = h;
    const size_t cut = !b_bgra || curtain >= w ? width : curtain < 0 ? 0 : curtain;
    size_t step = 1;
    while (step * step * 250000 < width * height) ++step;
    double normalized[256];
    for (unsigned i = 0; i < 256; ++i) normalized[i] = static_cast<double>(i) / 255.0;
    for (size_t y = 0; y < height; y += step) {
        const auto* row = bgra + y * width * 4;
        const auto* row_b = cut < width ? b_bgra + y * width * 4 : row;
        for (size_t x = 0; x < width; x += step) {
            const auto* p = (x < cut ? row : row_b) + 4 * x;
            const unsigned c0 = static_cast<unsigned>(x * 256 / width);
            const unsigned limit = static_cast<unsigned>((x + step) * 256 / width);
            const unsigned c1 = limit > 256 ? 256 : limit <= c0 ? c0 + 1 : limit;
            for (unsigned k = 0; k < 3; ++k) {
                const unsigned bin = p[k];
                ++counts->hist[bin * 3 + k];
                auto* line = counts->wave + (255 - bin) * 768;
                for (unsigned c = c0; c < c1; ++c) ++line[c * 3 + k];
            }
            const double b = normalized[p[0]], g = normalized[p[1]], r = normalized[p[2]];
            const double l = 0.2126 * r + 0.7152 * g + 0.0722 * b;
            const unsigned vx = scope_byte(0.5 + (b - l) / 1.8556);
            const unsigned vy = scope_byte(0.5 - (r - l) / 1.5748);
            ++counts->vector[vy * 256 + vx];
        }
    }

    unsigned hp = 1, op = 1, vp = 1;
    for (unsigned i = 3; i < 765; ++i) {
        if (counts->hist[i] > hp) hp = counts->hist[i];
    }
    for (unsigned n : counts->wave) if (n > op) op = n;
    for (unsigned n : counts->vector) if (n > vp) vp = n;
    ScopeDraw ow{{}, log(1.0 + op)}, vw{{}, log(1.0 + vp)};
    for (unsigned y = 0; y < 96; ++y) {
        for (unsigned x = 0; x < 256; ++x) {
            auto* pixel = hist + (y * 256 + x) * 4;
            for (unsigned k = 0; k < 3; ++k) {
                pixel[k] = counts->hist[x * 3 + k] * 96u > (95 - y) * hp ? 208 : 16;
            }
            pixel[3] = 255;
        }
    }
    for (unsigned i = 0; i < 256 * 256; ++i) {
        auto* wp = wave + i * 4;
        auto* vpixel = vector + i * 4;
        for (unsigned k = 0; k < 3; ++k) wp[k] = ow.brightness(counts->wave[i * 3 + k]);
        wp[3] = 255;
        const unsigned char v = vw.brightness(counts->vector[i]);
        vpixel[0] = v;
        vpixel[1] = v;
        vpixel[2] = v;
        vpixel[3] = 255;
    }

    HeapFree(heap, 0, counts);
    return 1;
}


// Eight neighboring candidates share one template load. Each accumulator
// visits the same 1089 samples in row order, without fused operations.
extern "C" void pulse_costs_h(const double* area, const double* model, double energy, double* out) {
    for (int y=0; y<97; ++y) {
        for (int x=0; x<97; x+=8) {
            // The final block overlaps seven previously computed positions.
            const int col=x==96 ? 89 : x;
            double sums[8]={}, squares[8]={}, cross[8]={};
            for (int j=0; j<33; ++j) {
                const double* row=area+(y+j)*129+col;
                for (int i=0; i<33; ++i) {
                    const double m=model[j*33+i];
                    #pragma clang loop unroll(full)
                    for (int k=0; k<8; ++k) {
                        double v=row[i+k];
                        sums[k]+=v;
                        squares[k]+=v*v;
                        cross[k]+=v*m;
                    }
                }
            }
            for (int k=0; k<8; ++k)
                out[y*97+col+k]=squares[k]-sums[k]*sums[k]/1089.0-2.0*cross[k]+energy;
        }
    }
}
