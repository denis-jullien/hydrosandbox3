// src/routes/api/params/[filename]/load/+server.ts
// API for loading parameters (returns params for frontend to apply via foxglove_bridge)

import { json, error } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { readFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { env } from '$env/dynamic/private';

const PARAMS_DIR = env.FCS_PARAMS_DIR || join(process.cwd(), 'params');

// POST /api/params/[filename]/load - Get parameters to load
export const POST: RequestHandler = async ({ params }) => {
    const { filename } = params;

    if (!filename || !filename.endsWith('.yaml')) {
        throw error(400, 'Invalid filename');
    }

    const filePath = join(PARAMS_DIR, filename);

    if (!existsSync(filePath)) {
        throw error(404, 'Parameter file not found');
    }

    try {
        const content = await readFile(filePath, 'utf-8');
        const parameters = parseRos2Yaml(content);

        // Return parameters for frontend to apply
        return json({
            filename,
            parameters,
            count: Object.keys(parameters).length
        });
    } catch (e) {
        console.error('[API] Failed to load params:', e);
        throw error(500, 'Failed to load parameter file');
    }
};

// Simple ROS2 YAML parser
function parseRos2Yaml(content: string): Record<string, unknown> {
    const parameters: Record<string, unknown> = {};
    const lines = content.split('\n');

    let inParameters = false;

    for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith('#')) continue;

        if (trimmed === 'ros__parameters:') {
            inParameters = true;
            continue;
        }

        if (inParameters && line.startsWith('    ') && line.includes(':')) {
            const colonIdx = line.indexOf(':');
            const key = line.slice(4, colonIdx).trim();
            const valueStr = line.slice(colonIdx + 1).trim();

            if (key && valueStr) {
                parameters[key] = parseYamlValue(valueStr);
            }
        }
    }

    return parameters;
}

function parseYamlValue(str: string): unknown {
    const commentIdx = str.indexOf(' #');
    if (commentIdx > 0) {
        str = str.slice(0, commentIdx).trim();
    }

    if (str === 'true') return true;
    if (str === 'false') return false;

    if ((str.startsWith('"') && str.endsWith('"')) ||
        (str.startsWith("'") && str.endsWith("'"))) {
        return str.slice(1, -1);
    }

    const num = Number(str);
    if (!isNaN(num)) return num;

    return str;
}
