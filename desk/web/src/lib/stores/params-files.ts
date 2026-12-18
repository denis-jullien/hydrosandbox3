// src/lib/stores/params-files.ts
// Store for managing parameter configuration files

import { writable, get } from 'svelte/store';
import { telemetry } from './telemetry';

export interface ParamFileMetadata {
    filename: string;
    created: string;
    tags: string[];
    description: string;
    isDefault: boolean;
}

interface ParamsFilesState {
    files: ParamFileMetadata[];
    default: string | null;
    loading: boolean;
    error: string | null;
    saving: boolean;
    applying: boolean;
}

function createParamsFilesStore() {
    const { subscribe, update, set } = writable<ParamsFilesState>({
        files: [],
        default: null,
        loading: false,
        error: null,
        saving: false,
        applying: false
    });

    return {
        subscribe,

        // Fetch list of parameter files
        async refresh() {
            update(s => ({ ...s, loading: true, error: null }));

            try {
                const res = await fetch('/api/params');
                if (!res.ok) throw new Error(`HTTP ${res.status}`);

                const data = await res.json();
                update(s => ({
                    ...s,
                    files: data.files || [],
                    default: data.default,
                    loading: false
                }));
            } catch (e) {
                const msg = e instanceof Error ? e.message : 'Failed to fetch files';
                update(s => ({ ...s, loading: false, error: msg }));
            }
        },

        // Save current parameters to a new file
        async save(options: { name?: string; tags?: string[]; description?: string } = {}) {
            update(s => ({ ...s, saving: true, error: null }));

            try {
                // Get current parameters from telemetry store
                const state = get(telemetry);
                const parameters: Record<string, unknown> = {};

                // Convert params to obj_* format
                for (const [key, value] of Object.entries(state.params)) {
                    // Key format: "0x3000_1" -> "obj_0x3000_1"
                    const paramName = key.startsWith('obj_') ? key : `obj_${key}`;
                    parameters[paramName] = value;
                }

                const res = await fetch('/api/params', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        parameters,
                        name: options.name,
                        tags: options.tags,
                        description: options.description
                    })
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.message || `HTTP ${res.status}`);
                }

                const data = await res.json();
                update(s => ({ ...s, saving: false }));

                // Refresh the list
                await this.refresh();

                return data;
            } catch (e) {
                const msg = e instanceof Error ? e.message : 'Failed to save';
                update(s => ({ ...s, saving: false, error: msg }));
                throw e;
            }
        },

        // Load parameters from a file and apply them
        async load(filename: string) {
            update(s => ({ ...s, applying: true, error: null }));

            try {
                const res = await fetch(`/api/params/${encodeURIComponent(filename)}/load`, {
                    method: 'POST'
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.message || `HTTP ${res.status}`);
                }

                const data = await res.json();
                const parameters = data.parameters as Record<string, unknown>;

                // Apply each parameter via telemetry store
                for (const [key, value] of Object.entries(parameters)) {
                    // Key format: "obj_0x3000_1" -> objectId="0x3000", subId="1"
                    const match = key.match(/^obj_(0x[0-9A-Fa-f]+)_(\d+)$/);
                    if (match) {
                        const [, objectId, subId] = match;
                        telemetry.setParameter(objectId, subId, value as number | boolean);
                    }
                }

                update(s => ({ ...s, applying: false }));
                return data;
            } catch (e) {
                const msg = e instanceof Error ? e.message : 'Failed to load';
                update(s => ({ ...s, applying: false, error: msg }));
                throw e;
            }
        },

        // Delete a parameter file
        async delete(filename: string) {
            try {
                const res = await fetch(`/api/params/${encodeURIComponent(filename)}`, {
                    method: 'DELETE'
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.message || `HTTP ${res.status}`);
                }

                // Refresh the list
                await this.refresh();
            } catch (e) {
                const msg = e instanceof Error ? e.message : 'Failed to delete';
                update(s => ({ ...s, error: msg }));
                throw e;
            }
        },

        // Set a file as default
        async setDefault(filename: string) {
            try {
                const res = await fetch(`/api/params/${encodeURIComponent(filename)}/default`, {
                    method: 'PUT'
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.message || `HTTP ${res.status}`);
                }

                update(s => ({
                    ...s,
                    default: filename,
                    files: s.files.map(f => ({
                        ...f,
                        isDefault: f.filename === filename
                    }))
                }));
            } catch (e) {
                const msg = e instanceof Error ? e.message : 'Failed to set default';
                update(s => ({ ...s, error: msg }));
                throw e;
            }
        },

        // Update file metadata (tags, description)
        async updateMetadata(filename: string, updates: { tags?: string[]; description?: string }) {
            try {
                const res = await fetch(`/api/params/${encodeURIComponent(filename)}`, {
                    method: 'PATCH',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(updates)
                });

                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.message || `HTTP ${res.status}`);
                }

                // Refresh the list
                await this.refresh();
            } catch (e) {
                const msg = e instanceof Error ? e.message : 'Failed to update';
                update(s => ({ ...s, error: msg }));
                throw e;
            }
        },

        // Clear error
        clearError() {
            update(s => ({ ...s, error: null }));
        }
    };
}

export const paramsFiles = createParamsFilesStore();
