import { describe, expect, it } from 'vitest';
import { BoxGeometry, BufferAttribute, BufferGeometry, Group, Mesh, MeshBasicMaterial, Quaternion, Vector3 } from 'three';
import { URDFLink, URDFVisual } from 'urdf-loader/src/URDFClasses.js';
import { Emitters, FrameVelocity, partAxes, waterline } from './emitters';

/** A mesh in a URDF link's visual (it keeps its placement). */
const inLink = (m: Mesh): URDFLink => {
    const l = new URDFLink(), v = new URDFVisual();
    v.add(m);
    l.add(v);
    return l;
};
/** A lifting surface: in a link's visual, with the sim's panel sidecar (description.ts). */
const surface = (m: Mesh): URDFLink => {
    m.geometry.setAttribute('panel', new BufferAttribute(new Uint16Array(m.geometry.getAttribute('position')?.count ?? 0), 1));
    return inLink(m);
};

describe('partAxes', () => {
    it('span = longest box axis, then chord, then thickness', () => {
        const a = partAxes(new BoxGeometry(0.3, 2, 0.05));   // chord x, span y, thickness z
        expect(a.span.toArray().map(Math.abs)).toEqual([0, 1, 0]);
        expect(a.chord.toArray().map(Math.abs)).toEqual([1, 0, 0]);
        expect([a.spanLength, a.chordLength, a.thickness].map((v) => +v.toFixed(6))).toEqual([2, 0.3, 0.05]);
    });
});

describe('partAxes (principal components)', () => {
    it('finds a slanted strut’s real span, chord and thickness (a box fitted to it would not)', () => {
        const g = new BoxGeometry(0.085, 0.34, 0.015);          // chord x, span y, thickness z
        g.rotateX(0.35);                                         // raked 20° about the chord axis
        const a = partAxes(g);
        expect(a.spanLength).toBeCloseTo(0.34, 2);
        expect(a.chordLength).toBeCloseTo(0.085, 2);
        expect(a.thickness).toBeCloseTo(0.015, 3);
        expect(Math.abs(a.span.y)).toBeCloseTo(Math.cos(0.35), 3);
    });
});

describe('waterline', () => {
    it('finds where the span crosses the surface', () => {
        const p = waterline(new Vector3(0, -1, 0), new Vector3(0, 1, 0), () => 0.25);
        expect(p!.y).toBeCloseTo(0.25, 4);
    });
    it('is null when the part is fully in or out', () => {
        expect(waterline(new Vector3(0, 1, 0), new Vector3(0, 2, 0), () => 0)).toBeNull();
        expect(waterline(new Vector3(0, -2, 0), new Vector3(0, -1, 0), () => 0)).toBeNull();
    });
});

describe('FrameVelocity', () => {
    it('derives linear and angular velocity from successive poses', () => {
        const v = new FrameVelocity();
        v.update(new Vector3(0, 0, 0), new Quaternion(), 0.1);
        v.update(new Vector3(1, 0, 0), new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), 0.1), 0.1);
        expect(v.linear.x).toBeCloseTo(10, 6);
        expect(v.angular.y).toBeCloseTo(1, 3);
    });
    it('stays at rest on a zero dt', () => {
        const v = new FrameVelocity();
        v.update(new Vector3(), new Quaternion(), 0);
        expect(v.linear.length()).toBe(0);
    });
});

describe('Emitters', () => {
    it('emits for a lifting surface crossing the surface, not for the hull or dry parts', () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        const flag = new Mesh(new BoxGeometry(0.1, 0.4, 0.01), new MeshBasicMaterial()); flag.position.y = 3;
        boat.add(inLink(hull), surface(strut), surface(flag));
        boat.updateMatrixWorld(true);
        // The strut's chord is along x: the boat moves −x, the water flows +x along the chord.
        const e = new Emitters(boat).update(() => 0, { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() });
        expect(e).toHaveLength(1);
        expect(e[0].point.y).toBeCloseTo(0, 3);
        expect(e[0].flowSpeed).toBeCloseTo(8, 3);
        expect(e[0].thickness).toBeCloseTo(0.03, 6);
    });
});

