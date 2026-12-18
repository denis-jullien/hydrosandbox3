import type { HandleServerError } from '@sveltejs/kit';

export const handleError: HandleServerError = ({ error, event }) => {
	console.error(`[ERROR] ${event.request.method} ${event.url.pathname}:`, error);
	return {
		message: 'Internal Error'
	};
};
