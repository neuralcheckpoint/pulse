#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d11.h>

extern "C" __declspec(selectany) int _fltused = 0;

namespace {

#include "lut.inc"

constexpr UINT lut_size = 129;
constexpr UINT lut_row_pitch = lut_size * 4 * sizeof(unsigned short);

struct Params {
    UINT w, h;
    float gain;
    UINT has_alpha;
};
static_assert(sizeof(Params) == 16, "HLSL constant buffer layout");

template<class T>
void release(T*& object) {
    if (object) object->Release();
    object = nullptr;
}

struct Backend {
    HMODULE d3d;
    ID3D11Device* device;
    ID3D11DeviceContext* context;
    ID3D11ComputeShader* shader;
    ID3D11Buffer* params;
    ID3D11Texture3D* lut;
    ID3D11ShaderResourceView* lut_view;
    ID3D11SamplerState* sampler;

    ID3D11Texture2D* planes;
    ID3D11ShaderResourceView* input;
    ID3D11Texture2D* result;
    ID3D11UnorderedAccessView* output;
    ID3D11Texture2D* staging;
    UINT w, h, slices;
    int driver;
    bool unavailable;

    void clearFrame() {
        release(input);
        release(planes);
        release(output);
        release(result);
        release(staging);
        w = h = slices = 0;
    }

    void clear() {
        release(context);
        clearFrame();
        release(sampler);
        release(lut_view);
        release(lut);
        release(params);
        release(shader);
        release(device);
        if (d3d) FreeLibrary(d3d);
        d3d = nullptr;
        driver = 0;
        unavailable = false;
    }

