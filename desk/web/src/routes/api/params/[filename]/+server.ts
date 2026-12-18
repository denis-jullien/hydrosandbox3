// src/routes/api/params/[filename]/+server.ts
// API for individual parameter file operations

import { json, error } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { readFile, writeFile, unlink } from 'node:fs/promises';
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

// GET /api/params/[filename] - Read parameter file contents
export const GET: RequestHandler = async ({ params }) => {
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

        const index = await loadIndex();
        const meta = index.files.find(f => f.filename === filename);

        return json({
            filename,
            content,
            parameters,
            metadata: meta ? {
                ...meta,
                isDefault: index.default === filename
            } : null
        });
    } catch (e) {
        console.error('[API] Failed to read params file:', e);
        throw error(500, 'Failed to read parameter file');
    }
};

// DELETE /api/params/[filename] - Delete parameter file
export const DELETE: RequestHandler = async ({ params }) => {
    const { filename } = params;

    if (!filename || !filename.endsWith('.yaml')) {
        throw error(400, 'Invalid filename');
    }

    const filePath = join(PARAMS_DIR, filename);

    if (!existsSync(filePath)) {
        throw error(404, 'Parameter file not found');
    }

    try {
        // Remove file
        await unlink(filePath);

        // Update index
        const index = await loadIndex();
        index.files = index.files.filter(f => f.filename !== filename);

        // Clear default if this was the default
        if (index.default === filename) {
            index.default = null;
        }

        await saveIndex(index);

        return json({ success: true });
    } catch (e) {
        console.error('[API] Failed to delete params file:', e);
        throw error(500, 'Failed to delete parameter file');
    }
};

// PATCH /api/params/[filename] - Update metadata (tags, description)
export const PATCH: RequestHandler = async ({ params, request }) => {
    const { filename } = params;

    if (!filename || !filename.endsWith('.yaml')) {
        throw error(400, 'Invalid filename');
    }

    const filePath = join(PARAMS_DIR, filename);

    if (!existsSync(filePath)) {
        throw error(404, 'Parameter file not found');
    }

    try {
        const body = await request.json();
        const { tags, description } = body;

        const index = await loadIndex();
        const fileIdx = index.files.findIndex(f => f.filename === filename);

        if (fileIdx === -1) {
            // File exists but not in index - add it
            index.files.push({
                filename,
                created: new Date().toISOString(),
                tags: Array.isArray(tags) ? tags : [],
                description: description || '',
                isDefault: false
            });
        } else {
            // Update existing entry
            if (tags !== undefined) {
                index.files[fileIdx].tags = Array.isArray(tags) ? tags : [];
            }
            if (description !== undefined) {
                index.files[fileIdx].description = description;
            }
        }

        await saveIndex(index);

        return json({
            success: true,
            metadata: index.files.find(f => f.filename === filename)
        });
    } catch (e) {
        console.error('[API] Failed to update params metadata:', e);
        throw error(500, 'Failed to update metadata');
    }
};

// Simple ROS2 YAML parser
function parseRos2Yaml(content: string): Record<string, unknown> {
    const parameters: Record<string, unknown> = {};
    const lines = content.split('\n');

    let inParameters = false;

    for (const line of lines) {
        // Skip comments and empty lines
        const trimmed = line.trim();
        if (!trimmed || trimmed.startsWith('#')) continue;

        // Check for ros__parameters section
        if (trimmed === 'ros__parameters:') {
            inParameters = true;
            continue;
        }

        // Parse parameter lines (indented with spaces)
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
    // Remove inline comments
    const commentIdx = str.indexOf(' #');
    if (commentIdx > 0) {
        str = str.slice(0, commentIdx).trim();
    }

    // Boolean
    if (str === 'true') return true;
    if (str === 'false') return false;

    // Quoted string
    if ((str.startsWith('"') && str.endsWith('"')) ||
        (str.startsWith("'") && str.endsWith("'"))) {
        return str.slice(1, -1);
    }

    // Number
    const num = Number(str);
    if (!isNaN(num)) return num;

    // Default to string
    return str;
}