// Which parts spray, as the URDF states it (vessel/parts): the lifting surfaces (the sim's panel
// sidecar), not guessed from sizes — a glb hull's pieces include thin, long ones (rails, trims) the
// size rules took for struts; the viewer's overlays under the links are not the vessel.
describe('Emitters (the lifting surfaces only)', () => {
    it('hull pieces (even thin and long), overlays and hidden surfaces crossing the water do not emit', () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const hullPiece = new Mesh(new BoxGeometry(1.2, 0.5, 0.6), new MeshBasicMaterial());   // crosses y = 0, chunky
        const rail = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); rail.position.x = -1;   // a glb piece, strut-shaped
        const marker = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); marker.position.x = 0.5; // an overlay, strut-shaped
        const hidden = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); hidden.visible = false;
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.set(1, 0.2, 0);
        const withOverlay = surface(strut);
        withOverlay.add(marker);
        boat.add(inLink(hull), inLink(hullPiece), inLink(rail), surface(hidden), withOverlay);
        boat.updateMatrixWorld(true);
        const e = new Emitters(boat).update(() => 0, { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() });
        expect(e).toHaveLength(1);
        expect(e[0].point.x).toBeCloseTo(1, 6);
    });

    it('a vessel without any sidecar (a URDF not from the sim) sprays nothing', () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        boat.add(inLink(hull), inLink(strut));
        boat.updateMatrixWorld(true);
        const em = new Emitters(boat);
        expect(em.size).toBe(0);
        expect(em.update(() => 0, { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() })).toEqual([]);
    });
});

describe('Emitters (review fixes)', () => {
    const boatWith = (...meshes: Mesh[]) => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        boat.add(inLink(hull), ...meshes.map(surface));
        boat.updateMatrixWorld(true);
        return boat;
    };
    const moving = { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() };

    it('uses this frame’s pose (refreshes the world matrices itself)', () => {
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        const boat = boatWith(strut);
        const em = new Emitters(boat);
        boat.position.x = 5;                                   // moved; matrices not updated yet
        expect(em.update(() => 0, moving)[0].point.x).toBeCloseTo(5, 6);
    });

    it('measures scaled meshes (urdf-loader puts <mesh scale> / box sizes on the object)', () => {
        const strut = new Mesh(new BoxGeometry(1, 1, 1), new MeshBasicMaterial());
        strut.scale.set(0.2, 1.6, 0.03);
        strut.position.y = 0.2;
        const e = new Emitters(boatWith(strut)).update(() => 0, moving);
        expect(e).toHaveLength(1);
        expect(e[0].thickness).toBeCloseTo(0.03, 6);
        expect(e[0].chord).toBeCloseTo(0.2, 6);
        expect(e[0].point.y).toBeCloseTo(0, 3);
    });

    it('reset() forgets the previous contact points (no stamp across a teleport)', () => {
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        const boat = boatWith(strut);
        const em = new Emitters(boat);
        em.update(() => 0, moving);
        boat.position.x = 300;
        em.reset();
        const e = em.update(() => 0, moving)[0];
        expect(e.prev.distanceTo(e.point)).toBe(0);
    });

    it('knows when its meshes left the vessel (a reloaded robot)', () => {
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        const boat = boatWith(strut);
        const em = new Emitters(boat);
        expect(em.attachedTo(boat)).toBe(true);
        strut.removeFromParent();
        expect(em.attachedTo(boat)).toBe(false);
    });

    it('skips degenerate meshes instead of throwing or emitting NaN', () => {
        const empty = new Mesh(new BufferGeometry(), new MeshBasicMaterial());
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        const e = new Emitters(boatWith(empty, strut)).update(() => 0, moving);
        expect(e).toHaveLength(1);
        expect(Number.isFinite(e[0].point.x + e[0].point.y + e[0].point.z)).toBe(true);
    });
});

