// Sun direction from elevation / azimuth. Azimuth from north, clockwise; three space is (E, U, −N).

const RAD = Math.PI / 180;

export function sunDirection(elevDeg: number, azDeg: number): [number, number, number] {
    const el = elevDeg * RAD;
    const az = azDeg * RAD;
    return [Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el)];
}
