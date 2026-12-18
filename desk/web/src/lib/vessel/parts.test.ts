import { describe, expect, it } from 'vitest';
import { BoxGeometry, BufferAttribute, ConeGeometry, Group, Mesh, MeshBasicMaterial } from 'three';
import { URDFJoint, URDFLink, URDFVisual } from 'urdf-loader/src/URDFClasses.js';
import { vesselParts } from './parts';

const mat = new MeshBasicMaterial();
/** A mesh with the sim's lifting-line sidecar (description.ts: one panel index per vertex). */
const panelled = (m: Mesh): Mesh => {
    m.geometry.setAttribute('panel', new BufferAttribute(new Uint16Array(m.geometry.getAttribute('position').count), 1));
    return m;
};
/** A URDF link with one visual holding `content`. */
const link = (name: string, ...content: Group['children']): URDFLink => {
    const l = new URDFLink(), v = new URDFVisual();
    l.name = name;
    v.add(...content);
    l.add(v);
    return l;
};

// The vessel's parts as its URDF states them (fcs-sandbox2 description): not guessed from sizes —
// a glb hull comes as one mesh per material, some thin and long (rails, trims), which the size rules
// took for struts.
describe('vesselParts', () => {
    it('lifting surfaces carry the sim\'s panel sidecar; every other visual mesh is hull, whatever its shape; overlays are not the vessel', () => {
        const board = new Mesh(new BoxGeometry(1.6, 0.12, 0.6), mat);
        const rail = new Mesh(new BoxGeometry(0.02, 0.4, 0.01), mat);        // thin and long
        const pad = new Mesh(new BoxGeometry(0.8, 0.01, 0.4), mat);
        const glb = new Group();
        glb.add(board, rail, pad);
        const mast = panelled(new Mesh(new BoxGeometry(0.14, 0.7, 0.02), mat));
        const foil = panelled(new Mesh(new BoxGeometry(0.13, 0.02, 0.78), mat));
        const mastLink = link('mast', mast), foilLink = link('main', foil);
        const cone = new Mesh(new ConeGeometry(0.1, 0.3), mat);              // a range-sensor overlay
        const arrow = new Mesh(new BoxGeometry(0.01, 0.2, 0.01), mat);      // a force arrow
        mastLink.add(cone);
        foilLink.add(arrow);
        const root = new Group();
        root.add(link('base_link_fsd', glb), mastLink, foilLink);
        const parts = vesselParts(root);
        expect(parts.hull).toEqual([board, rail, pad]);
        expect(parts.surfaces).toEqual([mast, foil]);
    });

    it('without any sidecar (a URDF not from the sim): every visual mesh is hull, no lifting surface', () => {
        const hull = new Mesh(new BoxGeometry(3, 0.5, 1.2), mat), strut = new Mesh(new BoxGeometry(0.1, 1, 0.02), mat);
        const root = new Group();
        root.add(link('base_link', hull), link('strut', strut));
        expect(vesselParts(root)).toEqual({ hull: [hull, strut], surfaces: [], bodies: [] });
    });

    it('a body hung under the hull\'s link (a propulsion pod, no sidecar) is not hull: the hull is the body link\'s visuals', () => {
        const board = new Mesh(new BoxGeometry(1.6, 0.12, 0.6), mat);
        const podMesh = new Mesh(new ConeGeometry(0.05, 0.4), mat);
        const mast = panelled(new Mesh(new BoxGeometry(0.14, 0.7, 0.02), mat));
        const body = link('base_link_fsd', board);
        // As the URDF loader nests them: link → joint → child link.
        for (const child of [link('pod', podMesh), link('mast', mast)]) {
            const j = new URDFJoint();
            j.add(child);
            body.add(j);
        }
        const root = new Group();
        root.add(body);
        expect(vesselParts(root)).toEqual({ hull: [board], surfaces: [mast], bodies: [podMesh] });
    });
});
