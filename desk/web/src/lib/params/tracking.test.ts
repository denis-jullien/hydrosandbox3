import { describe, expect, it } from 'vitest';
import { CONFIRM_TIMEOUT_MS, IDLE, onReport, onTick, onWrite, sameValue } from './tracking';

// A written parameter is pending until the node reports it: confirmed when it reports the written
// value, flagged when another one, unconfirmed after CONFIRM_TIMEOUT_MS without either.
describe('write confirmation', () => {
    it('pending until the node reports the written value, then confirmed', () => {
        const p = onWrite(IDLE, 1.2, 1.0, 1000);
        expect(p).toMatchObject({ status: 'pending', written: 1.2, before: 1.0, at: 1000 });
        expect(onReport(p, 1.2).status).toBe('confirmed');
    });

    it('a reply sent before the write (the old value) keeps it pending', () => {
        const p = onWrite(IDLE, 1.2, 1.0, 0);
        expect(onReport(p, 1.0).status).toBe('pending');
    });

    it('another value flags it (the node clamped or refused it)', () => {
        expect(onReport(onWrite(IDLE, 5, 1, 0), 4).status).toBe('flagged');
    });

    it('a throttled burst awaits its last value: an earlier one reported keeps it pending', () => {
        let s = onWrite(IDLE, 1.1, 1.0, 0);
        s = onWrite(s, 1.2, 1.15, 50);
        expect(s).toMatchObject({ written: 1.2, before: 1.0, burst: [1.1] });
        expect(onReport(s, 1.1).status).toBe('pending');
        expect(onReport(s, 1.2).status).toBe('confirmed');
    });

    it('unconfirmed after CONFIRM_TIMEOUT_MS; a late report still settles it', () => {
        const p = onWrite(IDLE, 2, 1, 0);
        expect(onTick(p, CONFIRM_TIMEOUT_MS - 1).status).toBe('pending');
        const u = onTick(p, CONFIRM_TIMEOUT_MS);
        expect(u.status).toBe('unconfirmed');
        expect(onReport(u, 2).status).toBe('confirmed');
    });

    it('float noise in the read-back confirms; within half a step too', () => {
        expect(sameValue(0.3, 0.30000000000000004)).toBe(true);
        expect(onReport(onWrite(IDLE, 0.3, 0.2, 0), 0.30000000000000004).status).toBe('confirmed');
        expect(sameValue(1.0, 1.004, 0.01)).toBe(true);
        expect(sameValue(1.0, 1.02, 0.01)).toBe(false);
        expect(sameValue(true, true)).toBe(true);
        expect(sameValue('a', 'b')).toBe(false);
    });

    it('reports change nothing when no write is in flight', () => {
        expect(onReport(IDLE, 3)).toBe(IDLE);
        const c = onReport(onWrite(IDLE, 2, 1, 0), 2);
        expect(onReport(c, 9)).toBe(c);
    });

    it('the value from before the write still the latest report at the timeout: flagged (the node kept it: refused)', () => {
        const p = onReport(onWrite(IDLE, 1.2, 1.0, 0), 1.0);
        expect(p.status).toBe('pending');
        expect(onTick(p, CONFIRM_TIMEOUT_MS)).toMatchObject({ status: 'flagged', latest: 1.0 });
    });

    it('a clamp onto a value the burst passed through: flagged at the timeout', () => {
        let s = onWrite(IDLE, 1.0, 0.9, 0);
        s = onWrite(s, 1.2, 1.0, 50);
        s = onReport(s, 1.0);
        expect(s.status).toBe('pending');
        expect(onTick(s, 50 + CONFIRM_TIMEOUT_MS)).toMatchObject({ status: 'flagged', latest: 1.0 });
    });

    it('a late report of another value after "no reply": flagged', () => {
        const u = onTick(onWrite(IDLE, 2, 1, 0), CONFIRM_TIMEOUT_MS);
        expect(onReport(u, 1).status).toBe('flagged');
    });

    it('a float32 read-back (the CANopen objects are REAL32) confirms', () => {
        expect(sameValue(0.3, Math.fround(0.3))).toBe(true);
        expect(onReport(onWrite(IDLE, 0.3, 0.2, 0), Math.fround(0.3)).status).toBe('confirmed');
    });
});

