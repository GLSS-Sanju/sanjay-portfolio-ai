(function (global) {
  'use strict';

  var DEFAULT_BACKEND_ORIGIN = 'https://sanjaygl-backend.vercel.app';

  function isLocalHost(hostname) {
    return (
      !hostname ||
      hostname === 'localhost' ||
      hostname === '127.0.0.1' ||
      hostname === '[::1]' ||
      hostname.endsWith('.local') ||
      hostname.startsWith('192.168.') ||
      hostname.startsWith('10.') ||
      /^172\.(1[6-9]|2\d|3[01])\./.test(hostname)
    );
  }

  function resolveBackendOrigin() {
    if (global.SANJAY_API_BASE) {
      return String(global.SANJAY_API_BASE).replace(/\/+$/, '');
    }
    var host = (global.location && global.location.hostname) || '';
    if (isLocalHost(host) || host === 'sanjaygl-backend.vercel.app') {
      return '';
    }
    return DEFAULT_BACKEND_ORIGIN;
  }

  /**
   * Fetch portfolio backend API endpoints via same-origin path first, falling back to
   * the dedicated Vercel backend origin when hosted on a static frontend deployment.
   */
  async function sanjayApiFetch(path, options) {
    var cleanPath = String(path || '').startsWith('/') ? String(path) : '/' + String(path || '');
    var opts = options || {};
    var fallbackOrigin = resolveBackendOrigin();

    try {
      var res = await global.fetch(cleanPath, opts);
      if ((res.status !== 404 && res.status !== 405 && res.status < 500) || !fallbackOrigin) {
        return res;
      }
      var fbRes = await global.fetch(fallbackOrigin + cleanPath, opts);
      if (fbRes && (fbRes.ok || (fbRes.status < 500 && fbRes.status !== 404))) {
        return fbRes;
      }
      return res;
    } catch (err) {
      if (!fallbackOrigin || (opts.signal && opts.signal.aborted)) {
        throw err;
      }
      return global.fetch(fallbackOrigin + cleanPath, opts);
    }
  }

  global.sanjayApiFetch = sanjayApiFetch;
})(typeof window !== 'undefined' ? window : globalThis);
