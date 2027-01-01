
Texture2D<uint4> inputA : register(t0);
Texture2D<uint4> inputB : register(t1);
RWTexture2D<uint> outputImage : register(u0);

cbuffer Params : register(b0) {
    int2 sourceSize;
    int2 targetSize;
    uint channel;
    uint diagnostic;
    uint mode;
    uint curtain;
    float exposure;
    uint ready;
    uint2 reserved;
};

static const float3 lumaWeights = float3(0.0722, 0.7152, 0.2126);
static const uint3 bands[13] = {
    uint3(115,0,64), uint3(179,26,38), uint3(230,64,0), uint3(255,128,0),
    uint3(230,191,0), uint3(153,204,26), uint3(51,204,51), uint3(26,217,166),
    uint3(26,230,242), uint3(13,166,255), uint3(13,102,255), uint3(13,13,230),
    uint3(217,217,255)
};

uint4 inputPixel(int2 p) {
    uint4 pixel = 0;
    if (mode == 2 || (mode == 1 && p.x >= int(curtain))) {
        pixel = inputB.Load(int3(p, 0));
    } else {
        pixel = inputA.Load(int3(p, 0));
        if (mode == 3) {
            int3 b = int3(inputB.Load(int3(p, 0)).xyz);
            pixel.xyz = min(255, abs(int3(pixel.xyz) - b) * 8);
        }
    }
    return pixel;
}

float decodeSrgb(float x) {
    return x <= 0.04045 ? x / 12.92 : pow((x + 0.055) / 1.055, 2.4);
}

float encodeSrgb(float x) {
    x = saturate(x);
    return x <= 0.0031308 ? x * 12.92 : 1.055 * pow(x, 1.0 / 2.4) - 0.055;
}

float3 selectChannel(float3 bgr, float alpha) {
    if (channel == 1) return bgr.z;
    if (channel == 2) return bgr.y;
    if (channel == 3) return bgr.x;
    if (channel == 4) return alpha;
    if (channel == 5) return dot(bgr, lumaWeights);
    return bgr;
}

uint4 displayPixel(int2 p) {
    uint4 source = inputPixel(p);
    if ((diagnostic == 0 || diagnostic == 4) && exposure == 0 && (channel <= 3 || ready != 0)) {
        if (channel == 1) source.xyz = source.z;
        if (channel == 2) source.xyz = source.y;
        if (channel == 3) source.xyz = source.x;
        if (channel == 4) source.xyz = source.w;
        if (channel == 5) {
            source.xyz = (source.x * 722 + source.y * 7152 + source.z * 2126 + 5000) / 10000;
        }
        return source;
    }

    float4 raw = float4(source) / 255.0;
    float3 srgb = raw.xyz;
    if (ready != 0 && (diagnostic == 0 || diagnostic == 1 || diagnostic == 3 || diagnostic == 4)) {
        srgb = selectChannel(raw.xyz, raw.w);
    } else {
        float3 decoded = float3(decodeSrgb(raw.x), decodeSrgb(raw.y), decodeSrgb(raw.z));
        float rawLuma = dot(decoded, lumaWeights);
        if (diagnostic == 7) {
            uint band = rawLuma == 0 ? 0 : uint(clamp(floor(log2(rawLuma / 0.18) + 0.5), -6.0, 6.0) + 6.0);
            return uint4(bands[band], source.w);
        }
        if (diagnostic == 6 && rawLuma == 0) return uint4(255, 0, 0, source.w);

        float gain = exp2(exposure - (diagnostic == 2 ? 4.0 : 0.0));
        float3 value = selectChannel(decoded, raw.w) * gain;
        if (diagnostic == 8 || diagnostic == 9) {
            float checker = (((uint(p.x) / 12u + uint(p.y) / 12u) & 1) != 0) ? 0.2 : 0.03;
            float3 background = diagnostic == 8 ? checker.xxx : float3(0.01, 0.01, 0.5);
            value = decoded * gain * raw.w + background * (1.0 - raw.w);
        }
        srgb = float3(encodeSrgb(value.x), encodeSrgb(value.y), encodeSrgb(value.z));
    }

    if (diagnostic == 1) {
        srgb = pow(abs(srgb), 1.0 / 3.0);
    } else if (diagnostic == 3) {
        float luma = dot(srgb, lumaWeights);
        srgb = luma + (srgb - luma) * 4.0;
    } else if (diagnostic == 6) {
        srgb = dot(srgb, lumaWeights);
    }
    return uint4(uint3(saturate(srgb) * 255.0 + 0.5), source.w);
}

uint4 processedPixel(int2 p) {
    uint4 value = displayPixel(p);
    if (diagnostic != 4) return value;
    int3 sum = 0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            int2 neighbor = clamp(p + int2(x, y), int2(0, 0), sourceSize - 1);
            sum += int3(displayPixel(neighbor).xyz);
        }
    }
    value.xyz = min(255u, (uint3(abs(int3(value.xyz) * 9 - sum)) * 8u + 4u) / 9u);
    return value;
}

int sampleAxis(uint p, uint src, uint dst, out float weight) {
    uint center = (2 * p + 1) * src;
    if (src <= dst) {
        weight = 0.0;
        return center / (2u * dst);
    }
    uint shifted = center - dst;
    int base = shifted / (2u * dst);
    uint rest = shifted % (2u * dst);
    // Match the 8-bit fixed point fractions in reduzir.blood.
    weight = all(sourceSize * 4 >= targetSize * 5) ?
        float((rest * 128u + dst / 2u) / dst) / 256.0 : float(rest) / float(2u * dst);
    return base;
}

[numthreads(16, 8, 1)]
void main(uint3 thread : SV_DispatchThreadID) {
    int2 p = int2(thread.xy);
    if (any(p >= targetSize)) return;

    uint4 value;
    if (all(sourceSize == targetSize)) {
        value = processedPixel(p);
    } else {
        float wx, wy;
        int x = sampleAxis(p.x, sourceSize.x, targetSize.x, wx);
        int y = sampleAxis(p.y, sourceSize.y, targetSize.y, wy);
        float4 top = float4(processedPixel(int2(x, y)));
        if (wx > 0.0) top = lerp(top, float4(processedPixel(int2(x + 1, y))), wx);
        if (wy > 0.0) {
            float4 bottom = float4(processedPixel(int2(x, y + 1)));
            if (wx > 0.0) bottom = lerp(bottom, float4(processedPixel(int2(x + 1, y + 1))), wx);
            top = lerp(top, bottom, wy);
        }
        value = uint4(top + 0.5);
    }
    outputImage[p] = value.x | (value.y << 8) | (value.z << 16) | (value.w << 24);
}
