import { describe, expect, it } from 'vitest';
import { bridgeSocketUrl } from './url';

describe('bridgeSocketUrl', () => {
    it("defaults to the bridge port of desk.launch.py on the page's host", () => {
        expect(bridgeSocketUrl('http://localhost:5173/viewer')).toBe('ws://localhost:8865');
    });
    it('is the same bridge for the dashboard and the viewer (one connection, one parameter panel)', () => {
        expect(bridgeSocketUrl('http://10.0.0.2:5173/')).toBe(bridgeSocketUrl('http://10.0.0.2:5173/viewer'));
        expect(bridgeSocketUrl('http://10.0.0.2:5173/?port=8767')).toBe(bridgeSocketUrl('http://10.0.0.2:5173/viewer?port=8767'));
    });
    it('takes ?port=', () => {
        expect(bridgeSocketUrl('http://10.0.0.2:5173/viewer?port=8767')).toBe('ws://10.0.0.2:8767');
    });
    it('falls back to the default for a ?port= that is not a port number', () => {
        for (const port of ['1@evil.example', 'evil.example', '8767/x', '', '0', '65536', '123456', '-1', '87.6']) {
            expect(bridgeSocketUrl(`http://10.0.0.2:5173/viewer?port=${encodeURIComponent(port)}`)).toBe('ws://10.0.0.2:8865');
        }
    });
    it('accepts the port range ends', () => {
        expect(bridgeSocketUrl('http://h/viewer?port=1')).toBe('ws://h:1');
        expect(bridgeSocketUrl('http://h/viewer?port=65535')).toBe('ws://h:65535');
    });
});
