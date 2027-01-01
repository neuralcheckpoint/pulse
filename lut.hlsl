Texture2DArray<float> planes : register(t0);
Texture3D<float4> ocio : register(t1);
SamplerState lutSampler : register(s0);
RWTexture2D<uint> result : register(u0);

cbuffer Params : register(b0) {
    uint2 size;
    float gain;
    uint hasAlpha;
};

[numthreads(16, 8, 1)]
void main(uint3 thread : SV_DispatchThreadID) {
    if (any(thread.xy >= size)) return;

    int2 p = int2(thread.xy);
    float3 rgb = float3(planes.Load(int4(p, 0, 0)),
                        planes.Load(int4(p, 1, 0)),
                        planes.Load(int4(p, 2, 0)));
    const float logMin = -12.5;
    const float logMax = 7.5;
    const float lutSize = 129.0;
    float3 logPosition = (log2(max(rgb * gain, exp2(logMin))) - logMin) / (logMax - logMin);
    float3 uvw = (saturate(logPosition) * (lutSize - 1.0) + 0.5) / lutSize;
    float3 display = ocio.SampleLevel(lutSampler, uvw, 0).rgb;
    float alpha = hasAlpha != 0 ? planes.Load(int4(p, 3, 0)) : 1.0;
    uint4 bgra = uint4(saturate(float4(display.bgr, alpha)) * 255.0 + 0.5);
    result[p] = bgra.x | (bgra.y << 8) | (bgra.z << 16) | (bgra.w << 24);
}
