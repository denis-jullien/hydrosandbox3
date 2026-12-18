import { describe, expect, it } from 'vitest';
import { Box3, BoxGeometry, Group, Mesh, Vector3 } from 'three';
import { ARROW_PALETTE, arrowAnchor, coneShape, createForceArrow, disposeForceArrow, lineOfAction, placeCone, radarBeams, setForceArrow, visualCentre, wingColours } from './linkOverlays';

describe('lineOfAction', () => {
    it('is the point of the wrench line closest to the link origin', () => {
        const F = new Vector3(0, 0, -100);
        const p = new Vector3(1, 2, 0);
        const M = new Vector3().crossVectors(p, F);
        expect(lineOfAction(F, M)!.distanceTo(p)).toBeLessThan(1e-12);
    });
    it('is undefined for a vanishing force', () => {
        expect(lineOfAction(new Vector3(0, 0, 1e-9), new Vector3(1, 0, 0))).toBeNull();
    });
});

describe('range cones', () => {
    // The MiniPOC: two A121 radars on the body frame; their beam (26.5 deg half angle, the E-plane of
    // the datasheet: vessels/minipoc/plant.py) is in PlantRun, the place and the boresight in /fcs/scene.
    const half = (26.5 * Math.PI) / 180;
    const radars = [
        { name: 'radar_port', frame: 'body', point: [1.2, -0.4, -0.1], boresight: [0, 0, 1] },
        { name: 'radar_stbd', frame: 'body', point: [1.2, 0.4, -0.1], boresight: [0.6, 0, 0.8] },
        { name: 'radar_aft', frame: 'body', point: [0, 0, 0], boresight: [0, 0, 1] },
    ];
    const run = { radar_names: ['radar_stbd', 'radar_port'], radar_half_angle_rad: [half, half / 2] };

    it('range cones take the beam of PlantRun', () => {
        const samples = new Map([
            ['radar_port', { distance: 0.8, status: 0, reason: '' }],
            ['radar_stbd', { distance: Number.NaN, status: 4, reason: 'no_echo' }],
        ]);
        const beams = radarBeams(radars, run, samples);
        // one beam per radar of the scene that the run has, by name (not by frame: both are on body)
        expect(beams.map((b) => b.name)).toEqual(['radar_port', 'radar_stbd']);
        const [port, stbd] = beams;
        expect(port.halfAngle).toBe(half / 2);
        expect(stbd.halfAngle).toBe(half);
        expect(port.frame).toBe('body');

        // the cone: apex at the point of the scene, along the boresight, out to the distance
        const shape = coneShape(port.distance, port.halfAngle)!;
        expect(shape.length).toBe(0.8);
        expect(shape.radius).toBeCloseTo(0.8 * Math.tan(half / 2), 12);
        const cone = new Group();
        placeCone(cone, stbd, { length: 2, radius: 1 });
        cone.updateMatrixWorld();
        expect(cone.position.toArray()).toEqual([1.2, 0.4, -0.1]);
        const tip = new Vector3(1, 0, 0).applyMatrix4(cone.matrixWorld);
        expect(tip.x).toBeCloseTo(1.2 + 2 * 0.6, 12);
        expect(tip.z).toBeCloseTo(-0.1 + 2 * 0.8, 12);

        // no distance (status INVALID: NaN): no cone; HS sends no largest range to draw it to
        expect(coneShape(stbd.distance, stbd.halfAngle)).toBeNull();
        // with no run (no beam angle) there is no cone
        expect(radarBeams(radars, null, samples)).toEqual([]);
    });
});

