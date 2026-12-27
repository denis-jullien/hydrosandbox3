// PanelPaint — one vessel's panel colours as a 1 × N RGBA8 texture (nearest filtering, linear
// values like the old vertex colours) shared by a TSL material per painted mesh. The renderer is
// WebGPURenderer, so node materials, not ShaderMaterial. Each material picks, per its mode
// uniform, the base colour (0), the texture at its vertex `strip` attribute (1: all three vertices
// of a triangle carry the strip of the triangle, scene.ts, so edges are crisp; a triangle with no
// strip, -1, keeps the base colour), or its own colour uniform (2). In mode 1 the alpha of the texel
// is its share over the base colour (the load overlay: 255; the air of ventilation.ts: 0 to 255).

import { Color, DataTexture, NearestFilter, RGBAFormat, UnsignedByteType, type Mesh } from 'three';
import { MeshPhysicalNodeMaterial, type Node } from 'three/webgpu';
import { attribute, mix, select, texture, uniform, vec2 } from 'three/tsl';
import type { PaintMode } from './overlay';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';

export interface PaintHandle {
    set(mode: PaintMode, rgb: [number, number, number]): void;
}

function makeTexture(rgba: Uint8Array, n: number): DataTexture {
    const t = new DataTexture(rgba, n, 1, RGBAFormat, UnsignedByteType);
    t.magFilter = NearestFilter;
    t.minFilter = NearestFilter;
    t.needsUpdate = true;
    return t;
}

export class PanelPaint {
    #texture = makeTexture(new Uint8Array([0, 0, 0, 255]), 1);
    #count = uniform(1);
    #nodes: ReturnType<typeof texture>[] = [];
    #materials: MeshPhysicalNodeMaterial[] = [];

    /** Replace `mesh`'s material (its geometry has the `strip` attribute) with a painted one over `base`. */
    paint(mesh: Mesh, base: string): PaintHandle {
        const mode = uniform(0);
        const own = uniform(new Color());
        const strip = attribute('strip', 'float');
        const sampled = texture(this.#texture, vec2(strip.add(0.5).div(this.#count), 0.5));
        this.#nodes.push(sampled);
        const material = new MeshPhysicalNodeMaterial({ roughness: 0.3, metalness: 0.0 });
        material.receivedShadowNode = cloudReceivedShadow;
        const baseColour = uniform(new Color(base));
        material.colorNode = select(mode.equal(1).and(strip.greaterThanEqual(0)), mix(baseColour, sampled.rgb, sampled.a),
            select(mode.equal(2), own, baseColour)) as Node<'vec3'>;
        (mesh.material as { dispose(): void }).dispose();
        mesh.material = material;
        this.#materials.push(material);
        return {
            set(m, rgb) {
                mode.value = m;
                own.value.setRGB(rgb[0], rgb[1], rgb[2]);
            },
        };
    }

    setColours(rgba: Uint8Array): void {
        const n = rgba.length / 4;
        if (n !== this.#texture.image.width) {
            const old = this.#texture;
            this.#texture = makeTexture(rgba.slice(), n);
            for (const node of this.#nodes) node.value = this.#texture;
            old.dispose();
        } else {
            (this.#texture.image.data as Uint8Array).set(rgba);
            this.#texture.needsUpdate = true;
        }
        this.#count.value = n;
    }

    dispose(): void {
        this.#texture.dispose();
        this.#materials.forEach((m) => m.dispose());
    }
}
