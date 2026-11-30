// A guard of the copy of a rule of three.js in `placeAlong` (lines.ts): the cut of a wide line at
// the camera plane, `trimSegmentAlpha` and the perspective block of `mvpLine` in
// Line2NodeMaterial of three.js 0.187. The test reads that code in the file of three.js that the
// page imports (`three/webgpu`) and compares it, with no white space, with the text below. An
// update of three.js that changes the rule makes the test fail: then compare `placeAlong` with
// the new code and write the new text here.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, test } from "vitest";

const MESSAGE =
  "the cut rule of three changed: compare `placeAlong` of view/lines.ts with it";

/** The text of the file from the first `from` to the end of the first `to` after it, or "" when
 *  one of the two is not in the file. */
function section(file: string, from: string, to: string): string {
  const start = file.indexOf(from);
  if (start < 0) return "";
  const end = file.indexOf(to, start);
  return end < 0 ? "" : file.slice(start, end + to.length);
}

const bare = (text: string) => text.replace(/\s+/g, "");

const TRIM_SEGMENT_ALPHA = `
const trimSegmentAlpha = Fn( ( { start, end } ) => {
	const a = cameraProjectionMatrix.element( 2 ).element( 2 ); // 3nd entry in 3th column
	const b = cameraProjectionMatrix.element( 3 ).element( 2 ); // 3nd entry in 4th column
	// we need different nearEstimate formula for reversed and default depth buffer
	// a is positive with a reversed depth buffer so it can be used for controlling the code flow
	const nearEstimate = a.greaterThan( 0 ).select( b.negate().div( a.add( 1 ) ), b.mul( -0.5 ).div( a ) );
	return nearEstimate.sub( start.z ).div( end.z.sub( start.z ) );
}, { start: 'vec4', end: 'vec4', return: 'float' } );
`;

const PERSPECTIVE_CUT = `
const perspective = cameraProjectionMatrix.element( 2 ).element( 3 ).equal( -1 ); // 4th entry in the 3rd column
	If( perspective, () => {
		If( start.z.lessThan( 0.0 ).and( end.z.greaterThan( 0.0 ) ), () => {
			const alpha = trimSegmentAlpha( { start, end } );
			end.assign( vec4( mix( start.xyz, end.xyz, alpha ), end.w ) );
			if ( useDash ) {
				distanceEnd.assign( mix( distanceStart, distanceEnd, alpha ) );
			}
		} ).ElseIf( end.z.lessThan( 0.0 ).and( start.z.greaterThanEqual( 0.0 ) ), () => {
			const alpha = trimSegmentAlpha( { start: end, end: start } );
			start.assign( vec4( mix( end.xyz, start.xyz, alpha ), start.w ) );
			if ( useDash ) {
				distanceStart.assign( mix( distanceEnd, distanceStart, alpha ) );
			}
		} );
	} );
`;

test("the cut of a wide line at the camera plane in three.js is the rule that placeAlong copies", () => {
  const path = createRequire(import.meta.url).resolve("three/webgpu");
  const file = readFileSync(path, "utf-8");
  expect(
    bare(section(file, "const trimSegmentAlpha = Fn(", "return: 'float' } );")),
    MESSAGE,
  ).toBe(bare(TRIM_SEGMENT_ALPHA));
  expect(
    bare(
      section(file, "const perspective = cameraProjectionMatrix", "\n\t} );"),
    ),
    MESSAGE,
  ).toBe(bare(PERSPECTIVE_CUT));
});
