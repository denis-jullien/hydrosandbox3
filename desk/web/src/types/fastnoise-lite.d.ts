// Ambient module declaration for `fastnoise-lite` (the npm package
// doesn't ship .d.ts files). Only declares the subset of the API
// that we actually call from src/lib/sim/noiseTexture.ts.

declare module 'fastnoise-lite' {
    type Enum<T extends string> = { [K in T]: K };

    type NoiseTypeKey =
        | 'OpenSimplex2' | 'OpenSimplex2S' | 'Cellular'
        | 'Perlin' | 'ValueCubic' | 'Value';
    type FractalTypeKey =
        | 'None' | 'FBm' | 'Ridged' | 'PingPong'
        | 'DomainWarpProgressive' | 'DomainWarpIndependent';
    type CellularDistanceFunctionKey =
        | 'Euclidean' | 'EuclideanSq' | 'Manhattan' | 'Hybrid';
    type CellularReturnTypeKey =
        | 'CellValue' | 'Distance' | 'Distance2'
        | 'Distance2Add' | 'Distance2Sub' | 'Distance2Mul' | 'Distance2Div';

    export default class FastNoiseLite {
        constructor(seed?: number);

        static readonly NoiseType: Enum<NoiseTypeKey>;
        static readonly FractalType: Enum<FractalTypeKey>;
        static readonly CellularDistanceFunction: Enum<CellularDistanceFunctionKey>;
        static readonly CellularReturnType: Enum<CellularReturnTypeKey>;

        SetSeed(seed: number): void;
        SetFrequency(frequency: number): void;
        SetNoiseType(noiseType: NoiseTypeKey): void;
        SetFractalType(fractalType: FractalTypeKey): void;
        SetFractalOctaves(octaves: number): void;
        SetFractalLacunarity(lacunarity: number): void;
        SetFractalGain(gain: number): void;
        SetFractalWeightedStrength(weightedStrength: number): void;
        SetCellularDistanceFunction(fn: CellularDistanceFunctionKey): void;
        SetCellularReturnType(ret: CellularReturnTypeKey): void;
        SetCellularJitter(jitter: number): void;

        GetNoise(x: number, y: number, z?: number): number;
    }
}
