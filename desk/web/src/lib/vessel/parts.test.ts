import { describe, expect, it } from 'vitest';
import { BoxGeometry, ConeGeometry, Group, Mesh, MeshBasicMaterial } from 'three';
import { vesselParts } from './parts';

const mat = new MeshBasicMaterial();
/** A vessel mesh as scene.ts marks it. */
const part = (m: Mesh, vesselPart: 'surface' | 'body' | 'hull'): Mesh => {
    m.userData.vesselPart = vesselPart;
    return m;
};
const link = (name: string, ...content: Group['children']): Group => {
    const l = new Group();
    l.name = name;
    l.add(...content);
    return l;
};

// The vessel's parts as the scene states them: not guessed from sizes — a glb hull comes as one
// mesh per material, some thin and long (rails, trims), which the size rules took for struts.
describe('vesselParts', () => {
    it('the foils and struts are lifting surfaces; every display mesh is hull, whatever its shape; overlays are not the vessel', () => {
        const board = part(new Mesh(new BoxGeometry(1.6, 0.12, 0.6), mat), 'hull');
        const rail = part(new Mesh(new BoxGeometry(0.02, 0.4, 0.01), mat), 'hull');     // thin and long
        const pad = part(new Mesh(new BoxGeometry(0.8, 0.01, 0.4), mat), 'hull');
        const glb = new Group();
        glb.add(board, rail, pad);
        const mast = part(new Mesh(new BoxGeometry(0.14, 0.7, 0.02), mat), 'surface');
        const foil = part(new Mesh(new BoxGeometry(0.13, 0.02, 0.78), mat), 'surface');
        const mastLink = link('mast', mast), foilLink = link('main', foil);
        mastLink.add(new Mesh(new ConeGeometry(0.1, 0.3), mat));            // a range-sensor overlay
        foilLink.add(new Mesh(new BoxGeometry(0.01, 0.2, 0.01), mat));      // a force arrow
        const root = new Group();
        root.add(link('body', glb), mastLink, foilLink);
        expect(vesselParts(root)).toEqual({ hull: [board, rail, pad], surfaces: [mast, foil], bodies: [] });
    });

    it('a pod is another body, not hull, wherever it hangs', () => {
        const pod = part(new Mesh(new BoxGeometry(0.4, 0.1, 0.1), mat), 'body');
        const strut = part(new Mesh(new BoxGeometry(0.02, 0.8, 0.1), mat), 'surface');
        const root = new Group();
        root.add(link('body', strut), link('rake', pod));
        expect(vesselParts(root)).toEqual({ hull: [], surfaces: [strut], bodies: [pod] });
    });
});