// The arrows were three's ArrowHelper (a 1-px line in WebGPU, a head 20 % × 4 % of the length) placed at
// the line of action's point nearest the link origin — for the main foil's lift, at the hull's height,
// 0.8 m above the foil. Now: a body (2.5 cm shaft, 12 cm tip) on the line of action, at the surface.
describe('arrowAnchor', () => {
    const F = new Vector3(0, 0, 400);                     // lift, along the link's z
    const foil = new Vector3(0.1, 0, -0.8);               // the foil, below the link origin
    const M = new Vector3().crossVectors(foil, F);
    it('is on the line of action at the surface, not at the link origin\'s height', () => {
        expect(lineOfAction(F, M)!.z).toBeCloseTo(0, 12);
        expect(arrowAnchor(F, M, foil)!.distanceTo(foil)).toBeLessThan(1e-12);
    });
    it('projects a surface centre off the line onto it', () => {
        expect(arrowAnchor(F, M, new Vector3(0.3, 0.2, -0.8))!.distanceTo(foil)).toBeLessThan(1e-12);
    });
    it('is undefined for a vanishing force', () => {
        expect(arrowAnchor(new Vector3(0, 0, 1e-9), M, foil)).toBeNull();
    });
});

describe('the force arrow', () => {
    const shaftRadius = (a: Group) => {
        const shaft = a.getObjectByName('shaft') as Mesh;
        a.updateMatrixWorld(true);
        const box = new Box3().setFromObject(shaft);
        return Math.max(box.max.x - box.min.x, box.max.z - box.min.z) / 2;   // a 10-sided prism: x spans r·cos 18°
    };
    it('keeps its width whatever its length (a 2.5 cm shaft, a fixed tip)', () => {
        const a = createForceArrow();
        for (const n of [50, 400, 2000]) {
            expect(setForceArrow(a, new Vector3(0, n, 0), new Vector3(), new Vector3())).toBe(true);
            expect(shaftRadius(a)).toBeCloseTo(0.025, 3);
        }
        disposeForceArrow(a);
    });
    it('points along the force from the anchor, |F| / 500 N per metre to the tip\'s base', () => {
        const a = createForceArrow();
        const F = new Vector3(300, 0, 400);               // 500 N
        setForceArrow(a, F, new Vector3(), new Vector3(0, 0, 0));
        a.updateMatrixWorld(true);
        const tip = (a.getObjectByName('tip') as Mesh).getWorldPosition(new Vector3());
        expect(tip.distanceTo(a.position)).toBeCloseTo(1, 6);
        expect(tip.clone().sub(a.position).normalize().distanceTo(F.clone().normalize())).toBeLessThan(1e-6);
        disposeForceArrow(a);
    });
    it('shows nothing below 5 N (no stray tips on unloaded surfaces)', () => {
        const a = createForceArrow();
        expect(setForceArrow(a, new Vector3(0, 4, 0), new Vector3(), new Vector3())).toBe(false);
        disposeForceArrow(a);
    });
});

describe('visualCentre', () => {
    it('is the centre of the link\'s own vessel meshes in its frame (not the overlays)', () => {
        const link = new Group();
        link.position.set(5, 1, 0);
        const foil = new Mesh(new BoxGeometry(0.6, 0.02, 0.1));
        foil.position.set(0.1, -0.8, 0);
        foil.userData.vesselPart = 'surface';
        link.add(foil, new Mesh(new BoxGeometry(9, 9, 9)));   // the last: an overlay
        link.updateMatrixWorld(true);
        expect(visualCentre(link)!.distanceTo(new Vector3(0.1, -0.8, 0))).toBeLessThan(1e-9);
        expect(visualCentre(new Group())).toBeNull();
    });
});

describe('wingColours', () => {
    const links = ['base_link', 'hull', 'mast', 'main', 'pod', 'elevator_P', 'elevator_C', 'elevator_S'];
    it('one colour per surface, ranked by the frame order of the scene (not by which message came first)', () => {
        const a = wingColours(['elevator_S', 'main', 'mast', 'elevator_P', 'elevator_C'], links);
        const b = wingColours(['main', 'elevator_C', 'mast', 'elevator_S', 'elevator_P'], links);
        expect([...a]).toEqual([...b]);
        expect(new Set(a.values()).size).toBe(5);
        expect(a.get('mast')).toBe(ARROW_PALETTE[0]);           // the first wing in link order
        expect(a.get('main')).toBe(ARROW_PALETTE[1]);
    });
    it('cycles the palette beyond its length', () => {
        const many = Array.from({ length: 10 }, (_, i) => `w${i}`);
        const c = wingColours(many, many);
        expect(c.get('w8')).toBe(ARROW_PALETTE[0]);
    });
});