describe('FrameVelocity (jumps)', () => {
    it('reports a teleport and does not turn it into a velocity spike', () => {
        const v = new FrameVelocity();
        v.update(new Vector3(0, 0, 0), new Quaternion(), 0.016);
        expect(v.update(new Vector3(0.1, 0, 0), new Quaternion(), 0.016)).toBe(false);
        expect(v.update(new Vector3(500, 0, 0), new Quaternion(), 0.016)).toBe(true);
        expect(v.linear.length()).toBeLessThan(10);
    });
});

describe('Emitters ids', () => {
    it('gives each part a stable id (its sheet history), whichever parts are in the water', () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const a = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); a.position.set(-1, 0.2, 0);
        const b = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); b.position.set(1, 0.2, 0);
        boat.add(inLink(hull), surface(a), surface(b));
        const em = new Emitters(boat);
        const moving = { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() };
        const both = em.update(() => 0, moving);
        const idOf = (x: number) => both.find((e) => Math.abs(e.point.x - x) < 1e-6)!.id;
        a.position.y = 5;                                            // a leaves the water
        const one = em.update(() => 0, moving);
        expect(one).toHaveLength(1);
        expect(one[0].id).toBe(idOf(1));
        expect(idOf(-1)).not.toBe(idOf(1));
    });
});

describe('FrameVelocity (implausible speeds)', () => {
    it('treats a move no vessel can make in one frame (> 40 m/s) as a jump, even under 2 m', () => {
        const v = new FrameVelocity();
        v.update(new Vector3(0, 0, 0), new Quaternion(), 0.016);
        expect(v.update(new Vector3(1.5, 0, 0), new Quaternion(), 0.016)).toBe(true);   // 94 m/s
        expect(v.linear.length()).toBe(0);
    });
});

describe('Emitters (the strut foot)', () => {
    it("reports the part's lower span end in world space", () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        boat.add(inLink(hull), surface(strut));
        boat.updateMatrixWorld(true);
        const [e] = new Emitters(boat).update(() => 0, { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() });
        expect(e.bottom.y).toBeCloseTo(-0.6, 3);                // span 1.6 m centred at y = 0.2
    });
});

// The rendered vessel is sampled at the pose tracker's local sim time, which advances by the frame and
// catches up with the packets (hard syncs included): over a frame the pose moves by the sim time that
// passed, not the render interval. Dividing by the render interval made strut speeds of 30 m/s on a
// catch-up frame, and the spray emitted that frame's particles at them (the spray "exploded").
describe('FrameVelocity on the sim clock', () => {
    const at = (t: number) => new Vector3(6 * t, 0, -2 * t);             // 6.32 m/s
    const turn = (t: number) => new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), 0.3 * t);   // 0.3 rad/s
    it('divides by the sim time between the poses: an irregular, catching-up clock gives the true speed', () => {
        const v = new FrameVelocity();
        let t = 10;
        v.updateAt(at(t), turn(t), t);
        for (const d of [0.016, 0.02, 0.001, 0.033, 0.007, 0.05]) {
            t += d;
            expect(v.updateAt(at(t), turn(t), t)).toBe(false);
            expect(v.linear.x).toBeCloseTo(6, 6);
            expect(v.linear.z).toBeCloseTo(-2, 6);
            expect(v.angular.y).toBeCloseTo(0.3, 4);
        }
    });
    it('a sim clock standing still or stepping back keeps the last velocity', () => {
        const v = new FrameVelocity();
        v.updateAt(at(1), turn(1), 1);
        v.updateAt(at(1.02), turn(1.02), 1.02);
        v.updateAt(at(1.02), turn(1.02), 1.02);
        expect(v.linear.x).toBeCloseTo(6, 6);
        v.updateAt(at(1.0), turn(1.0), 1.0);
        expect(v.linear.x).toBeCloseTo(6, 6);
        v.updateAt(at(1.016), turn(1.016), 1.016);
        expect(v.linear.x).toBeCloseTo(6, 6);
    });
});