    bool createPipeline(D3D_DRIVER_TYPE type) {
        d3d = LoadLibraryExW(L"d3d11.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!d3d) return false;
        auto createDevice = reinterpret_cast<decltype(&D3D11CreateDevice)>(
            GetProcAddress(d3d, "D3D11CreateDevice"));
        const D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_11_0;
        if (!createDevice ||
            FAILED(createDevice(nullptr, type, nullptr, 0, &level, 1, D3D11_SDK_VERSION,
                                &device, nullptr, &context))) return false;
        if (FAILED(device->CreateComputeShader(shader_bytes, sizeof(shader_bytes),
                                              nullptr, &shader))) return false;
        D3D11_BUFFER_DESC buffer = {};
        buffer.ByteWidth = sizeof(Params);
        buffer.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        if (FAILED(device->CreateBuffer(&buffer, nullptr, &params))) return false;

        D3D11_SAMPLER_DESC filter = {};
        filter.Filter = D3D11_FILTER_MIN_MAG_LINEAR_MIP_POINT;
        filter.AddressU = filter.AddressV = filter.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        filter.MaxAnisotropy = 1;
        filter.ComparisonFunc = D3D11_COMPARISON_NEVER;
        return SUCCEEDED(device->CreateSamplerState(&filter, &sampler));
    }

    bool ensurePipeline(D3D_DRIVER_TYPE type) {
        if (driver != type) clear();
        driver = type;
        if (unavailable) return false;
        if (device || createPipeline(type)) return true;
        clear();
        driver = type;
        unavailable = true;
        return false;
    }

    bool ensureLut(const unsigned short* data) {
        if (lut_view) return true;
        if (!data) return false;

        D3D11_TEXTURE3D_DESC tex = {};
        tex.Width = tex.Height = tex.Depth = lut_size;
        tex.MipLevels = 1;
        tex.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
        tex.Usage = D3D11_USAGE_IMMUTABLE;
        tex.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        const D3D11_SUBRESOURCE_DATA init = {data, lut_row_pitch, lut_row_pitch * lut_size};
        if (FAILED(device->CreateTexture3D(&tex, &init, &lut))) return false;
        if (SUCCEEDED(device->CreateShaderResourceView(lut, nullptr, &lut_view))) return true;
        release(lut);
        return false;
    }

    bool ensureFrame(UINT width, UINT height, UINT count) {
        if (width == w && height == h && count <= slices) return true;
        clearFrame();

        D3D11_TEXTURE2D_DESC tex = {};
        tex.Width = width;
        tex.Height = height;
        tex.MipLevels = tex.SampleDesc.Count = 1;
        tex.ArraySize = count;
        tex.Format = DXGI_FORMAT_R16_FLOAT;
        tex.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        if (FAILED(device->CreateTexture2D(&tex, nullptr, &planes)) ||
            FAILED(device->CreateShaderResourceView(planes, nullptr, &input))) return false;

        tex.ArraySize = 1;
        tex.Format = DXGI_FORMAT_R32_UINT;
        tex.BindFlags = D3D11_BIND_UNORDERED_ACCESS;
        if (FAILED(device->CreateTexture2D(&tex, nullptr, &result)) ||
            FAILED(device->CreateUnorderedAccessView(result, nullptr, &output))) return false;

        tex.Usage = D3D11_USAGE_STAGING;
        tex.BindFlags = 0;
        tex.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        if (FAILED(device->CreateTexture2D(&tex, nullptr, &staging))) return false;
        w = width;
        h = height;
        slices = count;
        return true;
    }

    bool removed() {
        if (!device || SUCCEEDED(device->GetDeviceRemovedReason())) return false;
        const int old_driver = driver;
        clear();
        driver = old_driver;
        unavailable = true;
        return true;
    }

    bool render(const unsigned short* r, const unsigned short* g, const unsigned short* b,
                const unsigned short* a, unsigned char* dst, const Params& p,
                const unsigned short* lut_data) {
        const UINT count = p.has_alpha ? 4 : 3;
        if (!ensureLut(lut_data) || !ensureFrame(p.w, p.h, count)) {
            removed();
            return false;
        }

        const unsigned short* sources[] = {r, g, b, a};
        for (UINT i = 0; i < count; ++i) {
            context->UpdateSubresource(planes, i, nullptr, sources[i], w * sizeof(*r), 0);
        }
        context->UpdateSubresource(params, 0, nullptr, &p, 0, 0);
        ID3D11ShaderResourceView* views[] = {input, lut_view};
        context->CSSetShader(shader, nullptr, 0);
        context->CSSetConstantBuffers(0, 1, &params);
        context->CSSetSamplers(0, 1, &sampler);
        context->CSSetShaderResources(0, 2, views);
        context->CSSetUnorderedAccessViews(0, 1, &output, nullptr);
        context->Dispatch((w + 15) / 16, (h + 7) / 8, 1);

        ID3D11UnorderedAccessView* unbound = nullptr;
        context->CSSetUnorderedAccessViews(0, 1, &unbound, nullptr);
        views[0] = views[1] = nullptr;
        context->CSSetShaderResources(0, 2, views);
        context->CopyResource(staging, result);

        D3D11_MAPPED_SUBRESOURCE mapped = {};
        if (FAILED(context->Map(staging, 0, D3D11_MAP_READ, 0, &mapped))) {
            removed();
            return false;
        }
        auto* src = static_cast<const unsigned char*>(mapped.pData);
        const size_t row_bytes = w * 4;
        for (UINT y = 0; y < h; ++y) {
            auto* out = dst + y * row_bytes;
            const auto* in = src + y * mapped.RowPitch;
            size_t count_bytes = row_bytes;
            // Windows x64 copy without a C runtime on the link line.
            __asm__("rep movsb" : "+D"(out), "+S"(in), "+c"(count_bytes) : : "memory");
        }
        context->Unmap(staging, 0);
        return true;
    }
};

Backend backend = {};
SRWLOCK lock = SRWLOCK_INIT;

bool validDimension(int n) {
    return n > 0 && n <= D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION;
}

} // namespace

// Raw binary16 planes and packed BGRA8 have the same top-down row order.
// Each device uploads the immutable R-fastest LUT on its first successful call.
extern "C" __declspec(dllexport) int pulse_lut(
    const unsigned short* r, const unsigned short* g, const unsigned short* b,
    const unsigned short* a, unsigned char* out, int w, int h, float ganho,
    const unsigned short* lut, int warp) {
    if (!r || !g || !b || !out || !validDimension(w) || !validDimension(h) ||
        !(ganho >= 0.0f && ganho <= 3.402823466e38f) || (warp != 0 && warp != 1)) return 0;

    const Params p = {static_cast<UINT>(w), static_cast<UINT>(h), ganho, a ? 1u : 0u};
    const auto driver = warp ? D3D_DRIVER_TYPE_WARP : D3D_DRIVER_TYPE_HARDWARE;
    AcquireSRWLockExclusive(&lock);
    const bool ok = backend.ensurePipeline(driver) && backend.render(r, g, b, a, out, p, lut);
    ReleaseSRWLockExclusive(&lock);
    return ok ? 1 : 0;
}

extern "C" __declspec(dllexport) void pulse_lut_close() {
    AcquireSRWLockExclusive(&lock);
    backend.clear();
    ReleaseSRWLockExclusive(&lock);
}

