// src/routes/api/params/[filename]/default/+server.ts
// API for setting/unsetting default parameter file

import { json, error } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { readFile, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { env } from '$env/dynamic/private';

const PARAMS_DIR = env.FCS_PARAMS_DIR || join(process.cwd(), 'params');
const INDEX_FILE = 'index.json';

interface ParamFileMetadata {
    filename: string;
    created: string;
    tags: string[];
    description: string;
    isDefault: boolean;
}

interface ParamIndex {
    default: string | null;
    files: ParamFileMetadata[];
}

async function loadIndex(): Promise<ParamIndex> {
    const indexPath = join(PARAMS_DIR, INDEX_FILE);
    if (!existsSync(indexPath)) {
        return { default: null, files: [] };
    }
    try {
        const content = await readFile(indexPath, 'utf-8');
        return JSON.parse(content);
    } catch {
        return { default: null, files: [] };
    }
}

async function saveIndex(index: ParamIndex): Promise<void> {
    const indexPath = join(PARAMS_DIR, INDEX_FILE);
    await writeFile(indexPath, JSON.stringify(index, null, 2), 'utf-8');
}

// PUT /api/params/[filename]/default - Set as default
export const PUT: RequestHandler = async ({ params }) => {
    const { filename } = params;

    if (!filename || !filename.endsWith('.yaml')) {
        throw error(400, 'Invalid filename');
    }

    const filePath = join(PARAMS_DIR, filename);

    if (!existsSync(filePath)) {
        throw error(404, 'Parameter file not found');
    }

    try {
        const index = await loadIndex();
        index.default = filename;
        await saveIndex(index);

        return json({
            success: true,
            default: filename
        });
    } catch (e) {
        console.error('[API] Failed to set default:', e);
        throw error(500, 'Failed to set default');
    }
};

// DELETE /api/params/[filename]/default - Unset as default
export const DELETE: RequestHandler = async ({ params }) => {
    const { filename } = params;

    try {
        const index = await loadIndex();

        if (index.default === filename) {
            index.default = null;
            await saveIndex(index);
        }

        return json({
            success: true,
            default: null
        });
    } catch (e) {
        console.error('[API] Failed to unset default:', e);
        throw error(500, 'Failed to unset default');
    }
};
