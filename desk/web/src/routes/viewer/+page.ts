// Old links to /viewer open the workspace's 3D preset (?port= and the other parameters kept).
import { redirect } from '@sveltejs/kit';
import { viewerRedirect } from '$lib/workspace/layout';
import type { PageLoad } from './$types';

export const load: PageLoad = ({ url }) => redirect(307, viewerRedirect(url.search));
