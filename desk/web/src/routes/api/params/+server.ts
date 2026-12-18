// src/routes/api/params/+server.ts
// API for listing and creating parameter files

import { json, error } from '@sveltejs/kit';
import type { RequestHandler } from './$types';
import { readdir, readFile, writeFile, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { env } from '$env/dynamic/private';

// Parameter storage directory - configurable via env
const PARAMS_DIR = env.FCS_PARAMS_DIR || join(process.cwd(), 'params');
const INDEX_FILE = 'index.json';

export interface ParamFileMetadata {
    filename: string;
    created: string;
    tags: string[];
    description: string;
    isDefault: boolean;
}

export interface ParamIndex {
    default: string | null;
    files: ParamFileMetadata[];
}

async function ensureParamsDir(): Promise<void> {
    if (!existsSync(PARAMS_DIR)) {
        await mkdir(PARAMS_DIR, { recursive: true });
    }
}

async function loadIndex(): Promise<ParamIndex> {
    await ensureParamsDir();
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
    await ensureParamsDir();
    const indexPath = join(PARAMS_DIR, INDEX_FILE);
    await writeFile(indexPath, JSON.stringify(index, null, 2), 'utf-8');
}

// GET /api/params - List all parameter files
export const GET: RequestHandler = async () => {
    try {
        const index = await loadIndex();

        // Add isDefault flag to each file
        const filesWithDefault = index.files.map(f => ({
            ...f,
            isDefault: f.filename === index.default
        }));

        return json({
            default: index.default,
            files: filesWithDefault,
            paramsDir: PARAMS_DIR
        });
    } catch (e) {
        console.error('[API] Failed to list params:', e);
        throw error(500, 'Failed to list parameter files');
    }
};

// POST /api/params - Save new parameter file
export const POST: RequestHandler = async ({ request }) => {
    try {
        const body = await request.json();
        const { parameters, tags = [], description = '', name } = body;

        if (!parameters || typeof parameters !== 'object') {
            throw error(400, 'Missing or invalid parameters');
        }

        await ensureParamsDir();

        // Generate filename with timestamp
        const now = new Date();
        const timestamp = now.toISOString()
            .replace(/[:.]/g, '-')
            .replace('T', '_')
            .slice(0, 19);

        const safeName = name
            ? name.replace(/[^a-zA-Z0-9_-]/g, '_').slice(0, 50)
            : '';

        const filename = safeName
            ? `${timestamp}_${safeName}.yaml`
            : `${timestamp}.yaml`;

        // Convert parameters to ROS2 YAML format
        const yamlContent = generateRos2Yaml(parameters);

        // Save the file
        const filePath = join(PARAMS_DIR, filename);
        await writeFile(filePath, yamlContent, 'utf-8');

        // Update index
        const index = await loadIndex();
        index.files.push({
            filename,
            created: now.toISOString(),
            tags: Array.isArray(tags) ? tags : [],
            description: description || '',
            isDefault: false
        });
        await saveIndex(index);

        return json({
            success: true,
            filename,
            path: filePath
        }, { status: 201 });

    } catch (e) {
        console.error('[API] Failed to save params:', e);
        if (e instanceof Error && 'status' in e) throw e;
        throw error(500, 'Failed to save parameter file');
    }
};

function generateRos2Yaml(parameters: Record<string, unknown>): string {
    const lines: string[] = [
        '# FCS CANopen Parameters',
        `# Generated: ${new Date().toISOString()}`,
        '',
        '/fcs_canopen:',
        '  ros__parameters:'
    ];

    // Sort parameters for consistent output
    const sortedKeys = Object.keys(parameters).sort();

    for (const key of sortedKeys) {
        const value = parameters[key];
        const yamlValue = formatYamlValue(value);
        lines.push(`    ${key}: ${yamlValue}`);
    }

    return lines.join('\n') + '\n';
}

function formatYamlValue(value: unknown): string {
    if (typeof value === 'boolean') {
        return value ? 'true' : 'false';
    }
    if (typeof value === 'number') {
        // Use scientific notation for very small/large numbers
        if (Math.abs(value) < 0.0001 && value !== 0) {
            return value.toExponential();
        }
        return value.toString();
    }
    if (typeof value === 'string') {
        // Quote strings that might be misinterpreted
        if (/^[0-9]|[\n:{}[\],&*#?|<>=!%@`]/.test(value)) {
            return `"${value.replace(/"/g, '\\"')}"`;
        }
        return value;
    }
    return JSON.stringify(value);
}
